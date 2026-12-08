from sqlalchemy import func, cast, Integer
from server.models import (
    ProjectCase,
    ProjectDocumentAsset,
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

    def documents_submitted_by(self, document_ids, user_id) -> set[int]:
        """XH7 (BR-04): văn bản có bản nhập do người này tạo."""
        found = set()
        for chunk in _chunks(document_ids):
            found.update(
                document_id for (document_id,) in self.session.query(Submission.assigned_document_id)
                .filter(Submission.assigned_document_id.in_(chunk), Submission.created_by_user_id == user_id)
                .distinct()
                .all()
            )
        return found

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

    def delete_result(self, row: DossierEntryQcResult) -> None:
        self.session.delete(row)

    # XH6b (D11): khóa bộ hồ sơ đã chốt.
    def document_locations(self, document_ids) -> list[tuple]:
        """(case_id, case_key, tên hộp, đường dẫn PDF) của các văn bản (mọi trạng thái file)."""
        rows = []
        for chunk in _chunks(document_ids):
            rows.extend(
                self.session.query(
                    ProjectDocumentAsset.case_id, ProjectCase.case_key, ProjectCase.display_name,
                    ProjectDocumentAsset.relative_path,
                )
                .join(ProjectCase, ProjectCase.id == ProjectDocumentAsset.case_id)
                .filter(ProjectDocumentAsset.assigned_document_id.in_(chunk))
                .all()
            )
        return rows

    def document_dossier_locations(self, document_ids) -> dict[int, tuple]:
        """{document_id: (case_id, case_key, đường dẫn PDF)} của các văn bản thuộc dự án (XC1, D18)."""
        result = {}
        for chunk in _chunks(document_ids):
            for document_id, case_id, case_key, relative_path in (
                self.session.query(
                    ProjectDocumentAsset.assigned_document_id, ProjectDocumentAsset.case_id, ProjectCase.case_key,
                    ProjectDocumentAsset.relative_path,
                )
                .join(ProjectCase, ProjectCase.id == ProjectDocumentAsset.case_id)
                .filter(ProjectDocumentAsset.assigned_document_id.in_(chunk))
                .all()
            ):
                result[document_id] = (case_id, case_key, relative_path)
        return result

    def asset_location(self, asset_id) -> tuple | None:
        return (
            self.session.query(
                ProjectDocumentAsset.case_id, ProjectCase.case_key, ProjectCase.display_name,
                ProjectDocumentAsset.relative_path,
            )
            .join(ProjectCase, ProjectCase.id == ProjectDocumentAsset.case_id)
            .filter(ProjectDocumentAsset.id == asset_id)
            .first()
        )

    def project_cases(self, project_id) -> list[ProjectCase]:
        return self.session.query(ProjectCase).filter(ProjectCase.project_id == project_id).all()

    def finalized_keys(self, case_ids, round_no=1) -> set[tuple[int, str]]:
        """(case_id, folder_key) của các bộ đã có kết quả chốt, trong các hộp cho trước."""
        keys = set()
        for chunk in _chunks(case_ids):
            keys.update(
                self.session.query(DossierEntryQcResult.case_id, DossierEntryQcResult.folder_key)
                .filter(DossierEntryQcResult.case_id.in_(chunk), DossierEntryQcResult.round == round_no)
                .all()
            )
        return {(case_id, folder_key) for case_id, folder_key in keys}
