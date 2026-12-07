"""FR-ARR-01: arrangement catalogue import (QC-16, QC-05, QC-07, QC-13)."""

import io
import uuid
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from openpyxl import Workbook

from server.models import (
    ArrangementDossier,
    CaseStageState,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectMember,
    ProjectReportUnit,
    Template,
    User,
)
from server.routers import arrangement as arrangement_router
from server.services import arrangement_catalog_parser as parser
from server.services import arrangement_catalog_service as catalog
from server.services.project_manifest_service import derive_project_group_keys

TODAY = date(2026, 10, 4)
HEADER = [
    "STT", "Mã phông (*)", "Tên phông (*)", "Mục lục số (*)", "Năm (*)", "Hộp số (*)", "Hồ sơ số",
    "Ký hiệu hồ sơ", "Tiêu đề hồ sơ (*)", "Thời gian bắt đầu (*)", "Thời gian kết thúc (*)",
    "Thời hạn bảo quản (*)", "Số tờ (*)", "Giai đoạn/Nhiệm kỳ", "Giấy xấu", "Ghi chú",
]
KEYS = [
    "stt", "fonds_code", "fonds_name", "catalog_number", "year", "box", "dossier", "notation", "title",
    "start", "end", "thbq", "sheets", "term", "bad", "note",
]


def dossier(box, number, **overrides):
    row = {
        "fonds_code": "01", "fonds_name": "Phông mẫu", "catalog_number": "1", "year": 2020,
        "box": box, "dossier": number, "title": f"Hồ sơ {number} (dữ liệu giả)",
        "start": "05/01/2020", "end": "28/12/2020", "thbq": "01", "sheets": 10,
    }
    row.update(overrides)
    return row


def workbook_bytes(rows, *, header=HEADER, sheet="Muc_luc", blank_rows=()):
    book = Workbook()
    ws = book.active
    ws.title = sheet
    ws.append(header)
    for index, row in enumerate(rows):
        if index in blank_rows:
            ws.append([])
        ws.append([row.get(key) for key in KEYS])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def parse(rows, **kwargs):
    return parser.parse_catalog_workbook(workbook_bytes(rows, **kwargs), today=TODAY)


@pytest.fixture()
def world(db):
    admin = User(username="pm", password="x", role="admin")
    staff = User(username="nv1", password="x", role="user")
    template = Template(name="t", filename="t.xlsx", is_active=True)
    db.add_all([admin, staff, template])
    db.flush()
    project = Project(
        name="Bộ Y tế", root_folder_name="phong01", template_id=template.id,
        template_name_snapshot="t", template_filename_snapshot="t.xlsx",
        case_level=2, report_mode="pdf", created_by_user_id=admin.id,  # <Năm>/<Hộp>/<Hồ sơ>
    )
    db.add(project)
    db.commit()
    return SimpleNamespace(db=db, admin=admin, staff=staff, project=project)


def preview(world, rows):
    return catalog.preview_catalog(
        world.db, project_id=world.project.id, file_name="muc_luc.xlsx",
        content=workbook_bytes(rows), today=TODAY,
    )


def apply(world, rows, token=None):
    content = workbook_bytes(rows)
    if token is None:
        token = catalog.preview_catalog(
            world.db, project_id=world.project.id, file_name="muc_luc.xlsx",
            content=content, today=TODAY,
        )["plan_token"]
    return catalog.import_catalog(
        world.db, project_id=world.project.id, file_name="muc_luc.xlsx", content=content,
        plan_token=token, actor_user_id=world.admin.id, today=TODAY,
    )


