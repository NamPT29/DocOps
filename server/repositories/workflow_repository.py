from sqlalchemy import func, or_

from server.models import (
    CaseStageEvent,
    CaseStageState,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectPdfDeletionAudit,
    ProjectMember,
    ProjectReportUnit,
    ProjectStage,
    ProjectStageEvent,
    ProjectStageState,
    Submission,
    User,
)

UNDER_REVIEW_STATUSES = ("pending_review", "pending_input_confirmation")


class WorkflowRepository:
    def __init__(self, session):
        self.session = session

    # -- project / configuration -------------------------------------------------
    def get_project(self, project_id):
        return self.session.get(Project, project_id)

    def stage_rows(self, project_id):
        return (
            self.session.query(ProjectStage)
            .filter(ProjectStage.project_id == project_id)
            .order_by(ProjectStage.position)
            .all()
        )

    def add_stage(self, row):
        self.session.add(row)
        return row

    def users_by_ids(self, user_ids):
        if not user_ids:
            return {}
        return {
            user.id: user
            for user in self.session.query(User).filter(User.id.in_(set(user_ids))).all()
        }

    def legacy_member_ids(self, project_id, member_role):
        rows = (
            self.session.query(ProjectMember.user_id)
            .filter(
                ProjectMember.project_id == project_id,
                ProjectMember.member_role == member_role,
                ProjectMember.is_active.is_(True),
            )
            .order_by(ProjectMember.user_id)
            .all()
        )
        return [row[0] for row in rows]

    # -- cases / states ------------------------------------------------------------
    def get_case(self, project_id, case_id):
        return (
            self.session.query(ProjectCase)
            .filter(ProjectCase.project_id == project_id, ProjectCase.id == case_id)
            .first()
        )

    def list_cases(self, project_id, *, offset=None, limit=None):
        # XH11: hộp đã bị xóa hết PDF (cập nhật PDF mà cả hộp không còn trong folder gốc, hoặc xóa từng PDF) thì ẩn; dòng hộp
        # vẫn giữ cho lịch sử, nhật ký xóa PDF và thông báo thu hồi.
        has_active_pdf = (
            self.session.query(ProjectDocumentAsset.id)
            .filter(ProjectDocumentAsset.case_id == ProjectCase.id, ProjectDocumentAsset.status == "active")
            .exists()
        )
        had_pdf_deleted = (
            self.session.query(ProjectPdfDeletionAudit.id)
            .filter(ProjectPdfDeletionAudit.case_id == ProjectCase.id)
            .exists()
        )
        query = (
            self.session.query(ProjectCase)
            .filter(ProjectCase.project_id == project_id, or_(has_active_pdf, ~had_pdf_deleted))
            .order_by(ProjectCase.case_key, ProjectCase.id)
        )
        if offset:
            query = query.offset(offset)
        if limit:
            query = query.limit(limit)
        return query.all()

    def states_for_project(self, project_id):
        return (
            self.session.query(CaseStageState)
            .filter(CaseStageState.project_id == project_id)
            .all()
        )

    def get_state(self, case_id, stage_key, *, lock=False):
        query = self.session.query(CaseStageState).filter(
            CaseStageState.case_id == case_id,
            CaseStageState.stage_key == stage_key,
        )
        if lock:
            query = query.with_for_update()
        return query.first()

    def states_for_case(self, case_id):
        return (
            self.session.query(CaseStageState)
            .filter(CaseStageState.case_id == case_id)
            .all()
        )

    def add_state(self, row):
        self.session.add(row)
        return row

    def add_event(self, row):
        self.session.add(row)
        return row

    def events_for_case(self, case_id, *, limit=200):
        return (
            self.session.query(CaseStageEvent)
            .filter(CaseStageEvent.case_id == case_id)
            .order_by(CaseStageEvent.id.desc())
            .limit(limit)
            .all()
        )

    def flush(self):
        self.session.flush()

    # -- XH8: Chuẩn hóa, Bàn giao theo cả dự án ------------------------------------------------------------
    def lock_project(self, project_id):
        return self.session.query(Project).filter(Project.id == project_id).with_for_update().first()

    def project_states(self, project_id) -> dict:
        return {
            row.stage_key: row
            for row in self.session.query(ProjectStageState).filter(ProjectStageState.project_id == project_id).all()
        }

    def add_project_state(self, row):
        self.session.add(row)
        return row

    def add_project_event(self, row):
        self.session.add(row)
        return row

    def project_events(self, project_id, *, limit=50):
        return (
            self.session.query(ProjectStageEvent)
            .filter(ProjectStageEvent.project_id == project_id)
            .order_by(ProjectStageEvent.id.desc())
            .limit(limit)
            .all()
        )

    # -- derived data-entry progress ---------------------------------------------
    def entry_progress_by_case(self, project_id, case_id=None):
        """Per-case submission counts used to derive data_entry / entry_qc."""
        progress = {}
        report_query = (
            self.session.query(ProjectReportUnit.case_id, func.count(ProjectReportUnit.id))
            .filter(
                ProjectReportUnit.project_id == project_id,
                # báo cáo còn PDF đang dùng (PDF đã xóa để lại đơn vị báo cáo)
                ProjectReportUnit.id.in_(
                    self.session.query(ProjectDocumentAsset.report_unit_id).filter(
                        ProjectDocumentAsset.project_id == project_id,
                        ProjectDocumentAsset.status == "active",
                    )
                ),
            )
        )
        if case_id is not None:
            report_query = report_query.filter(ProjectReportUnit.case_id == case_id)
        report_rows = report_query.group_by(ProjectReportUnit.case_id).all()
        for row_case_id, report_total in report_rows:
            progress[row_case_id] = {
                "report_total": int(report_total or 0),
                "reports_entered": 0,
                "submissions_total": 0,
                "submissions_under_review": 0,
                "submissions_completed": 0,
            }

        submission_query = (
            self.session.query(
                ProjectDocumentAsset.case_id,
                ProjectDocumentAsset.report_unit_id,
                Submission.status,
                func.count(Submission.id),
            )
            .join(
                Submission,
                Submission.assigned_document_id == ProjectDocumentAsset.assigned_document_id,
            )
            .filter(ProjectDocumentAsset.project_id == project_id, ProjectDocumentAsset.status == "active")
        )
        if case_id is not None:
            submission_query = submission_query.filter(ProjectDocumentAsset.case_id == case_id)
        rows = (
            submission_query
            .group_by(
                ProjectDocumentAsset.case_id,
                ProjectDocumentAsset.report_unit_id,
                Submission.status,
            )
            .all()
        )
        entered_reports = {}
        for row_case_id, report_unit_id, status, count in rows:
            entry = progress.setdefault(row_case_id, {
                "report_total": 0,
                "reports_entered": 0,
                "submissions_total": 0,
                "submissions_under_review": 0,
                "submissions_completed": 0,
            })
            count = int(count or 0)
            entry["submissions_total"] += count
            if status == "completed":
                entry["submissions_completed"] += count
            elif status in UNDER_REVIEW_STATUSES:
                entry["submissions_under_review"] += count
            entered_reports.setdefault(row_case_id, set()).add(report_unit_id)
        for row_case_id, units in entered_reports.items():
            progress[row_case_id]["reports_entered"] = len(units)
        return progress

    def get_my_projects_data(self, user_id):
        """Dự án mà người dùng là người kiểm tra (XH7a: mọi dự án đều có Check nhập; T8: không còn thành viên bước).

        "stages" luôn rỗng: Chuẩn hóa, Bàn giao chỉ Admin làm; giữ khóa để giao diện cũ không lỗi.
        """
        reviewer_pids = {
            row[0]
            for row in self.session.query(ProjectMember.project_id).filter(
                ProjectMember.user_id == user_id,
                ProjectMember.member_role == "reviewer",
                ProjectMember.is_active.is_(True),
            ).all()
        }
        project_ids = reviewer_pids  # XH7a: mọi dự án đều có bước Check nhập
        if not project_ids:
            return []
        projects = (
            self.session.query(Project.id, Project.name)
            .filter(Project.id.in_(project_ids))
            .order_by(Project.id.desc())
            .all()
        )
        return [
            {"project_id": pid, "name": name, "stages": [], "is_reviewer": True}
            for pid, name in projects
        ]
