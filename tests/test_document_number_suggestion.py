"""SN1: "Số của văn bản" đề xuất = số của file văn bản gần nhất phía trước cùng bộ + 1. SN2: gợi ý Ngày ký, Người ký."""
import json

import pytest
from fastapi import HTTPException

from server.models import (
    AssignedDocument,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectReportUnit,
    Submission,
    Template,
    User,
)
from server.routers import submissions
from server.services.document_number_service import next_number, suggest_document_number

SCHEMA = [{"category": "Văn bản", "fields": [
    {"col_index": 0, "label": "Tiêu đề hồ sơ", "name": "col_0"},
    {"col_index": 5, "label": "Số của văn bản", "name": "col_5"},
    {"col_index": 7, "label": "Ngày ký (Ngày, tháng, năm văn bản)", "name": "col_7"},
    {"col_index": 10, "label": "Người ký", "name": "col_10"},
]}]


@pytest.fixture()
def world(db, tmp_path, monkeypatch):
    monkeypatch.setattr(submissions, "PDF_STORAGE_PATH", str(tmp_path))
    admin = User(username="admin", password="x", role="admin")
    other = User(username="nv9", password="x", role="user")
    template = Template(name="T", filename="t.xlsx")
    db.add_all([admin, other, template])
    db.flush()
    project = Project(
        name="BoYTe", root_folder_name="BoYTe", template_id=template.id, template_name_snapshot="T",
        template_filename_snapshot="t.xlsx", form_schema_json_snapshot=json.dumps(SCHEMA, ensure_ascii=False),
        case_level=2, report_mode="pdf", created_by_user_id=admin.id, status="new",
    )
    db.add(project)
    db.flush()
    case_row = ProjectCase(project_id=project.id, case_key="2005/001", display_name="001")
    db.add(case_row)
    db.flush()
    report = ProjectReportUnit(project_id=project.id, case_id=case_row.id, report_key="2005/001", display_name="001")
    db.add(report)
    db.flush()
    ids = {}

    def asset(path, *numbers, status="active"):
        document = AssignedDocument(original_filename=path, uuid_filename=f"u-{len(ids)}.pdf")
        db.add(document)
        db.flush()
        (tmp_path / document.uuid_filename).write_bytes(b"%PDF-1.4")
        for number in numbers:  # lần lưu sau có id lớn hơn
            db.add(Submission(template_id=template.id, assigned_document_id=document.id, status="completed",
                              data_json=json.dumps(number if isinstance(number, dict) else {"col_5": number},
                                                   ensure_ascii=False)))
            db.flush()
        db.add(ProjectDocumentAsset(
            project_id=project.id, case_id=case_row.id, report_unit_id=report.id, assigned_document_id=document.id,
            relative_path=path, normalized_relative_path=path.casefold(), original_filename=path.rsplit("/", 1)[-1],
            storage_filename=f"s-{len(ids)}", content_sha256="0" * 64, byte_size=1, status=status,
        ))
        ids[path] = document
        return document

    asset("2005/001/01/00_BIA.pdf", "999")  # đứng trước 0000001.pdf theo thứ tự tên
    asset("2005/001/01/0000001.pdf", "230", {"col_5": " 231 ", "col_7": "01/02/2005", "col_10": "Nguyễn Văn C"})
    asset("2005/001/01/0000002.pdf")
    asset("2005/001/01/0000003.pdf", {"col_5": "", "col_7": "", "col_10": "Lê Thị B"})
    asset("2005/001/01/0000010.pdf", {"col_5": "007", "col_10": "Trần Văn A"})
    asset("2005/001/01/0000004.pdf", {"col_5": "003", "col_7": "05/02/2005", "col_10": "Lê Thị B"})
    asset("2005/001/01/0000005.pdf", {"col_5": "41/BC", "col_10": "  Lê   Thị B "})
    asset("2005/001/01/0000006.pdf", "500", status="replaced")
    asset("2005/001/01/0000020.pdf")
    asset("2005/001/02/0000001.pdf", "800")
    asset("2005/001/02/0000002.pdf")
    db.commit()
    return {"db": db, "ids": ids, "admin": admin, "other": other}


