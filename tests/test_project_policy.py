"""FR-PRJ-01/03: per-project policy with QC-01 defaults (QC-01/02/03/07/08/09)."""

from datetime import timedelta
from decimal import Decimal

import jwt
import pytest
from pydantic import ValidationError
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from server.database import get_db, get_utc_now
from server.models import Project, ProjectPolicy, Template, User, UserLoginSession
from server.routers import projects
from server.routers.auth import ALGORITHM, SECRET_KEY
from server.services import project_policy_service as policy_service

DEFAULTS = {
    "error_threshold_percent": 5.0,
    "box_deadline_days": 2,
    "organ_code": None,
    "file_notation": None,
    "fonds_code": None,
    "fonds_name": None,
    "catalog_number": None,
    "default_year": None,
    "ocr_read_mode": "text_layer",
}
PAY_FACTORS = ("bad_paper_factor", "overtime_factor", "sunday_factor")


@pytest.fixture()
def world(db):
    admin = User(username="pm", password="x", role="admin")
    staff = User(username="nv1", password="x", role="user")
    template = Template(name="t", filename="t.xlsx", is_active=True)
    db.add_all([admin, staff, template])
    db.flush()
    project = Project(
        name="Bộ Y tế", root_folder_name="byt", template_id=template.id,
        template_name_snapshot="t", template_filename_snapshot="t.xlsx",
        case_level=1, report_mode="pdf", created_by_user_id=admin.id,
    )
    db.add(project)
    db.commit()
    return {"db": db, "admin": admin, "staff": staff, "project": project}


def _admin(world):
    return {"id": world["admin"].id, "username": "pm", "role": "admin"}


def _get(world):
    return projects.api_get_project_policy(
        world["project"].id, current_user=_admin(world), db=world["db"],
    )["data"]


def _put(world, **values):
    return projects.api_update_project_policy(
        world["project"].id,
        projects.ProjectPolicyRequest(**values),
        current_user=_admin(world),
        db=world["db"],
    )["data"]


def test_unconfigured_project_uses_qc01_defaults(world):
    policy = _get(world)
    assert policy["qc_version"] == "QC-01 v0.4.2"
    assert policy["values"] == DEFAULTS
    assert set(policy["overrides"].values()) == {None}
    assert policy["updated_by"] is None
    labels = {field["key"]: field["label"] for field in policy["fields"]}
    assert labels["error_threshold_percent"] == "Ngưỡng lỗi của bộ hồ sơ (BR-07)"
    assert labels["box_deadline_days"] == "Hạn giữ bộ hồ sơ"


def test_admin_overrides_some_fields_and_the_rest_follow_qc01(world):
    policy = _put(
        world,
        error_threshold_percent="4,5",  # Vietnamese decimal comma is accepted
        organ_code="H05.02.02",
        file_notation="HC",
    )
    assert policy["values"] == {
        **DEFAULTS,
        "error_threshold_percent": 4.5,
        "organ_code": "H05.02.02",
        "file_notation": "HC",
    }
    assert policy["overrides"]["box_deadline_days"] is None
    assert policy["updated_by"] == "pm"
    row = world["db"].get(ProjectPolicy, world["project"].id)
    assert row.error_threshold_percent == Decimal("4.5")
    assert row.box_deadline_days is None


def test_empty_values_return_to_the_defaults(world):
    _put(world, box_deadline_days=3, organ_code="H05")
    policy = _put(world, box_deadline_days=None, organ_code="  ")
    assert policy["values"] == DEFAULTS
    assert set(policy["overrides"].values()) == {None}


