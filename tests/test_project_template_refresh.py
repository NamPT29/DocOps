"""Dự án đang chạy nhận cột mới thêm ở cuối biểu mẫu (lát MB2)."""
import json
from datetime import datetime

import openpyxl
import pytest
from fastapi import HTTPException

from server.models import Project, Submission, Template, User
from server.routers import projects
from server.services.project_service import _build_template_snapshot
from server.services.project_template_refresh_service import appended_fields

ADMIN = {"id": 1, "username": "admin", "full_name": "Admin", "role": "admin", "session_id": "s"}
BASE = ["Tiêu đề hồ sơ", "Thời gian bắt đầu", "Thời gian kết thúc", "Số tờ", "Trích yếu nội dung"]


def write_template(path, labels):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Hồ sơ - Văn bản"
    sheet.append(["Thông tin hồ sơ (Bìa)"] + [None] * (len(labels) - 1))
    sheet.append(labels)
    workbook.save(path)


@pytest.fixture()
def world(db, tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPLATE_STORAGE_PATH", str(tmp_path))
    template_file = tmp_path / "mau.xlsx"
    write_template(template_file, BASE)
    admin = User(username="admin", password="x", role="admin")
    template = Template(name="mau.xlsx", filename="mau.xlsx", is_active=True,
                        config_json=json.dumps({"cover_cols": [1, 2, 3, 4]}))
    db.add_all([admin, template])
    db.flush()
    snapshot = _build_template_snapshot(db, template)
    project = Project(
        name="BoYTe", root_folder_name="BoYTe", template_id=template.id, template_name_snapshot="mau.xlsx",
        template_filename_snapshot=snapshot["filename"], template_config_json_snapshot=snapshot["config_json"],
        form_schema_json_snapshot=snapshot["schema_json"], case_level=2, report_mode="pdf",
        created_by_user_id=admin.id, status="new",
    )
    db.add(project)
    db.flush()
    db.add(Submission(template_id=template.id, data_json=json.dumps({"col_0": "Tập lưu"}), status="completed"))
    db.commit()
    return {"project": project, "template_file": template_file, "tmp": tmp_path,
            "old_snapshot": snapshot["absolute_path"]}


def labels(project):
    return [field["label"] for category in json.loads(project.form_schema_json_snapshot) for field in category["fields"]]


def refresh(db, project_id):
    return projects.api_refresh_project_template(project_id, current_user=ADMIN, db=db)["data"]


def snapshot_files(tmp):
    return sorted(path.name for path in (tmp / "project_snapshots").iterdir())


def test_a_column_added_at_the_end_reaches_the_running_project(db, world):
    project = world["project"]
    write_template(world["template_file"], [*BASE, "Thời hạn bảo quản"])
    result = refresh(db, project.id)
    assert result == {"project_id": project.id, "added_fields": ["Thời hạn bảo quản"]}
    db.refresh(project)
    assert labels(project) == [*BASE, "Thời hạn bảo quản"]
    new_snapshot = world["tmp"] / project.template_filename_snapshot
    assert new_snapshot.is_file(), "Dự án dùng bản lưu biểu mẫu mới (xuất Excel đọc file này)."
    assert not world["old_snapshot"].exists(), "Bản lưu cũ được xóa."
    assert snapshot_files(world["tmp"]) == [new_snapshot.name]
    sheet = openpyxl.load_workbook(new_snapshot).active
    assert sheet.cell(2, 6).value == "Thời hạn bảo quản"
    data = json.loads(db.query(Submission).one().data_json)
    assert data == {"col_0": "Tập lưu"}, "Bản đã nhập giữ nguyên, ô mới trống."


@pytest.mark.parametrize(("new_labels", "message"), [
    (["Tiêu đề hồ sơ", "Thời hạn bảo quản", *BASE[1:]], "Thời gian bắt đầu (cột 2)"),
    ([*BASE[:4], "Trích yếu", "Thời hạn bảo quản"], "Trích yếu nội dung (cột 5)"),
    (BASE[:4], "Trích yếu nội dung (cột 5)"),
])
def test_inserting_renaming_or_removing_old_columns_is_refused(db, world, new_labels, message):
    project = world["project"]
    before = (project.template_filename_snapshot, project.form_schema_json_snapshot)
    write_template(world["template_file"], new_labels)
    with pytest.raises(HTTPException) as error:
        refresh(db, project.id)
    assert error.value.status_code == 400
    assert message in error.value.detail and "Chỉ được thêm cột mới ở cuối biểu mẫu." in error.value.detail
    db.refresh(project)
    assert (project.template_filename_snapshot, project.form_schema_json_snapshot) == before
    assert snapshot_files(world["tmp"]) == [world["old_snapshot"].name], "Không để lại bản lưu thừa."


def test_a_template_without_new_columns_is_refused(db, world):
    with pytest.raises(HTTPException) as error:
        refresh(db, world["project"].id)
    assert error.value.status_code == 400
    assert error.value.detail.startswith("Biểu mẫu chưa có cột mới.")
    assert "File mau.xlsx trên máy chủ đọc được 5 cột (cột cuối: Trích yếu nội dung); dự án đang có 5 cột." \
        in error.value.detail
    assert snapshot_files(world["tmp"]) == [world["old_snapshot"].name]


def test_a_handed_over_project_and_an_unknown_project_are_refused(db, world):
    project = world["project"]
    project.handover_locked_at = datetime(2026, 12, 8)
    db.commit()
    write_template(world["template_file"], [*BASE, "Thời hạn bảo quản"])
    with pytest.raises(HTTPException) as error:
        refresh(db, project.id)
    assert error.value.status_code == 423
    with pytest.raises(HTTPException) as error:
        refresh(db, 9999)
    assert error.value.status_code == 404


def test_appended_fields_compares_names_and_labels():
    old = [{"fields": [{"col_index": 0, "name": "col_0", "label": "A"}]}]
    new = [{"fields": [{"col_index": 0, "name": "col_0", "label": "A"},
                       {"col_index": 2, "name": "col_2", "label": "C"},
                       {"col_index": 1, "name": "col_1", "label": "B"}]}]
    assert appended_fields(old, new) == ["B", "C"]
    with pytest.raises(ValueError):
        appended_fields(old, [{"fields": [{"col_index": 0, "name": "col_0", "label": "A2"}]}])