def suggest(world, path):
    return suggest_document_number(world["db"], document_id=world["ids"][path].id)


def test_nearest_previous_file_plus_one(world):
    assert suggest(world, "2005/001/01/0000002.pdf") == {
        "field": "col_5", "value": "232", "from_file": "0000001.pdf",
        "choices": {"col_7": ["01/02/2005"], "col_10": ["Nguyễn Văn C"]},
    }, "lần lưu mới nhất của file ngay trước, bỏ khoảng trắng; file bìa không tính"
    assert suggest(world, "2005/001/01/0000003.pdf")["value"] == "232", "file trước chưa lưu số thì lùi tiếp"
    fifth = suggest(world, "2005/001/01/0000005.pdf")
    assert (fifth["value"], fifth["from_file"]) == ("004", "0000004.pdf"), "thứ tự tự nhiên (4 trước 10); giữ số 0 đầu"
    assert suggest(world, "2005/001/01/0000010.pdf")["value"] == "004", "số không phải chữ số (41/BC) thì bỏ qua"
    last = suggest(world, "2005/001/01/0000020.pdf")
    assert (last["value"], last["from_file"]) == ("008", "0000010.pdf"), \
        "nhảy số (003 -> 007) thì vẫn +1 từ file gần nhất; PDF đã thay không tính"


def test_signing_date_of_the_previous_file_and_two_latest_signers(world):
    """SN2: Ngày ký = ngày của file gần nhất phía trước có ngày; Người ký = 2 người khác nhau gần nhất."""
    tenth = suggest(world, "2005/001/01/0000010.pdf")
    assert tenth["choices"] == {"col_7": ["05/02/2005"], "col_10": ["Lê Thị B", "Nguyễn Văn C"]}, \
        "0000005 không có ngày thì lấy 0000004; người ký bỏ khoảng trắng thừa, ba file liền Lê Thị B chỉ tính một"
    assert suggest(world, "2005/001/01/0000020.pdf")["choices"]["col_10"] == ["Trần Văn A", "Lê Thị B"], \
        "chỉ 2 người gần nhất"
    assert suggest(world, "2005/001/01/0000001.pdf")["choices"] == {}, "file đầu tiên không có gợi ý"


def test_no_suggestion_for_the_first_file_or_without_a_number_column(world):
    assert suggest(world, "2005/001/01/0000001.pdf") == {"field": "col_5", "value": None, "from_file": None, "choices": {}}
    assert suggest(world, "2005/001/02/0000002.pdf")["value"] == "801", "chỉ trong cùng bộ hồ sơ"
    project = world["db"].query(Project).one()
    project.form_schema_json_snapshot = json.dumps([{"fields": [SCHEMA[0]["fields"][0]]}])
    world["db"].commit()
    assert suggest(world, "2005/001/01/0000002.pdf") == {"field": None, "value": None, "from_file": None, "choices": {}}


@pytest.mark.parametrize(("value", "expected"), [
    ("231", "232"), ("003", "004"), ("099", "100"), ("9", "10"), (" 12 ", "13"), ("", None), ("41/BC", None), ("1.2", None),
])
def test_next_number(value, expected):
    assert next_number(value) == expected


def test_endpoint_uses_pdf_access_rules(world):
    db = world["db"]
    admin = {"id": world["admin"].id, "username": "admin", "full_name": "A", "role": "admin", "session_id": "s"}
    uuid = world["ids"]["2005/001/01/0000002.pdf"].uuid_filename
    result = submissions.api_document_number_suggestion(uuid, current_user=admin, db=db)
    assert result["data"]["value"] == "232"
    outsider = {"id": world["other"].id, "username": "nv9", "full_name": "B", "role": "user", "session_id": "s"}
    with pytest.raises(HTTPException) as error:
        submissions.api_document_number_suggestion(uuid, current_user=outsider, db=db)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        submissions.api_document_number_suggestion("khong-co.pdf", current_user=admin, db=db)
    assert error.value.status_code == 404
