import json
import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from fastapi.testclient import TestClient
from server.models import (
    Project,
    ProjectCase,
    Submission,
)
from server.models_entry_qc import CaseEntryQcResult
from server.repositories.project_admin_repository import ProjectAdminRepository


# Xóa dự án/phiếu có kết quả Check nhập phải đúng khi bật khóa ngoại (SQLite mặc định không kiểm).
# Bảng mẫu Check nhập vòng 2 (bỏ ở TG18) đã xóa ở migration 0024 (lát X2).
def setup_headers(app_overrides, user):
    from fastapi import HTTPException
    from server.routers.auth import get_admin_user, get_current_user

    def admin_dep():
        if user["role"] != "admin":
            raise HTTPException(status_code=403, detail="Yêu cầu quyền quản trị")
        return user

    app_overrides[get_current_user] = lambda: user
    app_overrides[get_admin_user] = admin_dep


def make_submissions(test_db, project_id, case_id, user_id, count, status="completed"):
    import uuid
    from server.models import AssignedDocument, ProjectDocumentAsset, ProjectReportUnit

    subs = []
    for i in range(count):
        report = ProjectReportUnit(project_id=project_id, case_id=case_id, report_key=f"r{i}", display_name=f"R{i}")
        test_db.add(report)
        test_db.flush()
        name = str(uuid.uuid4())
        document = AssignedDocument(original_filename="a", uuid_filename=name)
        test_db.add(document)
        test_db.flush()
        test_db.add(ProjectDocumentAsset(
            project_id=project_id, case_id=case_id, report_unit_id=report.id, assigned_document_id=document.id,
            relative_path=f"a{i}", normalized_relative_path=f"a{i}", original_filename=f"a{i}",
            storage_filename=name, content_sha256=name, byte_size=1, status="pending",
        ))
        test_db.flush()
        sub = Submission(assigned_document_id=document.id, data_json='{"field": "val"}', status=status,
                         created_by_user_id=user_id)
        test_db.add(sub)
        test_db.flush()
        subs.append(sub)
    test_db.commit()
    return subs


@pytest.fixture(scope="function")
def engine_with_fks(tmp_path):
    from sqlalchemy import create_engine
    db_path = tmp_path / "test_fks.db"
    engine = create_engine(f"sqlite:///{db_path}")
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    return engine

@pytest.fixture(scope="function")
def fk_db(engine_with_fks):
    from alembic.config import Config
    from alembic import command
    from server.database import SessionLocal

    # Setup schema
    alembic_cfg = Config("alembic.ini")
    with engine_with_fks.begin() as connection:
        alembic_cfg.attributes["connection"] = connection
        command.upgrade(alembic_cfg, "head")

    # Override SessionLocal to use our engine
    Session = type(SessionLocal)(bind=engine_with_fks)
    db = Session()
    try:
        yield db
    finally:
        db.rollback()
        db.close()
        engine_with_fks.dispose()

@pytest.fixture
def client():
    from server.main import app
    yield TestClient(app)

@pytest.fixture(scope="function")
def fk_client(fk_db, client):
    from server.database import get_db
    client.app.dependency_overrides[get_db] = lambda: fk_db
    try:
        yield client
    finally:
        from server.routers.auth import get_admin_user, get_current_user
        for dependency in (get_db, get_current_user, get_admin_user):
            client.app.dependency_overrides.pop(dependency, None)

def test_delete_project_with_entry_qc_result(fk_client, fk_db):
    from server.models import User, Template
    admin = User(username="admin", full_name="Admin", role="admin", password="")
    t1 = Template(name="T1", filename="t1")
    fk_db.add(admin)
    fk_db.add(t1)
    fk_db.commit()
    p1 = Project(name="Project 1", root_folder_name="P1", template_id=t1.id, template_name_snapshot="T1", template_filename_snapshot="t1", case_level=1, report_mode="pdf", created_by_user_id=admin.id)
    fk_db.add(p1)
    fk_db.commit()
    c1 = ProjectCase(project_id=p1.id, case_key="Case1", display_name="Case 1")
    fk_db.add(c1)
    fk_db.commit()
    setup_headers(fk_client.app.dependency_overrides, {"id": admin.id, "username": admin.username, "role": admin.role})

    make_submissions(fk_db, p1.id, c1.id, admin.id, 1)
    fk_db.add(CaseEntryQcResult(project_id=p1.id, case_id=c1.id, round=1, reports_total=1, reports_assessed=1, error_reports=0, total_fields=1, error_fields=0, rate_percent=0, threshold_percent=5, passed=True, created_by_user_id=admin.id))
    fk_db.commit()

    res = fk_client.delete(f"/api/projects/{p1.id}")
    assert res.status_code == 200
    assert "entry_qc_samplings" not in json.dumps(res.json())
    assert fk_db.query(CaseEntryQcResult).count() == 0
    assert fk_db.query(Submission).count() == 0


