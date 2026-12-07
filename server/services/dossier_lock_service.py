"""Khóa bộ hồ sơ sau khi chốt Check nhập liệu (XH6b; kế hoạch giao việc theo bộ hồ sơ, D11).

Người dùng chọn 07/12/2026 (rà fa5a90c thấy kết quả chốt không mất hiệu lực khi bản nhập đổi hoặc có thêm PDF): bộ hồ
sơ đã có kết quả chốt (đạt, không đạt, đã xác nhận) thì không ai được sửa, nộp lại, duyệt lại, chuyển về chờ duyệt,
xóa bản nhập của PDF thuộc bộ; không tải thêm / cập nhật / xóa PDF của bộ. Máy chủ trả 409 ``dossier_entry_qc_finalized``.
Muốn sửa thì Admin "Mở lại bộ" (entry_qc_service.reopen_dossier_entry_qc): kết quả chốt mất hiệu lực, bộ phải chốt lại.

Bộ của một PDF tính như mọi chỗ khác (dossier_utils.dossier_folder_key). Khóa bàn giao (423) kiểm trước khóa bộ.
"""

from fastapi import HTTPException

from server.repositories.entry_qc_repository import EntryQcRepository
from server.utils.dossier_utils import dossier_folder_key, dossier_label, natural_key

LOCKED_CODE = "dossier_entry_qc_finalized"


def finalized_error(labels) -> HTTPException:
    labels = list(labels)
    names = ", ".join(labels[:3]) + (" …" if len(labels) > 3 else "")
    return HTTPException(status_code=409, detail={
        "code": LOCKED_CODE,
        "message": f"Bộ hồ sơ đã chốt Check nhập liệu, không sửa được: {names}. "
                   "Admin bấm “Mở lại bộ” trong hộp thoại Check nhập nếu cần sửa.",
    })


def _locked_labels(repository, locations) -> list[str]:
    """locations: (case_id, case_key, tên hộp, đường dẫn PDF); trả tên các bộ đã chốt (không trùng, thứ tự tự nhiên)."""
    locations = [location for location in locations if location[0] is not None]
    if not locations:
        return []
    finalized = repository.finalized_keys({case_id for case_id, *_rest in locations})
    labels = {}
    for case_id, case_key, case_name, relative_path in locations:
        folder_key = dossier_folder_key(relative_path, case_key)
        if (case_id, folder_key) in finalized:
            labels[(case_key, folder_key)] = dossier_label(case_name, case_key, folder_key)
    return [labels[key] for key in sorted(labels, key=lambda key: (natural_key(key[0]), natural_key(key[1])))]


def ensure_documents_editable(db, document_ids) -> None:
    """Chặn sửa bản nhập của văn bản thuộc bộ đã chốt (gọi từ handover_lock_service.ensure_*_editable)."""
    document_ids = {document_id for document_id in document_ids if document_id is not None}
    if not document_ids:
        return
    repository = EntryQcRepository(db)
    labels = _locked_labels(repository, repository.document_locations(document_ids))
    if labels:
        raise finalized_error(labels)


def ensure_asset_editable(db, asset_id) -> None:
    """Xóa PDF của bộ đã chốt bị chặn."""
    repository = EntryQcRepository(db)
    location = repository.asset_location(asset_id)
    labels = _locked_labels(repository, [location] if location else [])
    if labels:
        raise finalized_error(labels)


def ensure_upload_paths_editable(db, project_id, items) -> None:
    """Tải thêm / cập nhật PDF: items = (đường dẫn, khóa hộp) của các file sẽ ghi (mới hoặc đổi nội dung).

    Một file rơi vào bộ đã chốt thì từ chối cả lần tải (người dùng chọn 07/12/2026), lời liệt kê các bộ.
    """
    items = list(items)
    if not items:
        return
    repository = EntryQcRepository(db)
    cases = {case_row.case_key.casefold(): case_row for case_row in repository.project_cases(project_id)}
    locations = []
    for relative_path, case_key in items:
        case_row = cases.get(str(case_key or "").casefold())
        if case_row is not None:  # hộp mới: chưa có bộ nào chốt
            locations.append((case_row.id, case_row.case_key, case_row.display_name, relative_path))
    labels = _locked_labels(repository, locations)
    if labels:
        raise finalized_error(labels)
