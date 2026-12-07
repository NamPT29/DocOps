import pytest
from fastapi.testclient import TestClient

from server.models import (
    Project, ProjectMember, ProjectStage, User, ProjectCase,
    ArrangementDossier, Submission, Template
)
from server.models_workflow import CaseStageState

@pytest.fixture(scope="function")
def sqlite_engine(tmp_path):
    from sqlalchemy import create_engine
    db_path = tmp_path / "test.db"
    return create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

@pytest.fixture(scope="function")
def db_session(sqlite_engine):
    from alembic.config import Config
    from alembic import command
    from server.database import SessionLocal

    alembic_cfg = Config("alembic.ini")
    with sqlite_engine.begin() as connection:
        alembic_cfg.attributes["connection"] = connection
        command.upgrade(alembic_cfg, "head")

    Session = type(SessionLocal)(bind=sqlite_engine)
    db = Session()
    try:
        yield db
    finally:
        db.rollback()
        db.close()
        sqlite_engine.dispose()

@pytest.fixture(scope="function")
def client(db_session, tmp_path, monkeypatch):
    from server.main import app
    from server.database import get_db
    from server.routers.auth import get_current_user, get_admin_user
    
    monkeypatch.setenv("DOCUMENT_SOURCE_ROOT", str(tmp_path))
    
    app.dependency_overrides[get_db] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def setup_data(db_session):
    admin = User(id=1, username="admin", password="", full_name="Admin", role="admin", account_type="staff")
    staff = User(id=2, username="staff", password="", full_name="Staff", role="user", account_type="staff")
    ctv = User(id=3, username="ctv", password="", full_name="CTV", role="user", account_type="ctv")
    staff_not = User(id=4, username="staff_not", password="", full_name="Staff Not", role="user", account_type="staff")
    db_session.add_all([admin, staff, ctv, staff_not])
    
    t = Template(id=1, name="T", filename="t")
    db_session.add(t)

    # Dự án A: có bước scan và entry_qc, staff là thành viên scan, ctv là thành viên scan (nhưng bị chặn)
    pA = Project(id=1, name="A", root_folder_name="A", template_id=1, template_name_snapshot="T", template_filename_snapshot="t", case_level=1, report_mode="pdf", created_by_user_id=1)
    # Dự án B: có bước scan (nhưng staff ko phải thành viên), staff là reviewer
    pB = Project(id=2, name="B", root_folder_name="B", template_id=1, template_name_snapshot="T", template_filename_snapshot="t", case_level=1, report_mode="pdf", created_by_user_id=1)
    # Dự án C: có bước scan, staff ko phân công
    pC = Project(id=3, name="C", root_folder_name="C", template_id=1, template_name_snapshot="T", template_filename_snapshot="t", case_level=1, report_mode="pdf", created_by_user_id=1)
    # Dự án D: ko có quy trình (chưa bật), staff là reviewer
    pD = Project(id=4, name="D", root_folder_name="D", template_id=1, template_name_snapshot="T", template_filename_snapshot="t", case_level=1, report_mode="pdf", created_by_user_id=1)
    
    db_session.add_all([pA, pB, pC, pD])
    db_session.flush()

    db_session.add(ProjectStage(project_id=pA.id, stage_key="scan", position=1, is_enabled=True))
    db_session.add(ProjectStage(project_id=pA.id, stage_key="data_entry", position=2, is_enabled=True))
    db_session.add(ProjectStage(project_id=pA.id, stage_key="entry_qc", position=3, is_enabled=True))
    db_session.add(ProjectStage(project_id=pB.id, stage_key="scan", position=1, is_enabled=True))
    db_session.add(ProjectStage(project_id=pC.id, stage_key="scan", position=1, is_enabled=True))
    
    
    db_session.add(ProjectMember(project_id=pB.id, user_id=staff.id, member_role="reviewer", is_active=True))
    db_session.add(ProjectMember(project_id=pD.id, user_id=staff.id, member_role="reviewer", is_active=True))

    caseA = ProjectCase(id=1, project_id=pA.id, case_key="boxA", display_name="Box A")
    caseB = ProjectCase(id=2, project_id=pB.id, case_key="boxB", display_name="Box B")
    db_session.add_all([caseA, caseB])
    db_session.commit()

    return {
        "admin": admin, "staff": staff, "ctv": ctv, "staff_not": staff_not,
        "pA": pA, "pB": pB, "pC": pC, "pD": pD,
        "caseA": caseA, "caseB": caseB
    }

