import pandas as pd
import os
import json
import logging
import shutil
import openpyxl
from copy import copy
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter


logger = logging.getLogger(__name__)


class ExcelTemplateError(ValueError):
    """The workbook cannot be interpreted as an input form."""


class ExcelExportError(RuntimeError):
    """The workbook or submission data cannot be exported safely."""


def _detect_excel_layout(excel_path):
    """Return the worksheet and zero-based header rows used by a template."""
    workbook = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    try:
        data_sheet = next(
            (
                name
                for name in workbook.sheetnames
                if name.strip().lower() == 'data'
                and workbook[name].sheet_state == 'visible'
            ),
            None,
        )
        sheet_name = data_sheet or next(
            (sheet.title for sheet in workbook.worksheets if sheet.sheet_state == 'visible'),
            workbook.sheetnames[0],
        )
    finally:
        workbook.close()

    preview = pd.read_excel(excel_path, sheet_name=sheet_name, header=None, nrows=50)
    row_counts = preview.notna().sum(axis=1).astype(int).tolist()
    candidates = [
        index
        for index in range(len(row_counts) - 1)
        if row_counts[index] > 0
        and row_counts[index + 1] > row_counts[index]
        and (index == 0 or row_counts[index - 1] <= row_counts[index])
    ]
    if not candidates:
        raise ValueError(f"Không nhận diện được các hàng tiêu đề trong sheet '{sheet_name}'.")

    header_start = max(candidates, key=lambda index: row_counts[index + 1] - row_counts[index])
    header_depth = 4 if data_sheet and header_start == 0 else 3
    header_rows = list(
        range(header_start, min(header_start + header_depth, len(row_counts)))
    )
    if len(header_rows) < 2:
        raise ValueError(f"Sheet '{sheet_name}' không có đủ hàng tiêu đề.")
    return sheet_name, header_rows



def _load_excel_headers(excel_path):
    try:
        sheet_name, header_rows = _detect_excel_layout(excel_path)
        df_head = pd.read_excel(
            excel_path,
            sheet_name=sheet_name,
            header=header_rows,
            nrows=0,
        )
        return sheet_name, df_head
    except Exception as exc:
        raise ExcelTemplateError(
            f"Không thể tự nhận diện biểu mẫu Excel: {exc}"
        ) from exc

def _build_field_schema(col_idx, levels, config, dicts):
    levels = [str(value).strip() for value in levels]
    levels = ["" if value.startswith('Unnamed:') else value for value in levels]
    cat = levels[0] if levels else ""
    field1 = levels[1] if len(levels) > 1 else ""
    
    # Skip 'Số TT' as user requested
    if 'số tt' in cat.lower() or 'số tt' in field1.lower():
        return None, None
    
    if not any(levels):
        return None, None

    col_1 = col_idx + 1
    label_parts = [value for value in levels[1:] if value]
        
    label = " - ".join(label_parts) if label_parts else cat
    
    if not cat:
        cat = "Thông tin chung"

    field_type = "text"
    options = []
    extract_mode = "none"
    
    if config and isinstance(config, dict):
        dd_rules = config.get("dropdown_rules", [])
        for rule in dd_rules:
            if str(rule.get("col")) == str(col_1):
                field_type = "dropdown"
                dict_name = rule.get("dictionary")
                options = dicts.get(dict_name, [])
                extract_mode = rule.get("extract_mode", "none")
                break
            
    field = {
        "col_index": col_idx,
        "label": label,
        "name": f"col_{col_idx}",
        "type": field_type,
        "options": options
    }
    if config and isinstance(config, dict):
        seps = config.get("separators", {})
        if str(col_1) in seps:
            field["separator_above"] = seps[str(col_1)]["title"]
            field["group_end"] = int(seps[str(col_1)]["group_end"]) if seps[str(col_1)].get("group_end") else None

    if field_type == "dropdown":
        field["extract_mode"] = extract_mode

    return cat, field

