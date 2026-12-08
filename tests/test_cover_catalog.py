"""Tạo mục lục QC-16 từ dữ liệu bìa đã nhập (lát MB1)."""
import json
from datetime import date
from io import BytesIO

import openpyxl
import pytest
from fastapi import HTTPException

from server.models import (
    AssignedDocument,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectPolicy,
    ProjectReportUnit,
    Submission,
    Template,
    User,
)
from server.routers import arrangement
from server.services.arrangement_catalog_parser import parse_catalog_workbook
from server.services.cover_catalog_service import (
    NO_ENTRY,
    NO_MAINTENANCE_FIELD,
    build_cover_catalog,
    cover_catalog_workbook,
    maintenance_code,
)

ADMIN = {"id": 1, "username": "admin", "full_name": "Admin", "role": "admin", "session_id": "s"}
LABELS = ("Tiêu đề hồ sơ", "Thời gian bắt đầu", "Thời gian kết thúc", "Số tờ", "Trích yếu nội dung",
          "Thời hạn bảo quản")


def schema(labels=LABELS):
    return json.dumps([
        {"category": "Thông tin hồ sơ (Bìa)", "fields": [
            {"col_index": index, "label": label, "name": f"col_{index}"} for index, label in enumerate(labels)
        ]},
    ], ensure_ascii=False)


def cover(title, start, end, sheets, maintenance="Vĩnh viễn", text="văn bản"):
    return {"col_0": title, "col_1": start, "col_2": end, "col_3": sheets, "col_4": text, "col_5": maintenance}


@pytest.fixture()
def world(db):
    admin = User(username="admin", password="x", role="admin")
    template = Template(name="T", filename="t.xlsx")
    db.add_all([admin, template])
    db.flush()
    project = Project(
        name="Bộ Y tế", root_folder_name="BoYTe", template_id=template.id,
        template_name_snapshot="T", template_filename_snapshot="t.xlsx", case_level=2,
        report_mode="pdf", created_by_user_id=admin.id, status="new", form_schema_json_snapshot=schema(),
    )
    db.add(project)
    db.flush()
    boxes = {}
    for key in ("2005/001", "2005/002"):
        case_row = ProjectCase(project_id=project.id, case_key=key, display_name=key.rsplit("/", 1)[-1])
        db.add(case_row)
        db.flush()
        report = ProjectReportUnit(project_id=project.id, case_id=case_row.id, report_key=key, display_name=key)
        db.add(report)
        db.flush()
        boxes[key] = (case_row, report)
    db.add(ProjectPolicy(project_id=project.id, fonds_code="01", fonds_name="Bộ Y tế", catalog_number="1"))

    def asset(path, *entries, status="active"):
        case_row, report = boxes[path.rsplit("/", 2)[0]]
        document = AssignedDocument(original_filename=path, uuid_filename=f"u-{path}-{status}")
        db.add(document)
        db.flush()
        for data in entries:  # lần lưu sau có id lớn hơn
            db.add(Submission(template_id=template.id, assigned_document_id=document.id,
                              data_json=json.dumps(data, ensure_ascii=False), status="completed"))
            db.flush()
        db.add(ProjectDocumentAsset(
            project_id=project.id, case_id=case_row.id, report_unit_id=report.id,
            assigned_document_id=document.id, relative_path=path, normalized_relative_path=path.casefold(),
            original_filename=path.rsplit("/", 1)[-1], storage_filename=f"s-{path.replace('/', '-')}-{status}",
            content_sha256="0" * 64, byte_size=1, status=status,
        ))

    # Hồ sơ 01: bìa đã nhập (lần sau sửa số tờ); văn bản còn ô bìa cũ -> lấy theo bìa.
    asset("2005/001/01/BIA.pdf", cover("Tập lưu QĐ (01-110)", "04/01/2005", "19/01/2005", "29"),
          cover("Tập lưu QĐ (01-110)", "04/01/2005", "19/01/2005", "290"))
    asset("2005/001/01/0000001.pdf", cover("Tiêu đề cũ", "01/01/2005", "02/01/2005", "1"))
    # Hồ sơ 02: bìa chưa nhập -> lấy ô bìa ở file văn bản đã nhập đầu tiên.
    asset("2005/001/02/BIA.pdf")
    asset("2005/001/02/0000002.pdf", cover("Sai thứ tự", "01/01/2005", "01/01/2005", "9"))
    asset("2005/001/02/0000001.pdf", cover("Tập lưu QĐ (111-230)", "19/01/2005", "02/02/2005", "220", "50 năm"))
    # Hồ sơ 03: chưa ai nhập. PDF đã thay thế không tính.
    asset("2005/002/03/BIA.pdf")
    asset("2005/002/09/BIA.pdf", cover("Đã thay", "01/01/2005", "01/01/2005", "1"), status="replaced")
    db.commit()
    return project