def test_a_new_qc01_version_reaches_only_fields_left_empty(world, monkeypatch):
    _put(world, error_threshold_percent=4)
    monkeypatch.setitem(policy_service.QC01_DEFAULTS, "error_threshold_percent", Decimal("3"))
    monkeypatch.setitem(policy_service.QC01_DEFAULTS, "box_deadline_days", 5)

    values = _get(world)["values"]
    assert values["error_threshold_percent"] == 4.0  # set by the admin, kept
    assert values["box_deadline_days"] == 5  # empty, follows QC-01

    effective = policy_service.get_effective_policy(world["db"], project_id=world["project"].id)
    assert effective["box_deadline_days"] == 5
    assert effective["error_threshold_percent"] == Decimal("4")


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("error_threshold_percent", 100.5, "từ 0 đến 100"),
        ("error_threshold_percent", -1, "từ 0 đến 100"),
        ("error_threshold_percent", 1.234, "tối đa 2 chữ số thập phân"),
        ("error_threshold_percent", "abc", "phải là số"),
        ("box_deadline_days", 0, "từ 1 đến 365"),
        ("box_deadline_days", 366, "từ 1 đến 365"),
        ("box_deadline_days", 2.5, "số ngày nguyên"),
        ("organ_code", "H05 02", "không khoảng trắng"),
        ("organ_code", "Hà Nội", "chữ không dấu"),
        ("file_notation", "H.C", "_ -"),
        ("fonds_code", "x" * 51, "Mã phông dài quá 50 ký tự"),
        ("fonds_name", "x" * 256, "Tên phông dài quá 255 ký tự"),
        ("catalog_number", "1" * 51, "Mục lục số dài quá 50 ký tự"),
        ("default_year", "05", "năm 4 chữ số"),
        ("default_year", 2005.5, "năm 4 chữ số"),
        ("default_year", True, "năm 4 chữ số"),
        ("default_year", 1944, "từ 1945 đến"),
        ("default_year", 9999, "từ 1945 đến"),
        ("ocr_read_mode", "anh", "chỉ nhận: text_layer, image"),
        ("ocr_read_mode", 1, "chỉ nhận: text_layer, image"),
    ],
)
def test_limits_are_checked_field_by_field(world, field, value, message):
    with pytest.raises(HTTPException) as error:
        _put(world, **{field: value})
    assert error.value.status_code == 400
    assert message in error.value.detail
    assert world["db"].get(ProjectPolicy, world["project"].id) is None


def test_range_bounds_are_inclusive(world):
    policy = _put(
        world,
        error_threshold_percent=100,
        box_deadline_days=365,
    )
    assert policy["values"]["error_threshold_percent"] == 100.0
    assert policy["values"]["box_deadline_days"] == 365
    assert _put(world, error_threshold_percent=0)["values"]["error_threshold_percent"] == 0.0


def test_unknown_project_and_unknown_fields_are_rejected(world):
    with pytest.raises(HTTPException) as error:
        projects.api_get_project_policy(9999, current_user=_admin(world), db=world["db"])
    assert error.value.status_code == 404
    with pytest.raises(ValueError):
        projects.ProjectPolicyRequest(error_rate=5)


def test_round2_settings_are_gone(world):
    # Check nhập vòng 2 đã bỏ (TG18): không còn tham số, gửi lên thì bị từ chối như trường lạ.
    assert "sample_rate_percent" not in _get(world)["values"]
    assert "entry_qc_round2_enabled" not in _get(world)["values"]
    for field in ("sample_rate_percent", "entry_qc_round2_enabled"):
        with pytest.raises(ValueError):
            projects.ProjectPolicyRequest(**{field: 1})


def test_full_payload_can_be_saved(world):
    # Send all fields as they would be from the form
    payload = {
        "error_threshold_percent": 3.0,
        "box_deadline_days": 1,
        "organ_code": "T123",
        "file_notation": "LT",
        "fonds_code": "01",
        "fonds_name": "Bộ Y tế",
        "catalog_number": "1",
        "default_year": 2005,
        "ocr_read_mode": "image",
    }
    policy = _put(world, **payload)
    assert policy["values"] == payload


def test_pay_rate_factors_are_no_longer_project_policy(world):
    """QC-01 v0.3.1: hệ số đơn giá QC-07/09 không cấu hình theo dự án (chi trả tính ngoài phần mềm, TG1)."""
    policy = _get(world)
    for key in PAY_FACTORS:
        assert key not in policy["values"] and key not in policy["defaults"] and key not in policy["overrides"]
        assert key not in {field["key"] for field in policy["fields"]}
        with pytest.raises(ValidationError):
            projects.ProjectPolicyRequest(**{key: 1.3})


def test_policy_keys_match_request_model():
    assert set(policy_service.POLICY_KEYS) == set(projects.ProjectPolicyRequest.model_fields.keys())


def test_only_admins_reach_the_policy_api(world):
    db = world["db"]
    app = FastAPI()
    app.include_router(projects.router)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    def headers(user):
        login = UserLoginSession(
            session_id=f"s-{user.id}", user_id=user.id, browser_id=f"b-{user.id}",
            expires_at=get_utc_now() + timedelta(minutes=10),
        )
        db.add(login)
        db.commit()
        token = jwt.encode({"sub": str(user.id), "sid": login.session_id}, SECRET_KEY, algorithm=ALGORITHM)
        return {"Authorization": f"Bearer {token}"}

    url = f"/api/projects/{world['project'].id}/policy"
    assert client.get(url, headers=headers(world["staff"])).status_code == 403
    admin_headers = headers(world["admin"])
    assert client.put(url, json={"box_deadline_days": 3}, headers=admin_headers).status_code == 200
    assert client.get(url, headers=admin_headers).json()["data"]["values"]["box_deadline_days"] == 3


