"""Phân công theo bộ hồ sơ (bảng dossier_assignments, XH1–XH3)."""

from sqlalchemy import func

from server.models import (
    DossierAssignment,
    Project,
    ProjectAssignmentHistory,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectMember,
    Submission,
    SubmissionReviewAssignment,
    SubmissionReviewHistory,
    User,
)
from server.models_entry_qc import DossierEntryQcResult
from server.repositories.base import BaseRepository

_CHUNK = 500


def _chunks(values):
    values = list(values)
    for start in range(0, len(values), _CHUNK):
        yield values[start:start + _CHUNK]


class DossierAssignmentRepository(BaseRepository[DossierAssignment]):
    model = DossierAssignment

    def lock_project(self, project_id: int) -> Project | None:
        return self.session.query(Project).filter(Project.id == project_id).with_for_update().first()

    def get_project(self, project_id: int) -> Project | None:
        return self.session.get(Project, project_id)

    def active_for_project(self, project_id: int) -> list[DossierAssignment]:
        return (
            self.session.query(DossierAssignment)
            .filter(
                DossierAssignment.project_id == project_id,
                DossierAssignment.ended_at.is_(None),
            )
            .all()
        )

    def case_by_id(self, case_id: int) -> ProjectCase | None:
        return self.session.get(ProjectCase, case_id)

    def ended_rows_of_user(self, project_id: int, user_id: int, role: str, since) -> list[DossierAssignment]:
        """Phân công của người này đã kết thúc từ ``since`` (mới nhất trước)."""
        return (
            self.session.query(DossierAssignment)
            .filter(
                DossierAssignment.project_id == project_id,
                DossierAssignment.user_id == user_id,
                DossierAssignment.role == role,
                DossierAssignment.ended_at.isnot(None),
                DossierAssignment.ended_at >= since,
            )
            .order_by(DossierAssignment.ended_at.desc(), DossierAssignment.id.desc())
            .all()
        )

    def active_row(self, case_id: int, folder_key: str, role: str) -> DossierAssignment | None:
        return (
            self.session.query(DossierAssignment)
            .filter(
                DossierAssignment.case_id == case_id,
                DossierAssignment.folder_key == folder_key,
                DossierAssignment.role == role,
                DossierAssignment.ended_at.is_(None),
            )
            .with_for_update()
            .first()
        )

    def active_assets(self, project_id: int) -> list[tuple[ProjectDocumentAsset, ProjectCase]]:
        return (
            self.session.query(ProjectDocumentAsset, ProjectCase)
            .join(ProjectCase, ProjectCase.id == ProjectDocumentAsset.case_id)
            .filter(
                ProjectDocumentAsset.project_id == project_id,
                ProjectDocumentAsset.status == "active",
            )
            .order_by(ProjectCase.case_key, ProjectDocumentAsset.relative_path, ProjectDocumentAsset.id)
            .all()
        )

    def active_assets_with_project(self, project_id: int | None = None):
        """(PDF đang dùng, hộp, dự án) của một dự án hoặc mọi dự án chưa khóa bàn giao (XH6c: tìm bộ chỉ có bìa)."""
        query = (
            self.session.query(ProjectDocumentAsset, ProjectCase, Project)
            .join(ProjectCase, ProjectCase.id == ProjectDocumentAsset.case_id)
            .join(Project, Project.id == ProjectDocumentAsset.project_id)
            .filter(ProjectDocumentAsset.status == "active", Project.handover_locked_at.is_(None))
        )
        if project_id is not None:
            query = query.filter(ProjectDocumentAsset.project_id == project_id)
        return query.order_by(Project.name, Project.id, ProjectCase.case_key, ProjectDocumentAsset.relative_path,
                              ProjectDocumentAsset.id).all()

    def active_rows_with_context(self, project_id: int | None = None):
        """(phân công, dự án, hộp, người giữ) của mọi phân công đang hiệu lực (một dự án hoặc tất cả)."""
        query = (
            self.session.query(DossierAssignment, Project, ProjectCase, User)
            .join(Project, Project.id == DossierAssignment.project_id)
            .join(ProjectCase, ProjectCase.id == DossierAssignment.case_id)
            .join(User, User.id == DossierAssignment.user_id)
            .filter(DossierAssignment.ended_at.is_(None))
        )
        if project_id is not None:
            query = query.filter(DossierAssignment.project_id == project_id)
        return query.order_by(
            Project.name, ProjectCase.case_key, DossierAssignment.folder_key, DossierAssignment.role,
        ).all()

    def active_members(self, project_id: int, member_role: str) -> list[User]:
        return (
            self.session.query(User)
            .join(ProjectMember, ProjectMember.user_id == User.id)
            .filter(
                ProjectMember.project_id == project_id,
                ProjectMember.member_role == member_role,
                ProjectMember.is_active.is_(True),
            )
            .order_by(User.username)
            .all()
        )

    def users_by_ids(self, user_ids) -> dict[int, User]:
        ids = {user_id for user_id in user_ids if user_id is not None}
        if not ids:
            return {}
        return {user.id: user for user in self.session.query(User).filter(User.id.in_(ids)).all()}

    def qc_result_keys(self, case_ids) -> set[tuple[int, str]]:
        """(hộp, bộ) đã có kết quả Check nhập theo bộ hồ sơ."""
        result = set()
        for chunk in _chunks(set(case_ids)):
            result.update(
                (case_id, folder_key)
                for case_id, folder_key in self.session.query(
                    DossierEntryQcResult.case_id, DossierEntryQcResult.folder_key,
                ).filter(DossierEntryQcResult.case_id.in_(chunk)).distinct().all()
            )
        return result

    def latest_statuses_by_document(self, document_ids) -> dict[int, str]:
        """Trạng thái lần lưu mới nhất (id lớn nhất) của từng văn bản."""
        result = {}
        for chunk in _chunks({document_id for document_id in document_ids if document_id is not None}):
            latest_ids = self.session.query(func.max(Submission.id)).filter(
                Submission.assigned_document_id.in_(chunk),
            ).group_by(Submission.assigned_document_id)
            for document_id, status in self.session.query(Submission.assigned_document_id, Submission.status).filter(
                Submission.id.in_(latest_ids),
            ).all():
                result[document_id] = status
        return result

    def active_rows_of_users_outside(self, project_id: int, role: str, keep_user_ids) -> list[DossierAssignment]:
        query = self.session.query(DossierAssignment).filter(
            DossierAssignment.project_id == project_id,
            DossierAssignment.role == role,
            DossierAssignment.ended_at.is_(None),
        )
        keep = list(keep_user_ids)
        if keep:
            query = query.filter(DossierAssignment.user_id.notin_(keep))
        return query.all()

    def add_history(self, *, project_id, case_id, folder_key, role, from_user_id, to_user_id, changed_by_user_id,
                    reason):
        self.session.add(ProjectAssignmentHistory(
            project_id=project_id,
            case_id=case_id,
            folder_key=folder_key,
            assignment_role=role,
            from_user_id=from_user_id,
            to_user_id=to_user_id,
            changed_by_user_id=changed_by_user_id,
            reason=reason,
        ))

    def sync_submission_reviewer(self, document_ids, reviewer_user_id) -> int:
        """Chuyển người kiểm của các phiếu chưa kiểm (draft/pending_review, chưa xác nhận kiểm) theo bộ hồ sơ.

        reviewer_user_id None: bỏ người kiểm khỏi các phiếu đó. Trả về số phiếu đã đổi.
        """
        changed = 0
        for chunk in _chunks({document_id for document_id in document_ids if document_id is not None}):
            submissions = self.session.query(Submission).filter(
                Submission.assigned_document_id.in_(chunk),
                Submission.status.in_(("draft", "pending_review")),
            ).all()
            submission_ids = [submission.id for submission in submissions]
            if not submission_ids:
                continue
            reviewed = {
                submission_id
                for submission_id, in self.session.query(SubmissionReviewHistory.submission_id).filter(
                    SubmissionReviewHistory.event_type == "review_confirmed",
                    SubmissionReviewHistory.submission_id.in_(submission_ids),
                ).distinct().all()
            }
            assignments = {
                assignment.submission_id: assignment
                for assignment in self.session.query(SubmissionReviewAssignment).filter(
                    SubmissionReviewAssignment.submission_id.in_(submission_ids),
                ).all()
            }
            for submission in submissions:
                if submission.id in reviewed:
                    continue
                assignment = assignments.get(submission.id)
                if reviewer_user_id is None:
                    if assignment:
                        self.session.delete(assignment)
                        changed += 1
                elif reviewer_user_id in (submission.created_by_user_id, submission.submitted_by_user_id):
                    continue
                elif assignment:
                    if assignment.reviewer_user_id != reviewer_user_id:
                        assignment.reviewer_user_id = reviewer_user_id
                        changed += 1
                else:
                    self.session.add(SubmissionReviewAssignment(
                        submission_id=submission.id,
                        reviewer_user_id=reviewer_user_id,
                    ))
                    changed += 1
        return changed