def add_pdf(world, relative_path):
    project = world.project
    grouping = derive_project_group_keys(
        relative_path, case_level=project.case_level,
        report_mode=project.report_mode, report_level=project.report_level,
    )
    case_row = world.db.query(ProjectCase).filter_by(
        project_id=project.id, case_key=grouping["case_key"]
    ).first()
    if case_row is None:
        case_row = ProjectCase(
            project_id=project.id, case_key=grouping["case_key"], display_name=grouping["case_name"],
        )
        world.db.add(case_row)
        world.db.flush()
    report = ProjectReportUnit(
        project_id=project.id, case_id=case_row.id,
        report_key=grouping["report_key"], display_name=grouping["report_name"],
    )
    world.db.add(report)
    world.db.flush()
    world.db.add(ProjectDocumentAsset(
        project_id=project.id, case_id=case_row.id, report_unit_id=report.id,
        relative_path=relative_path, normalized_relative_path=relative_path.casefold(),
        original_filename=relative_path.rsplit("/", 1)[-1],
        storage_filename=f"{uuid.uuid4().hex}.pdf", content_sha256="0" * 64, byte_size=1,
        status="active",
    ))
    world.db.commit()
    return case_row


def add_box(world, case_key):
    """Thư mục hộp đã tải lên nhưng không còn PDF nào (PDF đã xóa)."""
    case_row = ProjectCase(project_id=world.project.id, case_key=case_key, display_name=case_key)
    world.db.add(case_row)
    world.db.commit()
    return case_row


# --- parsing ----------------------------------------------------------------


def test_rows_are_read_by_header_text_in_any_order():
    reordered = list(reversed(HEADER))
    book = Workbook()
    ws = book.active
    ws.title = "muc_luc"
    ws.append([text.lower() for text in reordered])
    values = dossier(
        "0020", "12B", start=datetime(2019, 6, 15), end="5/1/2020", thbq=1,
        sheets=120.0, bad="X", notation="HC", year=2019.0,
    )
    ws.append([values.get(key) for key in reversed(KEYS)])
    buffer = io.BytesIO()
    book.save(buffer)

    parsed = parser.parse_catalog_workbook(buffer.getvalue(), today=TODAY)

    assert parsed.errors == [] and parsed.file_errors == []
    row = parsed.rows[0]
    assert (row.row, row.box_year, row.box_number, row.dossier_number, row.dossier_suffix) == (2, 2019, 20, 12, "b")
    assert row.key == (2019, 20, 12, "b")
    assert row.values["start_date"] == "15/06/2019"
    assert row.values["end_date"] == "05/01/2020"
    assert row.values["start_year"] == 2019
    assert row.values["maintenance_code"] == "01"
    assert row.values["sheet_count"] == 120
    assert row.values["bad_paper"] is True
    assert row.values["file_notation"] == "HC"


def test_partial_dates_follow_qc05():
    parsed = parse([
        dossier(1, 1, start="00/03/2020", end="00/00/2020"),
        dossier(1, 2, start="15/05/2020", end="00/00/2020"),  # end = some day in 2020
        dossier(1, 3, start="00/00/2021", end="31/12/2020"),
    ])
    assert [row.values["start_date"] for row in parsed.rows] == ["00/03/2020", "15/05/2020"]
    assert parsed.errors == [{
        "row": 4, "column": "Thời gian bắt đầu", "message": "Thời gian bắt đầu sau thời gian kết thúc.",
    }]


