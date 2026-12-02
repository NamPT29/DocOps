"""Dữ liệu thô cho dashboard thống kê (tiến độ và sản lượng). Chỉ đọc, không commit."""
from sqlalchemy import func

from server.models import (
    CaseInputAssignment,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    Submission,
    SubmissionQualityAssessment,
    User,
)
from server.models_scan import CaseScanPackage


class AnalyticsRepository:
    def __init__(self, session):
        self.session = session

    def projects(self, project_id=None):
        query = self.session.query(Project.id, Project.name, Project.handover_locked_at)
        if project_id is not None:
            query = query.filter(Project.id == project_id)
        return query.order_by(Project.id).all()

    def users(self):
        return self.session.query(User.id, User.username, User.full_name, User.account_type, User.role).all()

    def active_asset_counts(self, project_ids):
        """{project_id: số PDF đang dùng}."""
        if not project_ids:
            return {}
        rows = self.session.query(
            ProjectDocumentAsset.project_id, func.count(ProjectDocumentAsset.id),
        ).filter(
            ProjectDocumentAsset.project_id.in_(project_ids),
            ProjectDocumentAsset.status == "active",
        ).group_by(ProjectDocumentAsset.project_id).all()
        return dict(rows)

    def submissions(self, project_ids):
        """Bản nhập gắn với PDF của dự án: (id, project_id, created_by, status, created_at)."""
        if not project_ids:
            return []
        return self.session.query(
            Submission.id,
            ProjectDocumentAsset.project_id,
            Submission.created_by_user_id,
            Submission.status,
            Submission.created_at,
        ).join(
            ProjectDocumentAsset,
            ProjectDocumentAsset.assigned_document_id == Submission.assigned_document_id,
        ).filter(
            ProjectDocumentAsset.project_id.in_(project_ids),
            ProjectDocumentAsset.status == "active",
        ).all()

    def assessments(self, project_ids):
        """Kết quả kiểm duyệt: (project_id, input_user, reviewer, số trường hiện, số trường sửa, lỗi, lúc kiểm)."""
        if not project_ids:
            return []
        return self.session.query(
            ProjectDocumentAsset.project_id,
            SubmissionQualityAssessment.input_user_id,
            SubmissionQualityAssessment.reviewer_user_id,
            SubmissionQualityAssessment.visible_field_count,
            SubmissionQualityAssessment.changed_field_count,
            SubmissionQualityAssessment.is_error_report,
            SubmissionQualityAssessment.assessed_at,
        ).join(
            Submission, Submission.id == SubmissionQualityAssessment.submission_id,
        ).join(
            ProjectDocumentAsset,
            ProjectDocumentAsset.assigned_document_id == Submission.assigned_document_id,
        ).filter(
            ProjectDocumentAsset.project_id.in_(project_ids),
            ProjectDocumentAsset.status == "active",
            SubmissionQualityAssessment.assessed_at.isnot(None),
        ).all()

    def scan_packages(self, project_ids):
        """Gói scan đã xử lý xong: (project_id, case_id, người scan, người nộp, số trang, trang quy A4, lúc xong)."""
        if not project_ids:
            return []
        return self.session.query(
            ProjectCase.project_id,
            CaseScanPackage.case_id,
            CaseScanPackage.scanned_by_user_id,
            CaseScanPackage.submitted_by_user_id,
            CaseScanPackage.total_pages,
            CaseScanPackage.total_a4_equivalent,
            func.coalesce(CaseScanPackage.finished_at, CaseScanPackage.started_at).label("created_at"),
        ).join(
            ProjectCase, ProjectCase.id == CaseScanPackage.case_id,
        ).filter(
            ProjectCase.project_id.in_(project_ids),
            CaseScanPackage.status == "done",
        ).all()

    def open_input_assignments(self, project_ids):
        """Giao nhập còn hiệu lực: (project_id, case_id, user_id, due_at)."""
        if not project_ids:
            return []
        return self.session.query(
            CaseInputAssignment.project_id,
            CaseInputAssignment.case_id,
            CaseInputAssignment.user_id,
            CaseInputAssignment.due_at,
        ).filter(
            CaseInputAssignment.project_id.in_(project_ids),
            CaseInputAssignment.ended_at.is_(None),
        ).all()