def test_catalog_rows_come_from_cover_entries_and_project_settings(db, world):
    catalog = build_cover_catalog(db, project_id=world.id)
    rows = catalog["rows"]
    assert [(row["stt"], row["box_year"], row["box_number"], row["dossier"]) for row in rows] == [
        (1, "2005", "001", "01"), (2, "2005", "001", "02"), (3, "2005", "002", "03"),
    ], "Một dòng mỗi thư mục hồ sơ, theo năm/hộp/hồ sơ; PDF đã thay không tạo dòng."
    first, second, third = rows
    assert (first["title"], first["start_date"], first["end_date"], first["sheet_count"]) == (
        "Tập lưu QĐ (01-110)", "04/01/2005", "19/01/2005", "290",
    ), "Lấy lần nhập mới nhất của file bìa, không lấy file văn bản."
    assert first["maintenance_code"] == "01" and first["note"] == ""
    assert (first["fonds_code"], first["fonds_name"], first["catalog_number"]) == ("01", "Bộ Y tế", "1")
    assert (second["title"], second["sheet_count"], second["maintenance_code"]) == ("Tập lưu QĐ (111-230)", "220", "02"), \
        "Bìa chưa nhập: lấy file văn bản đầu tiên (theo tên) đã nhập; 50 năm -> 02."
    assert third["title"] == "" and third["maintenance_code"] == "" and third["note"] == NO_ENTRY


def test_workbook_reads_back_as_a_valid_catalog_except_missing_cells(db, world):
    content = cover_catalog_workbook(build_cover_catalog(db, project_id=world.id))
    parsed = parse_catalog_workbook(content, today=date(2026, 12, 8))
    assert parsed.file_errors == []
    assert {(row.box_year, row.box_number, row.dossier_number) for row in parsed.rows} == {(2005, 1, 1), (2005, 1, 2)}
    assert {error["row"] for error in parsed.errors} == {4}, "Chỉ hồ sơ chưa nhập bìa còn lỗi thiếu ô."
    sheet = openpyxl.load_workbook(BytesIO(content))["Muc_luc"]
    assert sheet["I4"].fill.fgColor.rgb.endswith("FFF2CC"), "Ô bắt buộc còn trống tô vàng."
    assert sheet["I2"].fill.fill_type is None
    assert sheet["G2"].value == "01" and sheet["F2"].value == "001", "Giữ số 0 đầu (ô chữ)."


def test_without_a_maintenance_field_the_column_stays_empty_with_a_note(db, world):
    world.form_schema_json_snapshot = schema(LABELS[:5])
    db.commit()
    first = build_cover_catalog(db, project_id=world.id)["rows"][0]
    assert first["maintenance_code"] == "" and first["note"] == NO_MAINTENANCE_FIELD
    assert first["title"] == "Tập lưu QĐ (01-110)"


def test_empty_project_settings_leave_fonds_columns_empty(db, world):
    policy = db.get(ProjectPolicy, world.id)
    policy.fonds_code = policy.fonds_name = policy.catalog_number = None
    db.commit()
    first = build_cover_catalog(db, project_id=world.id)["rows"][0]
    assert (first["fonds_code"], first["fonds_name"], first["catalog_number"]) == ("", "", "")


@pytest.mark.parametrize(("raw", "code"), [
    ("Vĩnh viễn", "01"), ("VĨNH VIỄN", "01"), ("vinh vien", "01"), ("01", "01"), ("VV", "01"),
    ("50 năm", "02"), ("70 Năm", "02"), ("Lâu dài", "02"), ("Có thời hạn", "02"), ("02", "02"),
    ("", ""), ("  ", ""), ("không rõ", None),
])
def test_maintenance_text_maps_to_qc13_codes(raw, code):
    assert maintenance_code(raw) == code


def test_unreadable_values_are_reported_in_the_note(db, world):
    # Sửa lần nhập bìa mới nhất của hồ sơ 01.
    latest = db.query(Submission).filter(Submission.data_json.contains("290")).one()
    latest.data_json = json.dumps(cover("T", "04/01/2005", "19/01/2005", "khoảng 290", "tạm"), ensure_ascii=False)
    db.commit()
    first = build_cover_catalog(db, project_id=world.id)["rows"][0]
    assert first["sheet_count"] == "" and first["maintenance_code"] == ""
    assert first["note"] == "Không hiểu Thời hạn bảo quản trên bìa: tạm; Số tờ không phải số: khoảng 290"


def test_endpoint_downloads_xlsx_and_rejects_unknown_project(db, world):
    response = arrangement.api_cover_catalog(world.id, current_user=ADMIN, db=db)
    assert response.media_type.endswith("spreadsheetml.sheet")
    assert 'filename="Muc_luc_tu_bia_Bo_Y_te.xlsx"' in response.headers["content-disposition"]
    assert openpyxl.load_workbook(BytesIO(response.body))["Muc_luc"].max_row == 4
    with pytest.raises(HTTPException) as error:
        arrangement.api_cover_catalog(9999, current_user=ADMIN, db=db)
    assert error.value.status_code == 404


def test_boxes_without_a_year_folder_use_the_project_year(db, world):
    """SN8: hộp không có thư mục Năm thì cột Năm của mục lục lấy Năm của hồ sơ trong Cài đặt dự án."""
    for case_row in db.query(ProjectCase).filter_by(project_id=world.id).all():
        case_row.case_key = case_row.case_key.rsplit("/", 1)[-1]
    db.commit()
    assert {row["box_year"] for row in build_cover_catalog(db, project_id=world.id)["rows"]} == {""}
    db.query(ProjectPolicy).filter_by(project_id=world.id).one().default_year = 2005
    db.commit()
    rows = build_cover_catalog(db, project_id=world.id)["rows"]
    assert [(row["box_year"], row["box_number"], row["dossier"]) for row in rows] == [
        ("2005", "001", "01"), ("2005", "001", "02"), ("2005", "002", "03"),
    ]
