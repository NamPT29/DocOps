"""XE1: "Xuất Excel" của dự án chia 2 sheet (người dùng chọn 08/12/2026).

- Sheet "Hồ sơ": mỗi thư mục hồ sơ một dòng; các ô Bìa (cover_cols của biểu mẫu) lấy ở file bìa của hồ sơ, không có
  thì ở file đầu tiên đã nhập (cùng quy tắc với đóng gói bàn giao, MG1); kèm số văn bản.
- Sheet "Văn bản": mỗi PDF văn bản một dòng (bỏ file bìa), không có cột Bìa.
Màn nhập liệu và đóng gói bàn giao vẫn dùng Bìa như cũ; chỉ file xuất đổi cách trình bày.
"""
import json
import posixpath
from dataclasses import dataclass, field

from server.services.normalization_plan_service import is_cover_file
from server.utils.dossier_utils import dossier_folder_key


@dataclass
class DossierExportLayout:
    cover_columns: list[int]                       # chỉ số cột 0-based (col_N) của các ô Bìa
    cover_labels: dict[int, str]
    document_rows: list = field(default_factory=list)   # [(bản nhập, thư mục, tên file)]
    dossier_rows: list = field(default_factory=list)    # [{"folder", "values": {cột: giá trị}, "documents": n}]


def _cover_columns(template_config_json) -> list[int]:
    try:
        config = json.loads(template_config_json or "{}")
    except (TypeError, ValueError):
        return []
    columns = set()
    for value in (config.get("cover_cols") or []) if isinstance(config, dict) else []:
        if str(value).isdigit() and int(value) > 0:
            columns.add(int(value) - 1)
    return sorted(columns)


def _labels(form_schema_json) -> dict[int, str]:
    try:
        schema = json.loads(form_schema_json or "[]")
    except (TypeError, ValueError):
        return {}
    labels = {}
    for category in schema if isinstance(schema, list) else []:
        for item in category.get("fields", []) if isinstance(category, dict) else []:
            name = str(item.get("name") or "")
            if name.startswith("col_") and name[4:].isdigit():
                labels[int(name[4:])] = str(item.get("label") or name)
    return labels


def build_dossier_layout(submissions, document_paths, *, template_config_json, form_schema_json) -> DossierExportLayout:
    """submissions theo thứ tự xuất; document_paths: {văn bản: (đường dẫn PDF, khóa hộp)}."""
    columns = _cover_columns(template_config_json)
    labels = _labels(form_schema_json)
    layout = DossierExportLayout(cover_columns=columns,
                                 cover_labels={column: labels.get(column, f"Cột {column + 1}") for column in columns})
    dossiers: dict[str, dict] = {}
    for submission in submissions:
        relative_path, case_key = document_paths.get(submission.assigned_document_id, ("", ""))
        folder = dossier_folder_key(relative_path, case_key) if relative_path else ""
        filename = posixpath.basename(str(relative_path).replace("\\", "/"))
        dossier = dossiers.setdefault(folder, {"folder": folder, "cover": None, "first": None, "documents": 0})
        if filename and is_cover_file(filename):
            dossier["cover"] = dossier["cover"] or submission
            continue
        dossier["first"] = dossier["first"] or submission
        dossier["documents"] += 1
        layout.document_rows.append((submission, folder, filename))
    for dossier in dossiers.values():
        source = dossier["cover"] or dossier["first"]
        try:
            data = json.loads(source.data_json or "{}") if source is not None else {}
        except (TypeError, ValueError):
            data = {}
        layout.dossier_rows.append({
            "folder": dossier["folder"],
            "values": {column: data.get(f"col_{column}", "") for column in columns},
            "documents": dossier["documents"],
        })
    return layout
