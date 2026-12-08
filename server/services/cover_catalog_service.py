"""Tạo mục lục QC-16 từ dữ liệu bìa đã nhập (lát MB1, người dùng chọn 08/12/2026).

Mỗi thư mục hồ sơ (<Năm>/<Hộp>/<Hồ sơ>) là một dòng. Ô bìa lấy ở bản nhập mới nhất của file bìa (tên có "bia");
thư mục không có file bìa, hoặc file bìa chưa nhập, thì lấy ở file đầu tiên đã nhập (ô bìa chép sang mọi file của bộ).
Mã phông, Tên phông, Mục lục số lấy ở Cài đặt dự án (bìa để trống các ô này). Thời hạn bảo quản lấy ở ô bìa
"Thời hạn bảo quản" nếu biểu mẫu có: "Vĩnh viễn" -> 01, có thời hạn ("50 năm", "lâu dài") -> 02 (QC-13).
Chỉ đọc: file tạo ra để người quản lý soát lại rồi nhập ở Mục lục hồ sơ như file mục lục thường.
"""

import io
import json
import re

from fastapi import HTTPException
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from server.repositories.normalization_repository import NormalizationRepository
from server.services.arrangement_catalog_parser import (
    CATALOG_COLUMNS,
    CATALOG_SHEET,
    MAINTENANCE_CODES,
    CatalogValueError,
    parse_dossier_number,
)
from server.services.handover_package_service import _normalize_label, clean_text
from server.services.normalization_plan_service import _case_box, _location, is_cover_file, natural_key
from server.services.project_policy_service import get_effective_policy

# Trường mục lục -> nhãn ô biểu mẫu (so sau khi bỏ dấu, chữ thường).
FIELD_ALIASES = {
    "title": ("tieu de ho so", "tieu de"),
    "start_date": ("thoi gian bat dau", "tu ngay"),
    "end_date": ("thoi gian ket thuc", "den ngay"),
    "maintenance_code": ("thoi han bao quan",),
    "sheet_count": ("so to",),
}
NO_ENTRY = "Chưa nhập bìa"
NO_MAINTENANCE_FIELD = "Biểu mẫu chưa có ô Thời hạn bảo quản"
_LIMITED_TERM = re.compile(r"\d+\s*nam\b")


def cover_field_columns(schema) -> dict[str, str]:
    """Trường mục lục -> tên ô (col_N) trong dữ liệu nhập, dò theo nhãn cột biểu mẫu."""
    alias_to_field = {alias: field for field, aliases in FIELD_ALIASES.items() for alias in aliases}
    columns: dict[str, str] = {}
    for category in schema or []:
        for item in category.get("fields", []) if isinstance(category, dict) else []:
            field = alias_to_field.get(_normalize_label(item.get("label")))
            if field and field not in columns and item.get("name"):
                columns[field] = item["name"]
    return columns


def maintenance_code(value) -> str | None:
    """THBQ trên bìa -> mã QC-13. Trống -> "", không hiểu -> None."""
    text = _normalize_label(value)
    if not text:
        return ""
    if text in MAINTENANCE_CODES:
        return text
    if text in {"1", "vv"} or "vinh vien" in text:
        return "01"
    if text in {"2", "ld"} or "lau dai" in text or "co thoi han" in text or _LIMITED_TERM.search(text):
        return "02"
    return None


def _sheet_count(value) -> str:
    text = clean_text(value)
    return text if text.isdigit() else ""


