"""XE1: "Xuất Excel" của dự án chia sheet "Hồ sơ" (thông tin Bìa) / "Văn bản" (bỏ cột Bìa và dòng file bìa).

Người dùng chọn 08/12/2026: chỉ đổi file xuất (màn nhập liệu, đóng gói bàn giao vẫn dùng Bìa); ô Bìa trống tô vàng.
"""
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import openpyxl
from sqlalchemy.orm import sessionmaker

from server import export_worker
from server.services import export_job_service
from server.services.excel_service import export_submissions_to_excel
from server.services.project_export_layout import build_dossier_layout
from tests.test_dossier_entry_qc import _submit, w  # noqa: F401

SAMPLE = Path(__file__).resolve().parents[1] / "docs" / "standards" / "Mau_Ho_So_Van_Ban.xlsx"
# Như biểu mẫu BoYTe: 4 ô Bìa đầu, 7 ô văn bản, rồi ô Bìa "Thời hạn bảo quản" thêm ở cuối (cột 12, MB2).
COVER_COLS = [1, 2, 3, 4, 12]
LABELS = ["Tiêu đề hồ sơ", "Thời gian bắt đầu", "Thời gian kết thúc", "Số tờ",
          "Tên cơ quan, tổ chức ban hành văn bản", "Số của văn bản", "Ký hiệu của văn bản",
          "Ngày ký (Ngày, tháng, năm văn bản)", "Thể loại văn bản", "Trích yếu nội dung", "Người ký",
          "Thời hạn bảo quản"]
SCHEMA = json.dumps([{"category": "x", "fields": [
    {"name": f"col_{index}", "label": label} for index, label in enumerate(LABELS)]}])
CONFIG = json.dumps({"cover_cols": COVER_COLS})


def _template(tmp_path):
    path = tmp_path / "bieu_mau.xlsx"
    shutil.copy(SAMPLE, path)
    book = openpyxl.load_workbook(path)
    sheet = book.worksheets[0]
    sheet.cell(1, 12, "Thông tin hồ sơ (Bìa)")
    sheet.cell(2, 12, "Thời hạn bảo quản")
    sheet.column_dimensions["E"].width = 41
    sheet.column_dimensions["J"].width = 63
    book.save(path)
    book.close()
    return str(path)


def _entry(submission_id, document_id, values):
    return SimpleNamespace(id=submission_id, assigned_document_id=document_id,
                           data_json=json.dumps({f"col_{index}": value for index, value in values.items()}))


def _bia(title, sheets, term=""):
    return {0: title, 1: "", 2: "", 3: sheets, 11: term}


def _doc(number, notation, title="", sheets=""):
    return {0: title, 3: sheets, 4: "BỘ Y TẾ", 5: number, 6: notation, 7: "04/01/2005", 8: "Quyết định",
            9: f"Trích yếu {number}", 10: "Người ký"}


PATHS = {
    1: ("2005/001/01/0000001.pdf", "2005/001"), 2: ("2005/001/01/0000002.pdf", "2005/001"),
    3: ("2005/001/01/BIA.pdf", "2005/001"),
    4: ("2005/001/02/0000001.pdf", "2005/001"),   # hồ sơ không có file bìa: lấy Bìa ở file đầu tiên
}


def _submissions():
    return [
        _entry(11, 1, _doc("01", "/QĐ-BYT", title="Bìa chép ở văn bản", sheets="290")),
        _entry(12, 2, _doc("02", "/QĐ-BYT", title="Bìa chép ở văn bản", sheets="290")),
        _entry(13, 3, _bia("Tập lưu quyết định của Bộ Y Tế", "290", "Vĩnh viễn")),
        _entry(14, 4, _doc("111", "/QĐ-BYT", title="Tập lưu quyết định đi", sheets="")),
    ]


def test_layout_takes_cover_from_cover_file_else_first_entry_and_drops_cover_rows():
    layout = build_dossier_layout(_submissions(), PATHS, template_config_json=CONFIG, form_schema_json=SCHEMA)
    assert layout.cover_columns == [0, 1, 2, 3, 11]
    assert [layout.cover_labels[column] for column in layout.cover_columns] == [
        "Tiêu đề hồ sơ", "Thời gian bắt đầu", "Thời gian kết thúc", "Số tờ", "Thời hạn bảo quản"]
    assert [(row[0].id, row[1], row[2]) for row in layout.document_rows] == [
        (11, "2005/001/01", "0000001.pdf"), (12, "2005/001/01", "0000002.pdf"), (14, "2005/001/02", "0000001.pdf")]
    assert layout.dossier_rows == [
        {"folder": "2005/001/01", "documents": 2,
         "values": {0: "Tập lưu quyết định của Bộ Y Tế", 1: "", 2: "", 3: "290", 11: "Vĩnh viễn"}},
        {"folder": "2005/001/02", "documents": 1,
         "values": {0: "Tập lưu quyết định đi", 1: "", 2: "", 3: "", 11: ""}},
    ]
    # Biểu mẫu không khai báo ô Bìa: sheet Hồ sơ chỉ có thư mục và số văn bản, vẫn bỏ dòng file bìa.
    bare = build_dossier_layout(_submissions(), PATHS, template_config_json="{}", form_schema_json=SCHEMA)
    assert bare.cover_columns == [] and len(bare.document_rows) == 3
    assert bare.dossier_rows[0] == {"folder": "2005/001/01", "documents": 2, "values": {}}