@pytest.mark.parametrize(
    ("overrides", "column", "message"),
    [
        ({"start": "31/02/2020"}, "Thời gian bắt đầu", "không tồn tại"),
        ({"start": "05/00/2020"}, "Thời gian bắt đầu", "00/00/yyyy"),
        ({"end": "01/13/2020"}, "Thời gian kết thúc", "Tháng"),
        ({"start": "01/01/1900"}, "Thời gian bắt đầu", "từ 1945"),
        ({"end": "01/01/2030"}, "Thời gian kết thúc", "đến 2026"),
        ({"start": 43831}, "Thời gian bắt đầu", "dd/mm/yyyy"),
        ({"start": "2020-01-05"}, "Thời gian bắt đầu", "dd/mm/yyyy"),
        ({"dossier": "12ab"}, "Hồ sơ số", "1 chữ cái"),
        ({"dossier": "a12"}, "Hồ sơ số", "1 chữ cái"),
        ({"dossier": "0"}, "Hồ sơ số", "1 chữ cái"),
        ({"box": "20a"}, "Hộp số", "số nguyên dương"),
        ({"year": None}, "Năm", "bắt buộc"),
        ({"year": "97"}, "Năm", "4 chữ số"),
        ({"year": 1900}, "Năm", "từ 1945"),
        ({"year": 2030}, "Năm", "đến 2026"),
        ({"thbq": "03"}, "Thời hạn bảo quản", "QC-13"),
        ({"sheets": 0}, "Số tờ", "số nguyên dương"),
        ({"bad": "có"}, "Giấy xấu", "chỉ ghi x"),
        ({"title": "  "}, "Tiêu đề hồ sơ", "bắt buộc"),
        ({"notation": "H.C"}, "Ký hiệu hồ sơ", "không dấu"),
    ],
)
def test_each_error_names_the_excel_row_and_column(overrides, column, message):
    overrides = dict(overrides)
    box = overrides.pop("box", 1)
    parsed = parse([dossier(1, 1), dossier(box, 2, **overrides)])
    assert len(parsed.rows) == 1
    assert len(parsed.errors) == 1
    error = parsed.errors[0]
    assert (error["row"], error["column"]) == (3, column)
    assert message in error["message"]


def test_duplicates_ignore_suffix_case_and_leading_zeros():
    parsed = parse([dossier(20, "12a"), dossier("0020", "012A")])
    assert parsed.errors[0]["row"] == 3
    assert "Trùng Năm 2020 + Hộp số 20 + Hồ sơ số 12a với dòng 2" in parsed.errors[0]["message"]


def test_the_same_box_and_dossier_in_another_year_is_not_a_duplicate():
    parsed = parse([dossier(1, 1, year=1997), dossier(1, 1, year=1998)])
    assert parsed.errors == []
    assert [row.key for row in parsed.rows] == [(1997, 1, 1, ""), (1998, 1, 1, "")]
    assert parsed.boxes == {(1997, 1), (1998, 1)}


def test_dossier_numbers_run_on_through_the_year_across_boxes():
    # Người dùng chốt 05/12/2026: số hồ sơ đánh liên tục trong năm; mã hồ sơ QC-03 không có số hộp.
    parsed = parse([dossier(1, 1), dossier(1, 2), dossier(2, 2), dossier(2, "012A"), dossier(3, "12a")])
    assert [(error["row"], error["column"]) for error in parsed.errors] == [(4, "Hồ sơ số"), (6, "Hồ sơ số")]
    assert parsed.errors[0]["message"] == (
        "Hồ sơ số 2 năm 2020 đã có ở dòng 3 (Hộp số 1). "
        "Số hồ sơ đánh liên tục trong năm, không đánh lại từ 1 ở mỗi hộp."
    )
    assert "Hồ sơ số 12a năm 2020 đã có ở dòng 5 (Hộp số 2)" in parsed.errors[1]["message"]
    assert [row.key for row in parsed.rows] == [(2020, 1, 1, ""), (2020, 1, 2, ""), (2020, 2, 12, "a")]


def test_the_same_dossier_number_is_free_in_another_year_or_with_another_suffix():
    parsed = parse([dossier(1, 1, year=1997), dossier(2, 1, year=1998), dossier(3, 12), dossier(4, "12b")])
    assert parsed.errors == []
    assert len(parsed.rows) == 4


def test_blank_rows_are_skipped_but_row_numbers_stay_true():
    parsed = parse([dossier(1, 1), dossier(1, 2, sheets=0)], blank_rows=(1,))
    assert parsed.data_rows == 2
    assert parsed.errors[0]["row"] == 4