def test_delete_submission_of_a_box_with_entry_qc_result(fk_client, fk_db):
    from server.models import User, Template
    admin = User(username="admin", full_name="Admin", role="admin", password="")
    t1 = Template(name="T1", filename="t1")
    fk_db.add(admin)
    fk_db.add(t1)
    fk_db.commit()
    p1 = Project(name="Project 1", root_folder_name="P1", template_id=t1.id, template_name_snapshot="T1", template_filename_snapshot="t1", case_level=1, report_mode="pdf", created_by_user_id=admin.id)
    fk_db.add(p1)
    fk_db.commit()
    c1 = ProjectCase(project_id=p1.id, case_key="Case1", display_name="Case 1")
    fk_db.add(c1)
    fk_db.commit()
    setup_headers(fk_client.app.dependency_overrides, {"id": admin.id, "username": admin.username, "role": admin.role})

    make_submissions(fk_db, p1.id, c1.id, admin.id, 1)
    fk_db.add(CaseEntryQcResult(project_id=p1.id, case_id=c1.id, round=1, reports_total=1, reports_assessed=1, error_reports=0, total_fields=1, error_fields=0, rate_percent=0, threshold_percent=5, passed=True, created_by_user_id=admin.id))
    fk_db.commit()
    sub_id = fk_db.query(Submission).first().id

    res = fk_client.delete(f"/api/submissions/{sub_id}")
    assert res.status_code == 200, "không còn chặn 409 entry_qc_sampled (bảng mẫu vòng 2 đã xóa)"
    assert fk_db.get(Submission, sub_id) is None


def test_delete_submission_without_round2_sample(fk_client, fk_db):
    from server.models import User, Template
    admin = User(username="admin", full_name="Admin", role="admin", password="")
    t1 = Template(name="T1", filename="t1")
    fk_db.add(admin)
    fk_db.add(t1)
    fk_db.commit()
    p1 = Project(name="Project 1", root_folder_name="P1", template_id=t1.id, template_name_snapshot="T1", template_filename_snapshot="t1", case_level=1, report_mode="pdf", created_by_user_id=admin.id)
    fk_db.add(p1)
    fk_db.commit()
    c1 = ProjectCase(project_id=p1.id, case_key="Case1", display_name="Case 1")
    fk_db.add(c1)
    fk_db.commit()
    setup_headers(fk_client.app.dependency_overrides, {"id": admin.id, "username": admin.username, "role": admin.role})

    make_submissions(fk_db, p1.id, c1.id, admin.id, 1)
    sub = fk_db.query(Submission).first()
    sub_id = sub.id

    res = fk_client.delete(f"/api/submissions/{sub_id}")
    assert res.status_code == 200

    assert fk_db.get(Submission, sub_id) is None

def test_pragma_foreign_keys_on(fk_db):
    from server.models import User, Template
    admin = User(username="admin", full_name="Admin", role="admin", password="")
    t1 = Template(name="T1", filename="t1")
    fk_db.add(admin)
    fk_db.add(t1)
    fk_db.commit()
    p1 = Project(name="Project 1", root_folder_name="P1", template_id=t1.id, template_name_snapshot="T1", template_filename_snapshot="t1", case_level=1, report_mode="pdf", created_by_user_id=admin.id)
    fk_db.add(p1)
    fk_db.commit()
    c1 = ProjectCase(project_id=p1.id, case_key="Case1", display_name="Case 1")
    fk_db.add(c1)
    fk_db.commit()
    from sqlalchemy import inspect, text
    tables = set(inspect(fk_db.get_bind()).get_table_names())
    assert not tables & {"case_entry_qc_samplings", "case_entry_qc_sample_items"}
    with pytest.raises(IntegrityError):
        fk_db.execute(text(f"DELETE FROM users WHERE id = {admin.id}"))


def test_delete_submission_by_another_input_user_is_forbidden(fk_client, fk_db):
    from server.models import User, Template
    admin = User(username="admin", full_name="Admin", role="admin", password="")
    user1 = User(username="user1", full_name="User 1", role="user", account_type="staff", password="")
    user2 = User(username="user2", full_name="User 2", role="user", account_type="staff", password="")
    t1 = Template(name="T1", filename="t1")
    fk_db.add_all([admin, user1, user2, t1])
    fk_db.commit()
    p1 = Project(name="Project 1", root_folder_name="P1", template_id=t1.id, template_name_snapshot="T1", template_filename_snapshot="t1", case_level=1, report_mode="pdf", created_by_user_id=admin.id)
    fk_db.add(p1)
    fk_db.commit()
    c1 = ProjectCase(project_id=p1.id, case_key="Case1", display_name="Case 1")
    fk_db.add(c1)
    fk_db.commit()

    # User 1 makes the submission
    make_submissions(fk_db, p1.id, c1.id, user1.id, 1)
    fk_db.add(CaseEntryQcResult(project_id=p1.id, case_id=c1.id, round=1, reports_total=1, reports_assessed=1, error_reports=0, total_fields=1, error_fields=0, rate_percent=0, threshold_percent=5, passed=True, created_by_user_id=admin.id))
    fk_db.commit()
    
    setup_headers(fk_client.app.dependency_overrides, {"id": admin.id, "username": admin.username, "role": admin.role})
    sub_id = fk_db.query(Submission).first().id
    # Give user2 a dummy assigned document so they have can_input=True
    from server.models import AssignedDocument
    fk_db.add(AssignedDocument(original_filename="user2_dummy", uuid_filename="user2_dummy", assigned_to_user_id=user2.id))
    fk_db.commit()

    # Now login as user2 (not the creator)
    setup_headers(fk_client.app.dependency_overrides, {"id": user2.id, "username": user2.username, "role": user2.role})
    res = fk_client.delete(f"/api/submissions/{sub_id}")
    assert res.status_code == 403
    assert res.json()["detail"] == "Bạn không có quyền xóa hồ sơ này"

    assert fk_db.get(Submission, sub_id) is not None



