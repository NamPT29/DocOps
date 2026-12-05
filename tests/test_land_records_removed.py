"""NN2: phần mềm chỉ phục vụ khối Nhà nước; code địa chính cũ (biểu mẫu Giấy chứng nhận QSDĐ) đã xóa.

Kiểm: API địa chính không còn, sheet "Data" không bị gán nhãn/nhóm cột địa chính cứng (nhóm cột chỉ theo cấu hình
separators của biểu mẫu), tải lại biểu mẫu vẫn xóa bộ nhớ đệm schema, danh sách bản nhập không còn trường CMND.
"""
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
from openpyxl import Workbook
from starlette.datastructures import UploadFile

from server.routers import templates
from server.services.excel_service import get_form_schema
from server.services.submission_service import SubmissionService
from server.services.template_cache_service import template_artifact_cache

REPO = Path(__file__).resolve().parents[1]
ADMIN = {"id": 1, "username": "admin", "full_name": "Quản trị", "role": "admin", "session_id": "s-1"}


def test_land_records_endpoints_are_gone():
    from fastapi.testclient import TestClient
    from server.main import app

    paths = TestClient(app).app.openapi()["paths"]
    assert any(path.startswith("/api/templates/{template_id}/") for path in paths)
    removed = [p for p in paths if p.endswith(("/process-field", "/maxa_mapping", "/don_vi_do_mapping"))]
    assert removed == []


def _schema_for_data_sheet(mocker, config=None):
    columns = pd.MultiIndex.from_tuples(
        [("Nhóm", f"Cột {index}", "Phần", "Chi tiết") for index in range(1, 19)]
    )
    mocker.patch(
        "server.services.excel_service._detect_excel_layout",
        return_value=("Data", [0, 1, 2, 3]),
    )
    mocker.patch("pandas.read_excel", return_value=pd.DataFrame(columns=columns))
    schema = get_form_schema("dummy.xlsx", {}, config)
    return {field["col_index"] + 1: field for group in schema for field in group["fields"]}


def test_data_sheet_has_no_hardcoded_land_record_labels_or_groups(mocker):
    fields = _schema_for_data_sheet(mocker)

    # Trước đây cột 17 sheet "Data" mất tên cột và bị gắn nhóm "Địa chỉ sử dụng".
    assert fields[17]["label"] == "Cột 17 - Phần - Chi tiết"
    assert "separator_above" not in fields[17]
    assert not any("separator_above" in field for field in fields.values())


def test_column_groups_still_come_from_template_config(mocker):
    fields = _schema_for_data_sheet(mocker, {"separators": {"17": {"title": "Nơi ban hành", "group_end": 18}}})

    assert fields[17]["separator_above"] == "Nơi ban hành"
    assert fields[17]["group_end"] == 18
    assert "separator_above" not in fields[16]


def _upload(name):
    data = BytesIO()
    Workbook().save(data)
    data.seek(0)
    return UploadFile(filename=name, file=data)


def test_reuploading_a_template_still_clears_its_cached_schema(db, tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPLATE_STORAGE_PATH", str(tmp_path))
    template_id = templates.upload_template(_upload("Mau.xlsx"), current_user=ADMIN, db=db)["data"]["id"]
    try:
        template_artifact_cache.get_or_compute("schema", template_id, "v1", lambda: {"fields": ["cũ"]})
        assert template_artifact_cache.get("schema", template_id, "v1") == {"fields": ["cũ"]}

        templates.upload_template(_upload("Mau.xlsx"), current_user=ADMIN, db=db)

        assert template_artifact_cache.get("schema", template_id, "v1") is None
    finally:
        template_artifact_cache.invalidate(template_id)


def test_submission_rows_carry_no_identity_card_fields():
    submission = SimpleNamespace(
        id=5, data_json=json.dumps({"col_8": "Tên giả lập", "col_13": "SO-GIAY-TO-GIA"}),
        assigned_document_id=None, folder_path="", template_id=None, created_at=None,
        is_checked=False, status="draft", created_by_user_id=None,
    )
    row = SubmissionService._build_submission_response(submission, 0, 1, 20, {}, {}, {}, {}, {})

    assert row["id"] == 5
    assert "ho_ten" not in row and "so_giay_to" not in row
    assert "SO-GIAY-TO-GIA" not in json.dumps(row, ensure_ascii=False)


def test_frontend_has_no_land_record_rules_or_sample_config():
    renderer = (REPO / "frontend/js/form_renderer.js").read_text(encoding="utf-8")
    config_js = (REPO / "frontend/js/template_config.js").read_text(encoding="utf-8")
    admin = (REPO / "frontend/admin.html").read_text(encoding="utf-8")
    main = (REPO / "server/main.py").read_text(encoding="utf-8")

    for needle in ("process-field", "address_autofill_rules", "slice_cols"):
        assert needle not in renderer
    assert "generateDefaultConfig" not in config_js and "Địa chỉ thửa đất" not in config_js
    assert "generate-default-config" not in admin and "(Mẫu 1)" not in admin
    assert "QSDĐ" not in main
    # Quy tắc chung vẫn giữ.
    for needle in ("sync_cols", "concat_rules", "date_cols", "linked_pairs"):
        assert needle in renderer