def test_file_level_problems(monkeypatch):
    assert "Thiếu cột bắt buộc: Số tờ" in parse([dossier(1, 1)], header=HEADER[:12]).file_errors[0]
    no_year = [label for label in HEADER if label != "Năm (*)"]
    assert "Thiếu cột bắt buộc: Năm." in parse([dossier(1, 1)], header=no_year).file_errors[0]
    assert "Muc_luc" in parse([dossier(1, 1)], sheet="Sheet1").file_errors[0]
    assert ".xlsx" in parser.parse_catalog_workbook(b"STT;Hop", today=TODAY).file_errors[0]
    assert "chưa có hồ sơ" in parse([]).file_errors[0]
    monkeypatch.setattr(parser, "MAX_CATALOG_ROWS", 2)
    too_many = parse([dossier(1, 1), dossier(1, 2), dossier(1, 3)])
    assert "hơn 2 hồ sơ" in too_many.file_errors[0] and too_many.rows == []


def test_upload_size_and_type_are_checked_before_parsing(monkeypatch):
    def upload(name, size):
        return SimpleNamespace(filename=name, file=io.BytesIO(b"PK" + b"0" * size))

    with pytest.raises(HTTPException) as wrong_type:
        arrangement_router._read_catalog_file(upload("muc_luc.xls", 10))
    assert wrong_type.value.status_code == 400
    monkeypatch.setattr(arrangement_router, "MAX_CATALOG_BYTES", 100)
    with pytest.raises(HTTPException) as too_big:
        arrangement_router._read_catalog_file(upload("muc_luc.xlsx", 200))
    assert too_big.value.status_code == 413


# --- preview and import -------------------------------------------------------


def test_old_scan_stage_state_without_pdf_does_not_keep_rows(world):
    """Lát T5: bước Scan đã bỏ; hộp chỉ "đã bắt đầu" khi có PDF, trạng thái Scan cũ không tính."""
    box2 = add_box(world, "2020/0002")
    apply(world, [dossier(2, 4), dossier(2, 5)])
    world.db.add(CaseStageState(
        project_id=world.project.id, case_id=box2.id, stage_key="scan", status="in_progress",
    ))
    world.db.commit()

    result = preview(world, [dossier(2, 5)])
    assert (result["summary"]["removed"], result["summary"]["kept"]) == (1, 0)
    apply(world, [dossier(2, 5)])
    assert {d.dossier_number for d in world.db.query(ArrangementDossier)} == {5}


def test_import_needs_the_pdf_folder_of_every_box_first(world):
    """Lát X1: bỏ hộp "Chờ PDF"; mục lục chỉ nhận hộp đã có thư mục PDF trong dự án."""
    rows = [dossier(1, 1), dossier(1, 2, bad="x"), dossier(2, 3)]
    box1 = add_pdf(world, "2020/0001/0001/1.pdf")
    result = preview(world, rows)
    assert result["can_import"] is False and result["summary"] is None
    assert result["errors"] == [{
        "row": 4, "column": "Hộp số",
        "message": ("Hộp số 2 năm 2020 chưa có PDF trong dự án. Tải PDF của hộp này "
                    "(<Năm>\\<Hộp>\\<Hồ sơ>\\*.pdf) trước rồi nhập lại mục lục."),
    }]
    with pytest.raises(HTTPException) as blocked:
        apply(world, rows, token="anything")
    assert blocked.value.status_code == 400
    assert world.db.query(ProjectCase).count() == 1, "mục lục không tạo hộp"
    assert world.db.query(ArrangementDossier).count() == 0

    box2 = add_pdf(world, "2020/0002/0003/1.pdf")
    result = preview(world, rows)
    assert result["can_import"] is True
    assert result["summary"] == {"added": 3, "updated": 0, "unchanged": 0, "removed": 0, "kept": 0}
    assert world.db.query(ArrangementDossier).count() == 0, "preview writes nothing"

    apply(world, rows)

    assert world.db.query(ProjectCase).count() == 2
    stored = {(d.box_number, d.dossier_number): d.case_id for d in world.db.query(ArrangementDossier)}
    assert stored == {(1, 1): box1.id, (1, 2): box1.id, (2, 3): box2.id}
    assert {d.box_year for d in world.db.query(ArrangementDossier)} == {2020}
    data = catalog.get_catalog(world.db, project_id=world.project.id)
    assert [(b["box_year"], b["box_number"], b["dossier_count"], b["bad_paper_proposed"], b["folder"], b["has_pdf"])
            for b in data["boxes"]] == [(2020, 1, 2, True, "2020/0001", True), (2020, 2, 1, False, "2020/0002", True)]
    assert all("awaiting_pdf" not in box for box in data["boxes"])
    assert data["imports"][0]["imported_by"] == "pm"
    assert data["imports"][0]["added"] == 3