def test_delete_project_removes_dossier_assignments_and_results(fk_client, fk_db):
    """XH1: xóa dự án xóa phân công và kết quả Check nhập theo bộ hồ sơ; dự án khác giữ nguyên."""
    from server.models import DossierAssignment, User, Template
    from server.models_entry_qc import DossierEntryQcResult
    admin = User(username="admin", full_name="Admin", role="admin", password="")
    worker = User(username="worker", full_name="Worker", role="user", password="")
    t1 = Template(name="T1", filename="t1")
    fk_db.add_all([admin, worker, t1])
    fk_db.commit()
    projects = []
    for name in ("P1", "P2"):
        project = Project(name=name, root_folder_name=name, template_id=t1.id, template_name_snapshot="T1",
                          template_filename_snapshot="t1", case_level=2, report_mode="pdf",
                          created_by_user_id=admin.id)
        fk_db.add(project)
        fk_db.commit()
        case = ProjectCase(project_id=project.id, case_key="2020/003", display_name="Hộp 3")
        fk_db.add(case)
        fk_db.commit()
        fk_db.add_all([
            DossierAssignment(project_id=project.id, case_id=case.id, folder_key="2020/003/0007", role="input",
                              user_id=worker.id, assigned_by_user_id=admin.id),
            DossierAssignment(project_id=project.id, case_id=case.id, folder_key="2020/003/0007",
                              role="reviewer", user_id=admin.id, assigned_by_user_id=admin.id),
            DossierEntryQcResult(project_id=project.id, case_id=case.id, folder_key="2020/003/0007", round=1,
                                 reports_total=1, reports_assessed=1, error_reports=1, total_fields=10,
                                 error_fields=1, rate_percent=10, threshold_percent=5, passed=False,
                                 created_by_user_id=admin.id),
        ])
        fk_db.commit()
        projects.append(project)
    p1_id, p2_id = projects[0].id, projects[1].id
    setup_headers(fk_client.app.dependency_overrides, {"id": admin.id, "username": admin.username, "role": admin.role})

    res = fk_client.delete(f"/api/projects/{p1_id}")
    assert res.status_code == 200, res.text
    fk_db.expire_all()
    assert fk_db.query(DossierAssignment).filter_by(project_id=p1_id).count() == 0
    assert fk_db.query(DossierEntryQcResult).filter_by(project_id=p1_id).count() == 0
    assert fk_db.query(DossierAssignment).filter_by(project_id=p2_id).count() == 2
    assert fk_db.query(DossierEntryQcResult).filter_by(project_id=p2_id).count() == 1
    assert fk_db.get(Project, p1_id) is None


def test_delete_project_graph_counts_dossier_rows(fk_db):
    """Repository tự xóa bảng theo bộ hồ sơ (không trông vào CASCADE) và trả số dòng đã xóa."""
    from server.models import DossierAssignment, User, Template
    from server.models_entry_qc import DossierEntryQcResult
    admin = User(username="admin", full_name="Admin", role="admin", password="")
    t1 = Template(name="T1", filename="t1")
    fk_db.add_all([admin, t1])
    fk_db.commit()
    project = Project(name="P1", root_folder_name="P1", template_id=t1.id, template_name_snapshot="T1",
                      template_filename_snapshot="t1", case_level=2, report_mode="pdf", created_by_user_id=admin.id)
    fk_db.add(project)
    fk_db.commit()
    case = ProjectCase(project_id=project.id, case_key="2020/003", display_name="Hộp 3")
    fk_db.add(case)
    fk_db.commit()
    fk_db.add_all([
        DossierAssignment(project_id=project.id, case_id=case.id, folder_key=f"2020/003/000{i}", role="input",
                          user_id=admin.id)
        for i in (1, 2, 3)
    ] + [
        DossierEntryQcResult(project_id=project.id, case_id=case.id, folder_key="2020/003/0001", round=r,
                             reports_total=1, reports_assessed=1, error_reports=0, total_fields=1, error_fields=0,
                             rate_percent=0, threshold_percent=5, passed=True, created_by_user_id=admin.id)
        for r in (1, 2)
    ])
    fk_db.commit()

    repository = ProjectAdminRepository(fk_db)
    counts = repository.delete_project_graph(project, repository.project_delete_manifest(project.id))
    assert counts["dossier_assignments"] == 3
    assert counts["dossier_entry_qc_results"] == 2
