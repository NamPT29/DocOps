"""Dữ liệu thô cho dashboard thống kê (tiến độ và sản lượng). Chỉ đọc, không commit."""
from sqlalchemy import func

from server.models import (
    Project,
    ProjectDocumentAsset,
    RemovedWorkCredit,
    Submission,
    SubmissionQualityAssessment,
    User,
)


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

    def removed_credits(self, project_ids):
        """XH11: công của bản nhập đã xóa cùng PDF (Admin cập nhật PDF): vẫn tính cho nhân viên."""
        if not project_ids:
            return []
        return self.session.query(
            RemovedWorkCredit.project_id,
            RemovedWorkCredit.input_user_id,
            RemovedWorkCredit.entered_at,
            RemovedWorkCredit.assessed_input_user_id,
            RemovedWorkCredit.reviewer_user_id,
            RemovedWorkCredit.visible_field_count,
            RemovedWorkCredit.changed_field_count,
            RemovedWorkCredit.is_error_report,
            RemovedWorkCredit.assessed_at,
        ).filter(RemovedWorkCredit.project_id.in_(project_ids)).all()