def test_any_error_blocks_the_whole_import(world):
    rows = [dossier(1, 1), dossier(1, 2, start="99/99/2020")]
    result = preview(world, rows)
    assert result["can_import"] is False and result["summary"] is None
    assert result["error_count"] == 1
    with pytest.raises(HTTPException) as blocked:
        apply(world, rows, token="anything")
    assert blocked.value.status_code == 400
    assert world.db.query(ArrangementDossier).count() == 0


def test_preview_counts_boxes_over_the_same_rows_as_dossiers(world):
    # "N hồ sơ trong M hộp": M đếm cả hộp chỉ có dòng lỗi, như N đếm mọi dòng dữ liệu.
    rows = [
        dossier(1, 1),
        dossier(2, 1, title=""),            # hộp 2 chỉ có dòng lỗi
        dossier(2, 2, start="31/02/2020"),
        dossier("abc", 1),                  # Hộp số sai: báo lỗi, không tính là hộp
    ]
    result = preview(world, rows)
    assert result["row_count"] == 4
    assert result["box_count"] == 2
    assert result["error_count"] == 3
    assert result["can_import"] is False

    ok = preview(world, [dossier(1, 1), dossier(1, 2), dossier(3, 1)])
    assert (ok["row_count"], ok["box_count"]) == (3, 2)


def test_confirm_needs_the_previewed_state(world):
    add_pdf(world, "2020/0001/0001/1.pdf")
    rows = [dossier(1, 1)]
    token = preview(world, rows)["plan_token"]
    apply(world, [dossier(1, 1), dossier(1, 2)])  # someone imports meanwhile
    with pytest.raises(HTTPException) as stale:
        apply(world, rows, token=token)
    assert stale.value.status_code == 409


def test_reimport_updates_deletes_rows_of_boxes_without_pdf_and_keeps_boxes_with_pdf(world):
    add_box(world, "2020/0001")  # hộp 1, 9: thư mục đã tải, PDF đã xóa hết
    add_box(world, "2020/0009")
    add_pdf(world, "2020/0002/0004/1.pdf")  # hộp 2 đang có PDF
    apply(world, [dossier(1, 1), dossier(1, 2), dossier(1, 3), dossier(2, 4), dossier(9, 90)])

    new_file = [dossier(1, 1, title="Tiêu đề đã sửa"), dossier(1, 2), dossier(2, 5)]
    result = preview(world, new_file)
    assert result["summary"] == {"added": 1, "updated": 1, "unchanged": 1, "removed": 1, "kept": 1}
    assert result["removed"] == [{"year": 2020, "box": 1, "dossier": "3", "title": "Hồ sơ 3 (dữ liệu giả)"}]
    assert result["kept"][0]["dossier"] == "4"

    apply(world, new_file)

    keys = {(d.box_number, d.dossier_number) for d in world.db.query(ArrangementDossier)}
    assert keys == {(1, 1), (1, 2), (2, 4), (2, 5), (9, 90)}, "box 9 is not in the file: untouched"
    kept = world.db.query(ArrangementDossier).filter_by(box_number=2, dossier_number=4).one()
    assert kept.missing_from_import_id is not None
    box = {b["box_number"]: b for b in catalog.get_catalog(world.db, project_id=world.project.id)["boxes"]}
    assert box[2]["missing_count"] == 1 and box[2]["has_pdf"] is True
    assert box[1]["has_pdf"] is False and box[1]["folder"] == "2020/0001"

    # Listing the row again clears the warning.
    apply(world, [dossier(2, 4), dossier(2, 5)])
    world.db.refresh(kept)
    assert kept.missing_from_import_id is None