def test_export_writes_dossier_sheet_and_document_sheet_without_cover(tmp_path):
    layout = build_dossier_layout(_submissions(), PATHS, template_config_json=CONFIG, form_schema_json=SCHEMA)
    output = tmp_path / "DuAn.xlsx"
    export_submissions_to_excel(_template(tmp_path), _submissions(), str(output), timesheet_rows=[],
                                dossier_layout=layout)
    book = openpyxl.load_workbook(output)
    try:
        assert book.sheetnames == ["Hồ sơ", "Văn bản", "Chấm công theo ngày"]
        assert book.active.title == "Hồ sơ"

        dossiers = book["Hồ sơ"]
        rows = [list(row) for row in dossiers.iter_rows(values_only=True)]
        assert rows[0] == ["Thư mục", "Tiêu đề hồ sơ", "Thời gian bắt đầu", "Thời gian kết thúc", "Số tờ",
                           "Thời hạn bảo quản", "Số văn bản"]
        assert rows[1] == ["2005/001/01", "Tập lưu quyết định của Bộ Y Tế", None, None, "290", "Vĩnh viễn", 2]
        assert rows[2] == ["2005/001/02", "Tập lưu quyết định đi", None, None, None, None, 1]
        yellow = {(cell.row, cell.column) for row in dossiers.iter_rows() for cell in row
                  if cell.fill.fill_type == "solid" and cell.fill.start_color.rgb.endswith("FFFF00")}
        assert yellow == {(2, 3), (2, 4), (3, 3), (3, 4), (3, 5), (3, 6)}, "chỉ ô Bìa còn trống"

        documents = book["Văn bản"]
        header = [cell.value for cell in documents[2]]
        assert header == ["Tên cơ quan, tổ chức ban hành văn bản", "Số của văn bản", "Ký hiệu của văn bản",
                          "Ngày ký (Ngày, tháng, năm văn bản)", "Thể loại văn bản", "Trích yếu nội dung",
                          "Người ký", "Thư mục", "Tên file"]
        assert documents["A1"].value == "Thông tin văn bản"
        assert [str(merged) for merged in documents.merged_cells.ranges] == ["A1:G1"], "ô gộp dời theo cột còn lại"
        data = [list(row) for row in documents.iter_rows(min_row=3, values_only=True)]
        assert [(row[1], row[2], row[7], row[8]) for row in data] == [
            ("01", "/QĐ-BYT", "2005/001/01", "0000001.pdf"), ("02", "/QĐ-BYT", "2005/001/01", "0000002.pdf"),
            ("111", "/QĐ-BYT", "2005/001/02", "0000001.pdf")]
        assert "Tập lưu quyết định của Bộ Y Tế" not in {value for row in data for value in row}, "không còn dòng bìa"
        assert documents.column_dimensions["A"].width == 41 and documents.column_dimensions["F"].width == 63
        assert documents.max_column == 9
    finally:
        book.close()


def test_template_export_without_layout_is_unchanged(tmp_path):
    output = tmp_path / "BaoCao.xlsx"
    export_submissions_to_excel(_template(tmp_path), _submissions(), str(output))
    book = openpyxl.load_workbook(output)
    try:
        assert book.sheetnames == ["Hồ sơ - Văn bản"]
        sheet = book["Hồ sơ - Văn bản"]
        assert sheet.max_row == 2 + 4 and sheet["A3"].value == "Bìa chép ở văn bản"
    finally:
        book.close()


def test_project_export_worker_builds_dossier_layout(db, w, tmp_path, monkeypatch):
    project = w["project"]
    project.template_config_json_snapshot = json.dumps({"cover_cols": [1]})
    project.form_schema_json_snapshot = json.dumps([{"category": "x", "fields": [
        {"name": "col_0", "label": "Tiêu đề hồ sơ"}]}])
    db.commit()
    for name in ("a", "bia", "c"):
        _submit(db, w, name, total=1, errors=0)
    monkeypatch.setattr(export_job_service, "EXPORT_SCRATCH_DIR", tmp_path)
    monkeypatch.setattr(export_job_service, "EXPORT_LOCK_PATH", tmp_path / "export_all.lock")
    job_id = "e" * 32
    export_job_service.write_export_job(job_id, {"job_id": job_id, "state": "queued", "extension": ".xlsx",
                                                 "filename": "t.xlsx"})
    monkeypatch.setattr(export_worker, "SessionLocal", sessionmaker(bind=db.get_bind()))
    monkeypatch.setattr(export_worker, "resolve_project_template_path", lambda _project: tmp_path / "t.xlsx")
    monkeypatch.setattr(export_worker, "daily_timesheet_rows", lambda _db, _submissions: [])
    captured = {}

    def fake_export(_template_path, exported, output_path, **kwargs):
        captured["layout"] = kwargs.get("dossier_layout")
        open(output_path, "wb").close()

    monkeypatch.setattr(export_worker, "export_submissions_to_excel", fake_export)
    args = SimpleNamespace(job_id=job_id, extension=".xlsx", project_id=project.id, template_id=project.template_id,
                           include_pending_review=False, folder_path=None, start_date=None, end_date=None)
    assert export_worker.run_export_job(args) == 0
    layout = captured["layout"]
    assert layout.cover_columns == [0]
    assert [(folder, filename) for _s, folder, filename in layout.document_rows] == [
        ("2020/003/0007", "a.pdf"), ("2020/003/0008", "c.pdf")]
    assert [(row["folder"], row["documents"]) for row in layout.dossier_rows] == [
        ("2020/003/0007", 1), ("2020/003/0008", 1)]
