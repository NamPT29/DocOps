"""XH11: Admin cập nhật PDF từ folder gốc; PDF có trong dự án mà không còn trong folder thì xóa hẳn.

Người dùng chọn 07/12/2026:
- xóa hẳn PDF (file trên máy chủ, văn bản, bản nhập); Admin xem danh sách và đồng ý trước khi xóa;
- bản nhập bị xóa vẫn tính công: mọi số liệu nhân viên ở trang Thống kê giữ nguyên (bảng removed_work_credits);
- bộ đã chốt Check nhập có file bị rút: chặn cả lần cập nhật, báo Admin "Mở lại bộ" (như thêm / thay file);
- bộ còn PDF khác: người đang giữ giữ nguyên; bộ hết PDF: thu hồi như XH10 (lý do dossier_removed).
"""
import json

from server.models import RemovedWorkCredit
from server.repositories.pdf_removal_repository import PdfRemovalRepository
from server.repositories.project_admin_repository import ProjectAdminRepository
from server.services.dossier_lock_service import ensure_upload_paths_editable
from server.utils.dossier_utils import dossier_folder_key, dossier_label, natural_key

PREVIEW_LIMIT = 20


def plan_folder_removal(db, project_id, manifest_normalized_paths) -> list[int]:
    """Id các PDF đang dùng không còn trong manifest (folder gốc vừa chọn). Bộ đã chốt bị rút file: 409."""
    keep = set(manifest_normalized_paths)
    missing = [(asset, case_row) for asset, case_row in PdfRemovalRepository(db).active_assets(project_id)
               if asset.normalized_relative_path not in keep]
    ensure_upload_paths_editable(db, project_id, [(asset.relative_path, case_row.case_key)
                                                  for asset, case_row in missing])
    return sorted(asset.id for asset, _case_row in missing)


def load_removal_ids(session) -> list[int]:
    try:
        values = json.loads(session.removal_asset_ids_json or "[]")
    except (TypeError, ValueError):
        return []
    return [int(value) for value in values if isinstance(value, int)]


def dump_removal_ids(asset_ids) -> str | None:
    asset_ids = sorted({int(value) for value in asset_ids})
    return json.dumps(asset_ids) if asset_ids else None


def _selected(repository, project_id, asset_ids):
    wanted = set(asset_ids)
    rows = repository.active_assets(project_id)
    return [(asset, case_row) for asset, case_row in rows if asset.id in wanted], rows


def removal_preview(db, project_id, asset_ids) -> dict | None:
    """Tóm tắt cho hộp thoại đồng ý: số PDF, số PDF đã có bản nhập, các bộ / hộp bị xóa hết."""
    if not asset_ids:
        return None
    repository = PdfRemovalRepository(db)
    selected, all_rows = _selected(repository, project_id, asset_ids)
    if not selected:
        return None
    counts = repository.submission_counts(asset.assigned_document_id for asset, _case in selected)
    removed_ids = {asset.id for asset, _case in selected}

    def dossier_of(asset, case_row):
        return case_row.id, dossier_folder_key(asset.relative_path, case_row.case_key)

    labels = {}
    for asset, case_row in selected:
        key = dossier_of(asset, case_row)
        labels[key] = dossier_label(case_row.display_name, case_row.case_key, key[1])
    remaining_dossiers = {dossier_of(asset, case_row) for asset, case_row in all_rows if asset.id not in removed_ids}
    remaining_cases = {case_row.id for asset, case_row in all_rows if asset.id not in removed_ids}
    emptied = sorted((key for key in labels if key not in remaining_dossiers), key=lambda key: natural_key(labels[key]))
    partial = sorted((key for key in labels if key in remaining_dossiers), key=lambda key: natural_key(labels[key]))
    boxes = sorted({case_row.display_name or case_row.case_key for _asset, case_row in selected
                    if case_row.id not in remaining_cases}, key=natural_key)
    with_entries = [asset for asset, _case in selected if counts.get(asset.assigned_document_id)]
    return {
        "pdf_count": len(selected),
        "pdf_with_entries": len(with_entries),
        "submission_count": sum(counts.get(asset.assigned_document_id, 0) for asset in with_entries),
        "box_count": len(boxes),
        "boxes": boxes[:PREVIEW_LIMIT],
        "emptied_dossier_count": len(emptied),
        "emptied_dossiers": [labels[key] for key in emptied][:PREVIEW_LIMIT],
        "partial_dossier_count": len(partial),
        "partial_dossiers": [labels[key] for key in partial][:PREVIEW_LIMIT],
    }


def remove_assets(db, project_id, asset_ids, *, actor_user_id) -> dict:
    """Xóa các PDF đã chọn (nếu còn đang dùng) cùng bản nhập; ghi công và nhật ký xóa. Trả tên file lưu để xóa
    trên đĩa SAU khi commit."""
    repository = PdfRemovalRepository(db)
    admin_repository = ProjectAdminRepository(db)
    selected, _rows = _selected(repository, project_id, asset_ids)
    ensure_upload_paths_editable(db, project_id, [(asset.relative_path, case_row.case_key)
                                                  for asset, case_row in selected])
    storage_filenames, removed_submissions = [], 0
    for asset, _case_row in selected:
        if asset.assigned_document_id is not None:
            pairs = repository.submissions_with_assessment(asset.assigned_document_id)
            for submission, assessment in pairs:
                repository.add_credit(RemovedWorkCredit(
                    project_id=project_id,
                    relative_path=asset.relative_path,
                    submission_status=submission.status,
                    input_user_id=submission.created_by_user_id,
                    entered_at=submission.created_at,
                    assessed_input_user_id=assessment.input_user_id if assessment else None,
                    reviewer_user_id=assessment.reviewer_user_id if assessment else None,
                    assessed_at=assessment.assessed_at if assessment else None,
                    visible_field_count=assessment.visible_field_count if assessment else None,
                    changed_field_count=assessment.changed_field_count if assessment else None,
                    is_error_report=assessment.is_error_report if assessment else None,
                    removed_by_user_id=actor_user_id,
                ))
            removed_submissions += repository.delete_submissions([submission.id for submission, _a in pairs])
        admin_repository.add_pdf_deletion_audit(asset, actor_user_id)
        if asset.storage_filename:
            storage_filenames.append(asset.storage_filename)
        admin_repository.delete_asset_graph(asset)
    db.flush()
    return {"removed_pdfs": len(selected), "removed_submissions": removed_submissions,
            "storage_filenames": storage_filenames}