def get_as(client, user, path):
    from server.routers.auth import get_current_user, get_admin_user
    client.app.dependency_overrides[get_current_user] = lambda: {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role, "session_id": "test"}
    def _admin():
        if user.role != "admin":
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="Yêu cầu quyền Quản trị viên")
        return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role, "session_id": "test"}
    client.app.dependency_overrides[get_admin_user] = _admin
    return client.get(path)

def post_as(client, user, path, json):
    from server.routers.auth import get_current_user, get_admin_user
    client.app.dependency_overrides[get_current_user] = lambda: {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role, "session_id": "test"}
    def _admin():
        if user.role != "admin":
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="Yêu cầu quyền Quản trị viên")
        return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role, "session_id": "test"}
    client.app.dependency_overrides[get_admin_user] = _admin
    return client.post(path, json=json)

def test_a_staff_my_projects(client, db_session, setup_data):
    staff = setup_data["staff"]
    resp = get_as(client, staff, "/api/workflow/my-projects")
    assert resp.status_code == 200
    data = resp.json()["data"]
    # Dự án mà người dùng là người kiểm tra (B, D); A, C không giao gì. XH7a: D chưa cấu hình quy trình vẫn có
    # (Nhập liệu, Check nhập bắt buộc ở mọi dự án). Thành viên bước đã bỏ (T8), bảng project_stage_members đã xóa (X2).
    assert data == [
        {"project_id": setup_data["pD"].id, "name": "D", "stages": [], "is_reviewer": True},
        {"project_id": setup_data["pB"].id, "name": "B", "stages": [], "is_reviewer": True},
    ]

def test_b_inactive_member(client, db_session, setup_data):
    staff = setup_data["staff"]
    
    # Người kiểm tra không còn hoạt động ở B thì B biến mất khỏi danh sách.
    m = db_session.query(ProjectMember).filter_by(project_id=setup_data["pB"].id, user_id=staff.id).first()
    m.is_active = False
    db_session.commit()

    resp = get_as(client, staff, "/api/workflow/my-projects")
    assert [item["name"] for item in resp.json()["data"]] == ["D"]

def test_c_ctv_access(client, db_session, setup_data):
    ctv = setup_data["ctv"]
    
    # my-projects
    resp = get_as(client, ctv, "/api/workflow/my-projects")
    assert resp.status_code == 200
    assert len(resp.json()["data"]) == 0

SCAN_PATHS = (
    ("post", "/scan-packages"),
    ("get", "/scan-packages"),
    ("get", "/scan-packages/1/check-view"),
    ("get", "/scan-packages/1/files/1"),
    ("post", "/scan-packages/1/files/1/whiteout"),
)


def test_d_scan_api_is_gone(client, setup_data):
    """Lát T2: bỏ Nộp S và Check scan; mọi đường dẫn gói scan không còn, kể cả với Admin."""
    admin = setup_data["admin"]
    base = f"/api/projects/{setup_data['pA'].id}/cases/{setup_data['caseA'].id}"
    for method, suffix in SCAN_PATHS:
        if method == "post":
            resp = post_as(client, admin, base + suffix, {"folder_path": "test"})
        else:
            resp = get_as(client, admin, base + suffix)
        # POST rơi vào route tĩnh chỉ nhận GET (/{filename:path}) nên là 405; GET là 404.
        assert resp.status_code == (405 if method == "post" else 404), (method, suffix, resp.status_code)
    # client.app.routes không liệt kê route của router con (FastAPI bọc lại), nên đọc bảng đường dẫn OpenAPI.
    paths = client.app.openapi()["paths"]
    assert "/api/projects/{project_id}/dossiers/assign" in paths  # bảng không rỗng
    assert not [path for path in paths if "scan-packages" in path]


