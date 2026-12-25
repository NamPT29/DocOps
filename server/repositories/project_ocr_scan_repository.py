from server.models import AssignedDocument, ProjectDocumentAsset, Submission
from server.repositories.base import BaseRepository


class ProjectOcrScanRepository(BaseRepository[ProjectDocumentAsset]):
    """Đọc PDF của dự án cho việc quét OCR trước (DEMO-OCR). Chỉ đọc, không ghi."""

    model = ProjectDocumentAsset

    def active_assets(self, project_id: int) -> list[ProjectDocumentAsset]:
        """PDF đang dùng, đã gắn văn bản nhập liệu, xếp theo đường dẫn."""
        return self.session.query(ProjectDocumentAsset).filter(
            ProjectDocumentAsset.project_id == project_id,
            ProjectDocumentAsset.status == "active",
            ProjectDocumentAsset.assigned_document_id.isnot(None),
        ).order_by(ProjectDocumentAsset.normalized_relative_path).all()

    def entered_document_ids(self, project_id: int) -> set[int]:
        rows = self.session.query(Submission.assigned_document_id).join(
            ProjectDocumentAsset, ProjectDocumentAsset.assigned_document_id == Submission.assigned_document_id
        ).filter(ProjectDocumentAsset.project_id == project_id).distinct().all()
        return {document_id for (document_id,) in rows}

    def asset_for_document(self, uuid_filename: str) -> ProjectDocumentAsset | None:
        return self.session.query(ProjectDocumentAsset).join(
            AssignedDocument, AssignedDocument.id == ProjectDocumentAsset.assigned_document_id
        ).filter(
            AssignedDocument.uuid_filename == uuid_filename,
            ProjectDocumentAsset.status == "active",
        ).first()
