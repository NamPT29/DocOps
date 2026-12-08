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


def suggest_document_number(db, *, document_id: int) -> dict:
    quality = SubmissionQualityRepository(db)
    project = quality.project_for_document(document_id)
    if project is None:
        return NO_SUGGESTION
    try:
        schema = json.loads(project.form_schema_json_snapshot or "[]")
    except (TypeError, ValueError):
        schema = []
    field = vb_field_columns(schema).get("codeNumber")
    if not field:
        return NO_SUGGESTION
    files = sorted(
        (asset for asset in quality.dossier_assets_for_document(document_id) if not is_cover_file(_filename(asset))),
        key=lambda asset: natural_key(_filename(asset)),
    )
    position = next((index for index, asset in enumerate(files) if asset.assigned_document_id == document_id), None)
    if not position:
        return {**NO_SUGGESTION, "field": field}
    earlier = files[:position]
    entries = NormalizationRepository(db).latest_submission_data_by_document(
        {asset.assigned_document_id for asset in earlier if asset.assigned_document_id is not None}
    )
    for asset in reversed(earlier):
        try:
            data = json.loads(entries.get(asset.assigned_document_id) or "{}")
        except (TypeError, ValueError):
            continue
        value = next_number(data.get(field, "")) if isinstance(data, dict) else None
        if value is not None:
            return {"field": field, "value": value, "from_file": _filename(asset)}
    return {**NO_SUGGESTION, "field": field}