def test_dossiers_sort_by_number_then_suffix(world):
    add_pdf(world, "2020/0001/0012/1.pdf")
    apply(world, [dossier(1, 13), dossier(1, "12a"), dossier(1, 12)])
    listing = catalog.get_box_dossiers(world.db, project_id=world.project.id, box_year=2020, box_number=1)
    assert [item["dossier"] for item in listing] == ["12", "12a", "13"]


# --- folder levels: box = project case, dossier = the folder below -------------


def test_existing_box_folder_is_reused_by_year_and_number(world):
    case_row = add_pdf(world, "2020/0020/0001/BIA.pdf")
    apply(world, [dossier(20, 1)])
    stored = world.db.query(ArrangementDossier).one()
    assert stored.case_id == case_row.id
    assert world.db.query(ProjectCase).count() == 1


def test_import_refuses_a_project_whose_case_level_is_the_dossier(world):
    add_pdf(world, "2020/0020/BIA.pdf")  # PDFs right inside the case folder
    result = preview(world, [dossier(20, 1)])
    assert result["can_import"] is False
    assert "HỒ SƠ chứ không phải HỘP" in result["file_errors"][0]


@pytest.mark.parametrize(
    ("paths", "message"),
    [
        (["2020/0020/BIA.pdf"], "HỒ SƠ chứ không phải HỘP"),
        (["2020/01/0020/0001/BIA.pdf"], "PHÔNG"),
        (["2020/hop20/0001/BIA.pdf"], "Hộp số"),
        (["nam2020/0020/0001/BIA.pdf"], "Năm 4 chữ số"),
        (["2020/0020/0001/BIA.pdf", "2020/20/0002/BIA.pdf"], "Hộp 20 năm 2020 xuất hiện ở nhiều thư mục"),
    ],
)
def test_upload_with_the_wrong_folder_level_is_refused(world, paths, message):
    add_pdf(world, "2020/0020/0001/BIA.pdf")
    apply(world, [dossier(20, 1)])
    with pytest.raises(HTTPException) as refused:
        catalog.require_catalog_upload_structure(world.db, world.project, paths)
    assert refused.value.status_code == 409
    assert message in refused.value.detail


def test_projects_without_a_catalogue_upload_as_before(world):
    catalog.require_catalog_upload_structure(world.db, world.project, ["anything/BIA.pdf"])


def test_a_catalogue_box_without_pdf_cannot_be_handed_out_by_hand(world):
    world.db.add(ProjectMember(
        project_id=world.project.id, user_id=world.staff.id, member_role="input", is_active=True,
    ))
    world.db.commit()
    box = add_box(world, "2020/0001")
    apply(world, [dossier(1, 1)])
    from server.services.dossier_assignment_service import assign_dossier
    # XH3: giao theo bộ hồ sơ; bộ chỉ có khi đã có PDF.
    with pytest.raises(HTTPException) as refused:
        assign_dossier(world.db, project_id=world.project.id, case_id=box.id, folder_key=f"{box.case_key}/0001",
                       role="input", user_id=world.staff.id, actor_user_id=world.admin.id)
    assert (refused.value.status_code, refused.value.detail) == (
        404, "Không tìm thấy bộ hồ sơ (hoặc bộ chưa có PDF)",
    )


# --- boxes restart from 001 every year: a box is (năm, hộp) ---------------------


def test_boxes_restart_every_year(world):
    add_pdf(world, "1997/001/0001/BIA.pdf")
    box1998 = add_pdf(world, "1998/001/0001/BIA.pdf")
    apply(world, [dossier(1, 1, year=1997, title="HS 1997"), dossier(1, 1, year=1998, title="HS 1998")])
    keys = sorted(case.case_key for case in world.db.query(ProjectCase))
    assert keys == ["1997/001", "1998/001"]

    # The 1998 row goes to the 1998 folder, never the 1997 one.
    stored = world.db.query(ArrangementDossier).filter_by(case_id=box1998.id).one()
    assert (stored.box_year, stored.title) == (1998, "HS 1998")

    def titles(year):
        return [item["title"] for item in catalog.get_box_dossiers(
            world.db, project_id=world.project.id, box_year=year, box_number=1)]

    assert titles(1997) == ["HS 1997"] and titles(1998) == ["HS 1998"]
    years = [(b["box_year"], b["folder"])
             for b in catalog.get_catalog(world.db, project_id=world.project.id)["boxes"]]
    assert years == [(1997, "1997/001"), (1998, "1998/001")]


