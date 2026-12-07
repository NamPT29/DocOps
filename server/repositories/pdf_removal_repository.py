"""XH11: xóa PDF không còn trong folder gốc khi Admin cập nhật PDF (kể cả bản nhập), giữ công. Không commit."""
from sqlalchemy import func

from server.models import (
    ProjectCase,
    ProjectDocumentAsset,
    RemovedWorkCredit,
    Submission,
    SubmissionQualityAssessment,
    SubmissionReviewAssignment,
    SubmissionReviewFieldHistory,
    SubmissionReviewHistory,
    SubmissionReviewSeen,
    SubmissionViewPresence,
)


def _chunks(values, size=500):
    values = sorted({value for value in values if value is not None})
    for start in range(0, len(values), size):
        yield values[start:start + size]


class PdfRemovalRepository:
    def __init__(self, session):
        self.session = session

    def active_assets(self, project_id) -> list[tuple[ProjectDocumentAsset, ProjectCase]]:
        return (
            self.session.query(ProjectDocumentAsset, ProjectCase)
            .join(ProjectCase, ProjectCase.id == ProjectDocumentAsset.case_id)
            .filter(ProjectDocumentAsset.project_id == project_id, ProjectDocumentAsset.status == "active")
            .order_by(ProjectCase.case_key, ProjectDocumentAsset.relative_path, ProjectDocumentAsset.id)
            .all()
        )

    def submission_counts(self, document_ids) -> dict[int, int]:
        counts = {}
        for chunk in _chunks(document_ids):
            counts.update(
                self.session.query(Submission.assigned_document_id, func.count(Submission.id))
                .filter(Submission.assigned_document_id.in_(chunk))
                .group_by(Submission.assigned_document_id)
                .all()
            )
        return counts

    def submissions_with_assessment(self, document_id) -> list[tuple]:
        return (
            self.session.query(Submission, SubmissionQualityAssessment)
            .outerjoin(SubmissionQualityAssessment, SubmissionQualityAssessment.submission_id == Submission.id)
            .filter(Submission.assigned_document_id == document_id)
            .order_by(Submission.id)
            .all()
        )

    def add_credit(self, credit: RemovedWorkCredit) -> None:
        self.session.add(credit)

    def delete_submissions(self, submission_ids) -> int:
        """Xóa bản nhập cùng mọi dòng trỏ tới nó (không trông vào ON DELETE CASCADE: SQLite có thể tắt khóa ngoại)."""
        removed = 0
        for chunk in _chunks(submission_ids):
            for model in (SubmissionViewPresence, SubmissionReviewAssignment, SubmissionReviewSeen,
                          SubmissionReviewFieldHistory, SubmissionReviewHistory, SubmissionQualityAssessment):
                self.session.query(model).filter(model.submission_id.in_(chunk)).delete(synchronize_session=False)
            removed += self.session.query(Submission).filter(Submission.id.in_(chunk)).delete(
                synchronize_session=False)
        return removed
