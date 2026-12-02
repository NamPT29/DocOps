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
from server.models_entry_qc import (
    CaseEntryQcSampleItem,
    CaseEntryQcSampling,
    CaseEntryQcResult,
)
from server.repositories.project_admin_repository import ProjectAdminRepository


# Check nhập vòng 2 đã bỏ (TG18) nhưng bảng mẫu cũ vẫn còn: các test dưới tạo dữ liệu mẫu cũ trực tiếp
# để kiểm xóa dự án/phiếu vẫn đúng khi bật khóa ngoại.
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


def add_legacy_sample(test_db, project_id, case_id, submission_id, admin_id):
    sampling = CaseEntryQcSampling(project_id=project_id, case_id=case_id, round=2, population_count=1,
                                   sample_size=1, sample_rate_percent=100.0, seed=123, created_by_user_id=admin_id)
    test_db.add(sampling)
    test_db.flush()
    test_db.add(CaseEntryQcSampleItem(sampling_id=sampling.id, submission_id=submission_id,
                                      baseline_data_json="{}", final_data_json="{}"))
    test_db.commit()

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

def test_delete_project_with_legacy_round2_sample(fk_client, fk_db):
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
    add_legacy_sample(fk_db, p1.id, c1.id, sub_id, admin.id)

    # Delete project
    res = fk_client.delete(f"/api/projects/{p1.id}")
    assert res.status_code == 200

    assert fk_db.query(CaseEntryQcSampleItem).count() == 0
    assert fk_db.query(CaseEntryQcSampling).count() == 0
    assert fk_db.query(CaseEntryQcResult).count() == 0


def test_delete_submission_with_legacy_round2_sample(fk_client, fk_db):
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
    add_legacy_sample(fk_db, p1.id, c1.id, sub_id, admin.id)

    res = fk_client.delete(f"/api/submissions/{sub_id}")
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "entry_qc_sampled"

    assert fk_db.get(Submission, sub_id) is not None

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
    make_submissions(fk_db, p1.id, c1.id, admin.id, 1)
    sub_id = fk_db.query(Submission).first().id

    fk_db.add(CaseEntryQcSampling(
        project_id=p1.id, 
        case_id=c1.id, 
        round=2, 
        population_count=1, 
        sample_size=1, 
        sample_rate_percent=100.0, 
        seed=123, 
        created_by_user_id=admin.id
    ))
    fk_db.commit()

    sampling = fk_db.query(CaseEntryQcSampling).first()

    fk_db.add(CaseEntryQcSampleItem(sampling_id=sampling.id, submission_id=sub_id, baseline_data_json="{}"))
    fk_db.commit()

    with pytest.raises(IntegrityError):
        from sqlalchemy import text
        fk_db.execute(text(f"DELETE FROM submissions WHERE id = {sub_id}"))

def test_delete_submission_with_legacy_round2_sample_non_admin(fk_client, fk_db):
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
    add_legacy_sample(fk_db, p1.id, c1.id, sub_id, admin.id)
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