def test_a_file_listing_one_year_leaves_the_other_years_alone(world):
    add_box(world, "1997/0001")
    add_box(world, "1998/0001")
    apply(world, [dossier(1, 1, year=1997), dossier(1, 2, year=1997), dossier(1, 1, year=1998)])
    result = preview(world, [dossier(1, 1, year=1997)])
    assert result["summary"]["removed"] == 1
    assert result["removed"] == [{"year": 1997, "box": 1, "dossier": "2", "title": "Hồ sơ 2 (dữ liệu giả)"}]
    apply(world, [dossier(1, 1, year=1997)])
    keys = {(d.box_year, d.dossier_number) for d in world.db.query(ArrangementDossier)}
    assert keys == {(1997, 1), (1998, 1)}


def test_the_catalogue_needs_a_year_folder_above_the_box(world):
    world.project.case_level = 1
    world.db.commit()
    result = preview(world, [dossier(1, 1)])
    assert result["can_import"] is False
    assert "thư mục Năm ngay trên thư mục Hộp" in result["file_errors"][0]
    with pytest.raises(HTTPException) as refused:
        apply(world, [dossier(1, 1)], token="x")
    assert refused.value.status_code == 400
    assert world.db.query(ArrangementDossier).count() == 0

    # A project that already has a catalogue refuses uploads without the year level.
    _legacy_rows(world, "0004", 4, 1)
    with pytest.raises(HTTPException) as upload:
        catalog.require_catalog_upload_structure(world.db, world.project, ["0004/0001/BIA.pdf"])
    assert upload.value.status_code == 409
    assert "cấp hộp của dự án phải từ 2" in upload.value.detail


def _legacy_rows(world, case_key, number, *dossier_numbers):
    """Rows imported before the Năm column (no year), in a box folder without PDF."""
    case_row = add_box(world, case_key)
    for dossier_number in dossier_numbers:
        world.db.add(ArrangementDossier(
            project_id=world.project.id, case_id=case_row.id, box_year=None, box_number=number,
            dossier_number=dossier_number, dossier_suffix="", fonds_code="01", fonds_name="Phông mẫu",
            catalog_number="1", title=f"Hồ sơ {dossier_number} (dữ liệu giả)", start_date="05/01/2020",
            end_date="28/12/2020", start_year=2020, maintenance_code="01", sheet_count=10,
            bad_paper=False, source_row=2,
        ))
    world.db.commit()
    return case_row


def test_a_new_file_gives_the_year_to_rows_imported_before_the_year_column(world):
    legacy = _legacy_rows(world, "2019/0005", 5, 1, 2)
    data = catalog.get_catalog(world.db, project_id=world.project.id)
    assert [(b["box_year"], b["box_number"]) for b in data["boxes"]] == [(None, 5)]
    assert [item["dossier"] for item in catalog.get_box_dossiers(
        world.db, project_id=world.project.id, box_year=None, box_number=5)] == ["1", "2"]

    rows = [dossier(5, 1, year=2019), dossier(5, 3, year=2019)]
    result = preview(world, rows)
    assert result["summary"] == {"added": 1, "updated": 1, "unchanged": 0, "removed": 1, "kept": 0}
    apply(world, rows)

    world.db.refresh(legacy)
    assert legacy.case_key == "2019/0005"
    assert world.db.query(ProjectCase).count() == 1, "no second box"
    stored = {(d.box_year, d.dossier_number, d.case_id) for d in world.db.query(ArrangementDossier)}
    assert stored == {(2019, 1, legacy.id), (2019, 3, legacy.id)}


