"""Đề xuất "Số của văn bản" khi mở file kế tiếp (lát SN1, người dùng chọn 08/12/2026).

Số đề xuất = số đã lưu của file văn bản gần nhất phía trước trong cùng bộ hồ sơ (theo thứ tự tên file) + 1.
File phía trước chưa lưu số (hoặc số không phải chữ số) thì lùi tiếp về file trước nữa. Số có số 0 đầu giữ độ dài
("003" -> "004"). Hai file liền nhau có thể nhảy số (003 rồi 007): vẫn chỉ +1 từ file gần nhất, người nhập sửa tay.
Chỉ đọc, không ghi gì.
"""

import json

from server.repositories.normalization_repository import NormalizationRepository
from server.repositories.submission_quality_repository import SubmissionQualityRepository
from server.services.handover_package_service import clean_text, vb_field_columns
from server.services.normalization_plan_service import is_cover_file, natural_key

NO_SUGGESTION = {"field": None, "value": None, "from_file": None}


def _filename(asset) -> str:
    return str(asset.relative_path or asset.original_filename or "").replace("\\", "/").rsplit("/", 1)[-1]


def next_number(value) -> str | None:
    text = clean_text(value)
    if not text.isdigit():
        return None
    return str(int(text) + 1).zfill(len(text))


# SN2: ô được gợi ý chọn (danh sách hiện khi bấm vào ô) -> số giá trị: Ngày ký của file ngay trước, 2 Người ký gần nhất.
CHOICE_FIELDS = (("issuedDate", 1), ("Người ký", 2))


def _previous_entries(db, quality, document_id: int) -> list[tuple[str, dict]]:
    """(tên file, dữ liệu lưu mới nhất) của các file văn bản phía trước cùng bộ, gần nhất trước."""
    files = sorted(
        (asset for asset in quality.dossier_assets_for_document(document_id) if not is_cover_file(_filename(asset))),
        key=lambda asset: natural_key(_filename(asset)),
    )
    position = next((index for index, asset in enumerate(files) if asset.assigned_document_id == document_id), None)
    if not position:
        return []
    earlier = files[:position]
    entries = NormalizationRepository(db).latest_submission_data_by_document(
        {asset.assigned_document_id for asset in earlier if asset.assigned_document_id is not None}
    )
    result = []
    for asset in reversed(earlier):
        try:
            data = json.loads(entries.get(asset.assigned_document_id) or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and asset.assigned_document_id in entries:
            result.append((_filename(asset), data))
    return result


def suggest_document_number(db, *, document_id: int) -> dict:
    """Số đề xuất (+1) và danh sách gợi ý chọn cho Ngày ký, Người ký ("choices": {tên ô: [giá trị]})."""
    quality = SubmissionQualityRepository(db)
    project = quality.project_for_document(document_id)
    if project is None:
        return {**NO_SUGGESTION, "choices": {}}
    try:
        schema = json.loads(project.form_schema_json_snapshot or "[]")
    except (TypeError, ValueError):
        schema = []
    columns = vb_field_columns(schema)
    field = columns.get("codeNumber")
    previous = _previous_entries(db, quality, document_id)
    result = {**NO_SUGGESTION, "field": field, "choices": {}}
    if field:
        for filename, data in previous:
            value = next_number(data.get(field, ""))
            if value is not None:
                result.update(value=value, from_file=filename)
                break
    for key, limit in CHOICE_FIELDS:
        column = columns.get(key)
        if not column:
            continue
        values: list[str] = []
        for _filename_, data in previous:
            value = clean_text(data.get(column, ""))
            if value and value not in values:
                values.append(value)
            if len(values) >= limit:
                break
        if values:
            result["choices"][column] = values
    return result
