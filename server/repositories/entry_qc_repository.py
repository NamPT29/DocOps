from sqlalchemy import func, cast, Integer
from server.models import (
    Submission,
    SubmissionQualityAssessment,
)
from server.models_entry_qc import DossierEntryQcResult


def _chunks(values, size=500):
    values = sorted({value for value in values if value is not None})
    for start in range(0, len(values), size):
        yield values[start:start + size]


class EntryQcRepository:
    """Check nhập liệu theo bộ hồ sơ (XH5): số liệu tính trên các văn bản (PDF) của một bộ."""

    def __init__(self, session):
        self.session = session

    def quality_stats(self, document_ids):
        """Cộng đánh giá chất lượng của mọi bản nhập thuộc các văn bản của bộ."""
        totals = {"reports_assessed": 0, "error_reports": 0, "total_fields": 0, "error_fields": 0}
        for chunk in _chunks(document_ids):
            row = (
                self.session.query(
                    func.count(SubmissionQualityAssessment.submission_id).label("reports_assessed"),
                    func.sum(cast(SubmissionQualityAssessment.is_error_report, Integer)).label("error_reports"),
                    func.sum(SubmissionQualityAssessment.visible_field_count).label("total_fields"),
                    func.sum(SubmissionQualityAssessment.changed_field_count).label("error_fields"),
                )
                .select_from(Submission)
                .join(SubmissionQualityAssessment, SubmissionQualityAssessment.submission_id == Submission.id)
                .filter(Submission.assigned_document_id.in_(chunk))
                .first()
            )
            for key in totals:
                totals[key] += int(getattr(row, key) or 0)
        return totals

    def submission_count(self, document_ids) -> int:
        total = 0
        for chunk in _chunks(document_ids):
            total += int(
                self.session.query(func.count(Submission.id))
                .filter(Submission.assigned_document_id.in_(chunk))
                .scalar() or 0
            )
        return total

    def latest_assessments(self, document_ids) -> dict:
        """{document_id: (bản nhập mới nhất, đánh giá chất lượng hoặc None)}."""
        result = {}
        for chunk in _chunks(document_ids):
            latest_ids = (
                self.session.query(func.max(Submission.id))
                .filter(Submission.assigned_document_id.in_(chunk))
                .group_by(Submission.assigned_document_id)
            )
            rows = (
                self.session.query(Submission, SubmissionQualityAssessment)
                .outerjoin(SubmissionQualityAssessment, SubmissionQualityAssessment.submission_id == Submission.id)
                .filter(Submission.id.in_(latest_ids))
                .all()
            )
            for submission, assessment in rows:
                result[submission.assigned_document_id] = (submission, assessment)
        return result

    def has_submission_by_user(self, document_ids, user_id) -> bool:
        for chunk in _chunks(document_ids):
            row = (
                self.session.query(Submission.id)
                .filter(Submission.assigned_document_id.in_(chunk), Submission.created_by_user_id == user_id)
                .first()
            )
            if row is not None:
                return True
        return False

    def dossier_result(self, case_id, folder_key, round_no=1):
        return (
            self.session.query(DossierEntryQcResult)
            .filter(
                DossierEntryQcResult.case_id == case_id,
                DossierEntryQcResult.folder_key == folder_key,
                DossierEntryQcResult.round == round_no,
            )
            .first()
        )

    def dossier_results(self, project_id, round_no=1) -> dict:
        """{(case_id, folder_key): kết quả} của dự án."""
        rows = (
            self.session.query(DossierEntryQcResult)
            .filter(DossierEntryQcResult.project_id == project_id, DossierEntryQcResult.round == round_no)
            .all()
        )
        return {(row.case_id, row.folder_key): row for row in rows}

    def add_result(self, row: DossierEntryQcResult) -> DossierEntryQcResult:
        self.session.add(row)
        return row