def test_box_name_shows_the_year_only_when_the_folder_above_is_a_year():
    def name(path, level):
        return derive_project_group_keys(path, case_level=level, report_mode="pdf", report_level=None)["case_name"]

    assert name("1997/001/0001/a.pdf", 2) == "1997 / Hộp 1"
    assert name("1997/a12/0001/a.pdf", 2) == "1997 / Hộp a12"
    assert name("phong01/0020/0001/a.pdf", 2) == "0020"
    assert name("0020/0001/a.pdf", 1) == "0020"


# --- số hồ sơ liên tục trong năm: so với hồ sơ đã nhập ở các hộp khác ----------


def test_a_later_file_cannot_reuse_a_dossier_number_of_another_box_in_the_same_year(world):
    for key in ("2020/0001", "2020/0002", "2021/0002"):
        add_box(world, key)
    apply(world, [dossier(1, 1), dossier(1, 2)])
    rows = [dossier(2, 3), dossier(2, 2)]
    result = preview(world, rows)
    assert result["can_import"] is False and result["summary"] is None
    assert result["error_count"] == 1
    assert result["errors"] == [{
        "row": 3, "column": "Hồ sơ số",
        "message": ("Hồ sơ số 2 năm 2020 đã có ở Hộp số 1 (nhập lần trước). "
                    "Số hồ sơ đánh liên tục trong năm, không đánh lại từ 1 ở mỗi hộp."),
    }]
    with pytest.raises(HTTPException) as blocked:
        apply(world, rows, token="anything")
    assert blocked.value.status_code == 400
    assert {(d.box_number, d.dossier_number) for d in world.db.query(ArrangementDossier)} == {(1, 1), (1, 2)}

    # Năm khác, hoặc số chưa dùng trong năm: nhập được.
    apply(world, [dossier(2, 3), dossier(2, 2, year=2021)])
    keys = {(d.box_year, d.box_number, d.dossier_number) for d in world.db.query(ArrangementDossier)}
    assert keys == {(2020, 1, 1), (2020, 1, 2), (2020, 2, 3), (2021, 2, 2)}


def test_moving_a_dossier_to_another_box_in_the_same_file_is_allowed_until_the_box_has_pdfs(world):
    for key in ("2020/0001", "2020/0002", "2020/0003"):
        add_box(world, key)
    apply(world, [dossier(1, 1), dossier(1, 2)])
    # Hộp 1 chưa có PDF: hồ sơ 2 bỏ khỏi hộp 1 bị xóa, nên hộp 2 dùng lại số 2 được.
    moved = [dossier(1, 1), dossier(2, 2)]
    assert preview(world, moved)["can_import"] is True
    apply(world, moved)
    assert {(d.box_number, d.dossier_number) for d in world.db.query(ArrangementDossier)} == {(1, 1), (2, 2)}

    # Hộp 2 đã có PDF: hồ sơ 2 được giữ lại (gắn cờ), nên hộp 3 không dùng số 2 được.
    add_pdf(world, "2020/0002/0002/1.pdf")
    result = preview(world, [dossier(2, 4), dossier(3, 2)])
    assert result["can_import"] is False
    assert [error["row"] for error in result["errors"]] == [3], result["file_errors"]
    assert result["errors"][0]["message"].startswith("Hồ sơ số 2 năm 2020 đã có ở Hộp số 2 (nhập lần trước).")


def test_rows_imported_before_the_year_column_count_in_their_start_year(world):
    _legacy_rows(world, "2019/0005", 5, 7)  # chưa có năm hộp: mã hồ sơ dùng năm bắt đầu 2020
    add_box(world, "2020/0001")
    add_box(world, "2019/0001")
    result = preview(world, [dossier(1, 7)])
    assert result["can_import"] is False
    assert "Hồ sơ số 7 năm 2020 đã có ở Hộp số 5" in result["errors"][0]["message"]
    assert preview(world, [dossier(1, 7, year=2019)])["can_import"] is True