def _entry(raw: str | None) -> dict:
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def build_cover_catalog(db, *, project_id: int) -> dict:
    repository = NormalizationRepository(db)
    project = repository.get(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    policy = get_effective_policy(db, project_id=project_id)
    try:
        schema = json.loads(project.form_schema_json_snapshot or "[]")
    except (TypeError, ValueError):
        schema = []
    columns = cover_field_columns(schema)

    cases = {case_row.id: case_row for case_row in repository.cases(project_id)}
    groups: dict[tuple, list] = {}
    skipped = []
    for asset in repository.active_assets(project_id):
        folder, filename = _location(asset, project.case_level)
        if folder is None:
            skipped.append(asset.relative_path or filename)
            continue
        groups.setdefault((asset.case_id, folder), []).append((filename, asset))
    document_ids = {
        asset.assigned_document_id
        for files in groups.values() for _name, asset in files if asset.assigned_document_id is not None
    }
    entries = repository.latest_submission_data_by_document(document_ids)

    rows = []
    for (case_id, folder), files in groups.items():
        case_row = cases.get(case_id)
        year, box = _case_box(case_row) if case_row else (None, None)
        try:
            number, suffix = parse_dossier_number(folder)
        except CatalogValueError:
            number, suffix = None, ""
        ordered = sorted(files, key=lambda item: (not is_cover_file(item[0]), natural_key(item[0])))
        data = None
        for _name, asset in ordered:
            if asset.assigned_document_id in entries:
                data = _entry(entries[asset.assigned_document_id])
                break
        notes = []
        if data is None:
            notes.append(NO_ENTRY)
            data = {}

        def value(field):
            return clean_text(data.get(columns[field], "")) if field in columns else ""

        code = ""
        if "maintenance_code" not in columns:
            notes.append(NO_MAINTENANCE_FIELD)
        else:
            raw = value("maintenance_code")
            mapped = maintenance_code(raw)
            if mapped is None:
                notes.append(f"Không hiểu Thời hạn bảo quản trên bìa: {raw}")
            else:
                code = mapped
        sheets = _sheet_count(value("sheet_count"))
        if value("sheet_count") and not sheets:
            notes.append(f"Số tờ không phải số: {value('sheet_count')}")
        rows.append({
            "sort": (year is None, year or 0, box or 0, number is None, number or 0, suffix, natural_key(folder)),
            "fonds_code": policy.get("fonds_code") or "",
            "fonds_name": policy.get("fonds_name") or "",
            "catalog_number": policy.get("catalog_number") or "",
            "box_year": str(year) if year is not None else "",
            "box_number": f"{box:03d}" if box is not None else "",
            "dossier": folder,
            "file_notation": "",
            "title": value("title"),
            "start_date": value("start_date"),
            "end_date": value("end_date"),
            "maintenance_code": code,
            "sheet_count": sheets,
            "term": "",
            "bad_paper": "",
            "note": "; ".join(notes),
        })
    rows.sort(key=lambda row: row["sort"])
    for index, row in enumerate(rows, start=1):
        row["stt"] = index
        del row["sort"]
    return {"project": {"id": project.id, "name": project.name}, "rows": rows, "skipped": skipped}


def cover_catalog_workbook(catalog: dict) -> bytes:
    """File .xlsx đúng mẫu QC-16 (sheet Muc_luc, Danh_muc); ô bắt buộc còn trống tô vàng."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = CATALOG_SHEET
    sheet.append([f"{column.label} (*)" if column.required else column.label for column in CATALOG_COLUMNS])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    missing = PatternFill("solid", fgColor="FFF2CC")
    for row in catalog["rows"]:
        sheet.append([row[column.key] for column in CATALOG_COLUMNS])
        for column_index, column in enumerate(CATALOG_COLUMNS, start=1):
            cell = sheet.cell(sheet.max_row, column_index)
            cell.number_format = "@"
            if column.required and row[column.key] in ("", None):
                cell.fill = missing
    sheet.freeze_panes = "A2"
    for letter, width in zip("ABCDEFGHIJKLMNOP", (6, 12, 24, 12, 8, 9, 10, 14, 60, 18, 18, 18, 8, 18, 9, 50)):
        sheet.column_dimensions[letter].width = width

    codes = workbook.create_sheet("Danh_muc")
    codes.append(["Mã THBQ", "Nhãn"])
    for code, label in MAINTENANCE_CODES.items():
        codes.append([code, label])
    notes = workbook.create_sheet("Huong_dan")
    for line in (
        "Mục lục tạo từ dữ liệu bìa đã nhập. Soát lại rồi nhập ở Mục lục hồ sơ như file mục lục thường.",
        "Ô tô vàng là ô bắt buộc còn trống: điền theo bìa hoặc Cài đặt dự án (Mã phông, Tên phông, Mục lục số).",
        "Thời hạn bảo quản: 01 = Vĩnh viễn, 02 = Có thời hạn (ví dụ 50 năm).",
        "Cột Ghi chú cho biết dòng nào chưa nhập bìa hoặc không đọc được giá trị.",
        *(f"Không có thư mục hồ sơ, bỏ qua: {path}" for path in catalog["skipped"]),
    ):
        notes.append([line])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