def get_form_schema(excel_path, dicts=None, config=None):
    """
    Detects the data worksheet and its header rows to construct a hierarchical form schema.
    Uses provided dicts or an empty dictionary.
    Optionally applies dynamic `config` (dict) to override hardcoded behaviors.
    """
    sheet_name, df_head = _load_excel_headers(excel_path)
    if dicts is None:
        dicts = {}

    schema = []
    current_category = ""
    category_fields = []
    
    for col_idx, col_tuple in enumerate(df_head.columns):
        levels = list(col_tuple) if isinstance(col_tuple, tuple) else [col_tuple]
        cat, field = _build_field_schema(col_idx, levels, config, dicts)
        
        if not field:
            continue
            
        if cat != current_category:
            if current_category:
                schema.append({
                    "category": current_category,
                    "fields": category_fields
                })
            current_category = cat
            category_fields = []
            
        category_fields.append(field)
        
    if current_category:
        schema.append({
            "category": current_category,
            "fields": category_fields
        })
        
    return schema

TIMESHEET_SHEET_TITLE = "Chấm công theo ngày"
TIMESHEET_HEADERS = ("Ngày", "Họ và tên", "Số hàng đã nhập", "Số hàng đã duyệt")
TIMESHEET_COLUMN_WIDTHS = (12, 32, 18, 18)


def _unique_sheet_title(workbook, title):
    existing = {name.casefold() for name in workbook.sheetnames}
    candidate = title
    suffix = 2
    while candidate.casefold() in existing:
        candidate = f"{title} ({suffix})"
        suffix += 1
    return candidate


def _append_timesheet_sheet(workbook, rows):
    """Thêm sheet chấm công ở CUỐI file; sheet dữ liệu và sheet đang mở giữ nguyên."""
    worksheet = workbook.create_sheet(_unique_sheet_title(workbook, TIMESHEET_SHEET_TITLE))
    worksheet.append(list(TIMESHEET_HEADERS))
    for cell in worksheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        worksheet.append([row.work_date, row.name, row.entered, row.reviewed])
        worksheet.cell(worksheet.max_row, 1).number_format = "DD/MM/YYYY"
    for column, width in enumerate(TIMESHEET_COLUMN_WIDTHS, start=1):
        worksheet.column_dimensions[get_column_letter(column)].width = width
    worksheet.freeze_panes = "A2"


def export_submissions_to_excel(
    template_file_path: str,
    submissions: list,
    download_path: str,
    timesheet_rows: list | None = None,
):
    """
    Exports a list of submissions into a provided Excel template.
    When ``timesheet_rows`` is given, a "Chấm công theo ngày" sheet is appended.
    Returns the path to the exported file.
    """
    workbook = None
    try:
        sheet_name, header_rows = _detect_excel_layout(template_file_path)
        shutil.copy(template_file_path, download_path)
        keep_vba = os.path.splitext(template_file_path)[1].lower() == '.xlsm'
        workbook = openpyxl.load_workbook(download_path, keep_vba=keep_vba)

        worksheet = workbook[sheet_name]
        data_start_row = max(header_rows) + 2

        # Capture only the cell frames before deleting sample/old data. Exported
        # values should use Excel's default font/fill/alignment/number format while
        # retaining the border layout designed by the template. Header rows above
        # data_start_row remain untouched.
        template_column_count = worksheet.max_column
        template_borders = [
            copy(worksheet.cell(data_start_row, column).border)
            for column in range(1, template_column_count + 1)
        ]

        if worksheet.max_row >= data_start_row:
            worksheet.delete_rows(
                data_start_row,
                worksheet.max_row - data_start_row + 1,
            )

        def process_value(_index, value):
            if value and " - " in str(value):
                parts = str(value).split(" - ", 1)
                if len(parts) == 2 and parts[0].strip().isdigit():
                    value = parts[0].strip()
            return value

        for row_offset, submission in enumerate(submissions):
            data_dict = json.loads(submission.data_json)
            target_row = data_start_row + row_offset

            for column, cell_border in enumerate(template_borders, start=1):
                worksheet.cell(target_row, column).border = copy(cell_border)
            target_dimension = worksheet.row_dimensions[target_row]
            target_dimension.height = None
            target_dimension.hidden = False
            target_dimension.outlineLevel = 0
            target_dimension.collapsed = False

            for key, value in data_dict.items():
                if key.startswith('col_'):
                    column_index = int(key.split('_')[1])
                    worksheet.cell(
                        row=target_row,
                        column=column_index + 1,
                        value=process_value(column_index, value),
                    )

        if timesheet_rows is not None:
            _append_timesheet_sheet(workbook, timesheet_rows)

        workbook.save(download_path)
        return download_path
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise ExcelExportError(f"Không thể tạo file Excel: {exc}") from exc
    finally:
        if workbook is not None:
            workbook.close()
