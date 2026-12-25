from server.models import AssignedDocument, ProjectDocumentAsset, Submission
from server.repositories.base import BaseRepository


class ProjectOcrScanRepository(BaseRepository[ProjectDocumentAsset]):
    """Đọc PDF của dự án cho việc quét OCR trước (DEMO-OCR). Chỉ đọc, không ghi."""

    model = ProjectDocumentAsset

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

    def waiting_documents_of_user(self, project_id: int, user_id: int) -> list[tuple[int, str, str]]:
        """(văn bản, tên file, SHA-256) của PDF người này đang giữ để nhập mà chưa có bản nhập nào."""
        entered = self.entered_document_ids(project_id)
        rows = self.session.query(
            AssignedDocument.id, AssignedDocument.uuid_filename, ProjectDocumentAsset.content_sha256
        ).join(ProjectDocumentAsset, ProjectDocumentAsset.assigned_document_id == AssignedDocument.id).filter(
            ProjectDocumentAsset.project_id == project_id,
            ProjectDocumentAsset.status == "active",
            AssignedDocument.assigned_to_user_id == user_id,
        ).order_by(ProjectDocumentAsset.id).all()
        return [tuple(row) for row in rows if row[0] not in entered]