REMOVED_DOCUMENT_PATHS = (
    "/server-folders", "/server-folder/scan", "/server-folder/import", "/server-folder/jobs/{job_id}",
    "/upload-assign", "/assignments/folders", "/assignments/revoke", "/reviewer-folder-assignments",
    "/reviewer-folders/redistribute", "/inventory",
)


def test_e_legacy_document_coordination_api_is_gone(client, setup_data):
    """Lát R1: API điều phối tài liệu cũ (thư mục máy chủ, giao, kho, thu hồi, chia lại) đã gỡ, kể cả với Admin.

    Chỉ còn /api/documents/stats (trang Tổng quan) và /api/documents/my-queue (người nhập)."""
    from server.routers import documents

    assert sorted(route.path for route in documents.router.routes) == ["/api/documents/my-queue", "/api/documents/stats"]
    for suffix in REMOVED_DOCUMENT_PATHS:
        assert get_as(client, setup_data["admin"], "/api/documents" + suffix.replace("{job_id}", "1")).status_code == 404


def test_f_my_work_entry_qc(client, db_session, setup_data):
    # XH5: việc Check nhập là các bộ hồ sơ người kiểm tra đang giữ mà chưa chốt (không theo hộp nữa).
    from server.models import DossierAssignment, ProjectDocumentAsset, ProjectReportUnit
    from server.models_entry_qc import DossierEntryQcResult
    from server.utils.dossier_utils import dossier_folder_key

    staff = setup_data["staff"]
    pA = setup_data["pA"]
    caseA = setup_data["caseA"]
    db_session.add(ProjectMember(project_id=pA.id, user_id=staff.id, member_role="reviewer", is_active=True))
    report = ProjectReportUnit(project_id=pA.id, case_id=caseA.id, report_key="r", display_name="R")
    db_session.add(report)
    db_session.flush()
    db_session.add(ProjectDocumentAsset(
        project_id=pA.id, case_id=caseA.id, report_unit_id=report.id, relative_path="boxA/a.pdf",
        normalized_relative_path="boxa/a.pdf", original_filename="a.pdf", storage_filename="s-a",
        content_sha256="0" * 64, byte_size=1, status="active"))
    folder_key = dossier_folder_key("boxA/a.pdf", caseA.case_key)
    db_session.add(DossierAssignment(project_id=pA.id, case_id=caseA.id, folder_key=folder_key, role="reviewer",
                                     user_id=staff.id, assigned_by_user_id=1))
    db_session.commit()

    resp = get_as(client, staff, f"/api/projects/{pA.id}/workflow/my-work")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert [(item["stage_key"], item["folder_key"], item["gate_code"]) for item in data] == [
        ("entry_qc", folder_key, "entry_qc_waiting_review")]

    # Chốt Check nhập (một vòng) -> hết việc.
    db_session.add(DossierEntryQcResult(project_id=pA.id, case_id=caseA.id, folder_key=folder_key, round=1,
                                        passed=True, threshold_percent=20.0))
    db_session.commit()
    assert get_as(client, staff, f"/api/projects/{pA.id}/workflow/my-work").json()["data"] == []

    # staff_not không giữ bộ nào -> không có việc.
    staff_not = setup_data["staff_not"]
    assert get_as(client, staff_not, f"/api/projects/{pA.id}/workflow/my-work").json()["data"] == []


def test_g_admin_access(client, db_session, setup_data):
    admin = setup_data["admin"]

    assert get_as(client, admin, "/api/workflow/my-projects").status_code == 200
    assert get_as(client, admin, "/api/documents/stats").status_code == 200


def test_h_notification_api_is_gone(client, setup_data):
    """Lát R2: bỏ tính năng thông báo (không còn chỗ gửi; người dùng chọn bỏ 05/12/2026). Bảng CSDL giữ nguyên."""
    import importlib.util

    assert importlib.util.find_spec("server.routers.notifications") is None
    admin = setup_data["admin"]
    assert get_as(client, admin, "/api/notifications").status_code == 404
    assert post_as(client, admin, "/api/notifications", {"title": "x", "message": "y", "recipient_user_ids": [admin.id]}).status_code == 405