def test_export_profile_setting_is_gone(world):
    """QC-01 v0.4.2: chỉ còn chuẩn xuất Khối Nhà nước (NN-SIP); Khối Đảng (DANG-HD40) đã bỏ cùng cài đặt Chuẩn xuất."""
    policy = _get(world)
    for part in ("values", "defaults", "overrides"):
        assert "export_profile" not in policy[part]
    assert "export_profile" not in {field["key"] for field in policy["fields"]}
    assert "export_profiles" not in policy
    assert not hasattr(ProjectPolicy, "export_profile")
    for value in ("NN-SIP", "DANG-HD40"):
        with pytest.raises(ValidationError):
            projects.ProjectPolicyRequest(export_profile=value)


def test_fonds_fields_are_free_text_trimmed_and_stored(world):
    """MB1: Mã phông, Tên phông, Mục lục số là chữ tự do (có dấu, khoảng trắng), bỏ khoảng trắng thừa."""
    policy = _put(world, fonds_code=" 01 ", fonds_name="  Bộ   Y tế ", catalog_number="1")
    assert policy["values"]["fonds_code"] == "01"
    assert policy["values"]["fonds_name"] == "Bộ Y tế"
    assert policy["values"]["catalog_number"] == "1"
    row = world["db"].get(ProjectPolicy, world["project"].id)
    assert (row.fonds_code, row.fonds_name, row.catalog_number) == ("01", "Bộ Y tế", "1")
    effective = policy_service.get_effective_policy(world["db"], project_id=world["project"].id)
    assert effective["fonds_name"] == "Bộ Y tế"
    labels = {field["key"]: field["label"] for field in policy["fields"]}
    assert labels["fonds_name"] == "Tên phông"
    assert _put(world, fonds_name="x" * 255)["values"]["fonds_name"] == "x" * 255


def test_default_year_is_stored_as_a_number(world):
    """SN8: Năm của hồ sơ (dùng khi thư mục không có Năm); nhận số hoặc chữ "2005", để trống là không đặt."""
    policy = _put(world, default_year=" 2005 ")
    assert policy["values"]["default_year"] == 2005
    assert world["db"].get(ProjectPolicy, world["project"].id).default_year == 2005
    assert policy_service.get_effective_policy(world["db"], project_id=world["project"].id)["default_year"] == 2005
    labels = {field["key"]: field["label"] for field in policy["fields"]}
    assert labels["default_year"] == "Năm của hồ sơ"
    assert _put(world, default_year=1945)["values"]["default_year"] == 1945
    assert _put(world, default_year="")["values"]["default_year"] is None


def test_ocr_read_mode_is_chosen_per_project_and_found_from_the_file(world):
    """OB5: admin chọn cách đọc OCR gợi ý cho dự án; API OCR tra dự án qua file PDF."""
    from server.models import AssignedDocument, ProjectCase, ProjectDocumentAsset, ProjectReportUnit

    db, project = world["db"], world["project"]
    case = ProjectCase(project_id=project.id, case_key="001", display_name="001")
    db.add(case)
    db.flush()
    report = ProjectReportUnit(project_id=project.id, case_id=case.id, report_key="001/a.pdf", display_name="a.pdf")
    document = AssignedDocument(original_filename="a.pdf", uuid_filename="u-a.pdf")
    stray = AssignedDocument(original_filename="b.pdf", uuid_filename="u-b.pdf")
    db.add_all([report, document, stray])
    db.flush()
    db.add(ProjectDocumentAsset(
        project_id=project.id, case_id=case.id, report_unit_id=report.id, relative_path="001/a.pdf",
        normalized_relative_path="001/a.pdf", original_filename="a.pdf", storage_filename="u-a.pdf",
        content_sha256="a" * 64, byte_size=1, status="active", assigned_document_id=document.id,
    ))
    db.commit()

    mode = policy_service.ocr_read_mode_for_document
    assert mode(db, uuid_filename="u-a.pdf") == "text_layer", "chưa chọn: giữ cách đọc cũ (ưu tiên lớp chữ)"
    policy = _put(world, ocr_read_mode=" image ")
    assert policy["values"]["ocr_read_mode"] == "image" and policy["overrides"]["ocr_read_mode"] == "image"
    assert {field["key"]: field["label"] for field in policy["fields"]}["ocr_read_mode"] == "Cách đọc OCR gợi ý"
    assert mode(db, uuid_filename="u-a.pdf") == "image"
    assert mode(db, uuid_filename="u-b.pdf") == "text_layer", "file chưa thuộc dự án nào: mặc định"
    assert mode(db, uuid_filename="khong-co.pdf") == "text_layer"
    assert _put(world, ocr_read_mode="")["values"]["ocr_read_mode"] == "text_layer", "để trống: về mặc định"
