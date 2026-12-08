"""Dự án đang chạy nhận cột mới thêm ở cuối biểu mẫu (lát MB2, người dùng chọn 08/12/2026).

Dự án chụp biểu mẫu lúc tạo (file bản lưu, schema, cấu hình). Dữ liệu nhập lưu theo vị trí cột (col_N), nên chỉ
nhận biểu mẫu mới khi mọi cột cũ giữ nguyên vị trí và tên: cột mới phải thêm ở cuối. Đổi tên, bỏ, chèn giữa cột cũ
thì từ chối (dữ liệu đã nhập sẽ lệch cột). Bản nhập cũ chưa có ô mới thì ô mới trống.
"""

import json
import logging

from fastapi import HTTPException

from server.repositories.project_repository import ProjectRepository
from server.repositories.template_repository import TemplateRepository
from server.services.handover_lock_service import ensure_project_editable
from server.services.project_admin_service import _project_snapshot_path
from server.services.project_service import _build_template_snapshot

logger = logging.getLogger(__name__)


def _fields(schema) -> list[tuple[int, str, str]]:
    fields = []
    for category in schema or []:
        for item in category.get("fields", []) if isinstance(category, dict) else []:
            if isinstance(item, dict) and item.get("name"):
                fields.append((int(item.get("col_index", -1)), str(item["name"]), str(item.get("label") or "")))
    return fields


def appended_fields(old_schema, new_schema) -> list[str]:
    """Nhãn các cột mới ở cuối. ValueError nếu biểu mẫu mới làm lệch cột cũ."""
    old = _fields(old_schema)
    new = _fields(new_schema)
    new_labels = {name: label for _index, name, label in new}
    changed = [
        f"{label} (cột {index + 1})" for index, name, label in old if new_labels.get(name) != label
    ]
    if changed:
        raise ValueError(
            "Biểu mẫu mới đổi tên, bỏ hoặc chèn cột vào giữa các cột đang dùng: "
            + ", ".join(changed)
            + ". Chỉ được thêm cột mới ở cuối biểu mẫu."
        )
    old_names = {name for _index, name, _label in old}
    return [label for _index, name, label in sorted(new) if name not in old_names]


def _no_new_column_message(template, new_schema, old_schema) -> str:
    """Nói rõ máy chủ đọc được gì, để biết file trên máy chủ có phải bản vừa sửa không."""
    new_fields = _fields(new_schema)
    last = sorted(new_fields)[-1][2] if new_fields else "(không có)"
    return (
        f"Biểu mẫu chưa có cột mới. File {template.filename} trên máy chủ đọc được {len(new_fields)} cột "
        f"(cột cuối: {last}); dự án đang có {len(_fields(old_schema))} cột. "
        "Thêm cột ở cuối file biểu mẫu Excel, tải lại biểu mẫu cùng tên rồi thử lại."
    )


def refresh_project_template(db, *, project_id: int) -> dict:
    repository = ProjectRepository(db)
    project = repository.lock_for_update(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    ensure_project_editable(db, project_id)
    template = TemplateRepository(db).get(project.template_id)
    if template is None or not template.is_active:
        raise HTTPException(status_code=404, detail="Biểu mẫu của dự án không còn hoặc đã ngừng sử dụng")

    snapshot = _build_template_snapshot(db, template)
    new_path = snapshot["absolute_path"]
    try:
        try:
            old_schema = json.loads(project.form_schema_json_snapshot or "[]")
        except (TypeError, ValueError):
            old_schema = []
        try:
            new_schema = json.loads(snapshot["schema_json"])
            added = appended_fields(old_schema, new_schema)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from None
        if not added:
            raise HTTPException(status_code=400, detail=_no_new_column_message(template, new_schema, old_schema))
        old_path = _project_snapshot_path(project.template_filename_snapshot)
        project.template_filename_snapshot = snapshot["filename"]
        project.form_schema_json_snapshot = snapshot["schema_json"]
        project.template_config_json_snapshot = snapshot["config_json"]
        db.commit()
    except BaseException:
        db.rollback()
        new_path.unlink(missing_ok=True)
        raise
    if old_path is not None:
        try:
            old_path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Không xóa được bản lưu biểu mẫu cũ của dự án %s", project_id)
    return {"project_id": project_id, "added_fields": added}
