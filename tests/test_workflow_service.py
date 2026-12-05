from datetime import timedelta

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from server.database import Base, get_db, get_utc_now
from server.models import (
    AssignedDocument,
    CaseStageState,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectMember,
    ProjectReportUnit,
    Submission,
    Template,
    User,
    UserLoginSession,
)
from server.routers import workflow
from server.routers.auth import ALGORITHM, SECRET_KEY
# Quy trình thật 4 bước (T8): Nhập liệu, Check nhập tính từ dữ liệu; Chuẩn hóa, Bàn giao chỉ Admin chuyển tay.
ALL_STAGES = ["data_entry", "entry_qc", "normalization", "handover"]


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'workflow.sqlite3').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


_TOKENS = {}


def _token(db, user):
    key = (id(db), user.id)
    if key in _TOKENS:
        return _TOKENS[key]
    login = UserLoginSession(
        session_id=f"s-{user.id}", user_id=user.id, browser_id=f"b-{user.id}",
        expires_at=get_utc_now() + timedelta(minutes=10),
    )
    db.add(login)
    db.commit()
    _TOKENS[key] = jwt.encode(
        {"sub": str(user.id), "sid": login.session_id}, SECRET_KEY, algorithm=ALGORITHM
    )
    return _TOKENS[key]


@pytest.fixture()
def world(db):
    admin = User(username="wf-admin", password="x", role="admin")
    scanner = User(username="wf-scanner", password="x", role="user")
    qc = User(username="wf-qc", password="x", role="user")
    outsider = User(username="wf-out", password="x", role="user")
    template = Template(name="t", filename="t.xlsx", is_active=True)
    db.add_all([admin, scanner, qc, outsider, template])
    db.flush()
    project = Project(
        name="P", root_folder_name="p", template_id=template.id,
        template_name_snapshot="t", template_filename_snapshot="t.xlsx",
        case_level=1, report_mode="pdf", created_by_user_id=admin.id,
    )
    db.add(project)
    db.flush()
    cases = []
    for key in ("001", "002"):
        case = ProjectCase(project_id=project.id, case_key=key, display_name=key)
        db.add(case)
        cases.append(case)
    db.flush()
    db.commit()

    app = FastAPI()
    app.include_router(workflow.router)
    app.include_router(workflow.catalog_router)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    def headers(user):
        return {"Authorization": f"Bearer {_token(db, user)}"}

    return {
        "db": db, "client": client, "headers": headers, "project": project,
        "cases": cases, "admin": admin, "scanner": scanner, "qc": qc, "outsider": outsider,
    }


def _configure(world, enabled=None, user=None):
    if enabled is None:
        enabled = ["normalization", "handover"]
    return world["client"].put(
        f"/api/projects/{world['project'].id}/workflow",
        json={"enabled_stages": enabled},
        headers=world["headers"](user or world["admin"]),
    )


def _transition(world, user, case, stage, action, reason=None):
    return world["client"].post(
        f"/api/projects/{world['project'].id}/workflow/cases/{case.id}/stages/{stage}/transition",
        json={"action": action, "reason": reason},
        headers=world["headers"](user),
    )


def test_new_tables_match_migrated_schema(tmp_path):
    pytest.importorskip("alembic")
    from server.migration_runner import upgrade_database
    from pathlib import Path

    engine = create_engine("sqlite+pysqlite:///:memory:")
    upgrade_database(engine, base_dir=Path(__file__).resolve().parents[1])
    migrated = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not table.info.get("revision"):
            continue
        assert {c["name"] for c in migrated.get_columns(table.name)} == {
            c.name for c in table.columns
        }
        assert {i["name"] for i in migrated.get_indexes(table.name)} >= {
            i.name for i in table.indexes
        }


def test_config_requires_admin_and_validates(world):
    assert _configure(world, user=world["scanner"]).status_code == 403
    assert _configure(world, enabled=[]).status_code == 400
    assert _configure(world, enabled=["nope"]).status_code == 400
    # Check nhập liệu cần bật kèm Nhập liệu.
    assert _configure(world, enabled=["entry_qc"]).status_code == 400

    ok = _configure(world, enabled=["data_entry", "entry_qc", "normalization"])
    assert ok.status_code == 200
    data = ok.json()["data"]
    stages = {s["key"]: s for s in data["stages"]}
    assert data["configured"] is True
    assert stages["normalization"]["enabled"] and not stages["handover"]["enabled"]
    # T8: Chuẩn hóa, Bàn giao không còn thành viên bước.
    assert stages["normalization"]["member_user_ids"] == []
    assert stages["handover"]["member_user_ids"] == []
    assert "backfilled_states" not in data


def test_config_ignores_legacy_members_field(world):
    """JS cũ còn gửi "members": máy chủ bỏ qua, không ghi thành viên bước nào (T8)."""
    from server.models import ProjectStageMember
    response = world["client"].put(
        f"/api/projects/{world['project'].id}/workflow",
        json={"enabled_stages": ["normalization", "handover"],
              "members": {"handover": [world["admin"].id]}},
        headers=world["headers"](world["admin"]),
    )
    assert response.status_code == 200
    assert world["db"].query(ProjectStageMember).count() == 0


def test_manual_stages_cycle_is_admin_only_and_audited(world):
    _configure(world)
    c1 = world["cases"][0]
    admin, staff = world["admin"], world["scanner"]

    # Người không phải Admin không chuyển được bước nào (trước T8: thành viên bước).
    for action in ("start", "complete", "reopen"):
        assert _transition(world, staff, c1, "normalization", action, "x").status_code == 403
    # Trả lại không còn là thao tác hợp lệ.
    assert _transition(world, admin, c1, "normalization", "reject", "x").status_code == 422

    # Bàn giao chờ Chuẩn hóa xong.
    blocked = _transition(world, admin, c1, "handover", "start")
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "stage_blocked"

    assert _transition(world, admin, c1, "normalization", "start").status_code == 200
    assert _transition(world, admin, c1, "normalization", "complete").status_code == 200
    assert _transition(world, admin, c1, "handover", "start").status_code == 200

    # Mở lại cần lý do và bị chặn khi bước sau đã bắt đầu.
    assert _transition(world, admin, c1, "normalization", "reopen").status_code == 400
    downstream = _transition(world, admin, c1, "normalization", "reopen", "sửa mã")
    assert downstream.status_code == 409
    assert downstream.json()["detail"]["code"] == "downstream_started"

    events = world["client"].get(
        f"/api/projects/{world['project'].id}/workflow/cases/{c1.id}/events",
        headers=world["headers"](admin),
    ).json()["data"]
    assert [(e["stage_key"], e["action"]) for e in reversed(events)] == [
        ("normalization", "start"), ("normalization", "complete"), ("handover", "start"),
    ]
    assert all(e["actor_user_id"] == admin.id for e in events)
    assert events[0]["created_at"].endswith("+00:00")


def test_admin_start_sets_assignee_and_reopen_keeps_it(world):
    _configure(world)
    c1 = world["cases"][0]
    admin = world["admin"]
    assert _transition(world, admin, c1, "normalization", "start").status_code == 200
    assert _transition(world, admin, c1, "normalization", "complete").status_code == 200
    assert _transition(world, admin, c1, "normalization", "reopen", "sửa mã").status_code == 200
    state = world["db"].query(CaseStageState).filter_by(case_id=c1.id, stage_key="normalization").one()
    world["db"].refresh(state)
    assert state.status == "in_progress"
    assert state.assigned_user_id == admin.id
    assert state.rework_count == 0


def test_stage_assignment_endpoint_is_gone(world):
    _configure(world)
    c1 = world["cases"][0]
    url = f"/api/projects/{world['project'].id}/workflow/cases/{c1.id}/stages/normalization/assignee"
    response = world["client"].put(url, json={"user_id": world["admin"].id}, headers=world["headers"](world["admin"]))
    assert response.status_code in (404, 405)


def test_my_work_is_empty_for_non_reviewers(world):
    _configure(world, enabled=ALL_STAGES)
    project_id = world["project"].id
    for user in (world["scanner"], world["admin"], world["outsider"]):
        data = world["client"].get(
            f"/api/projects/{project_id}/workflow/my-work", headers=world["headers"](user)
        ).json()["data"]
        assert data == []


def test_entry_stages_are_derived_from_submissions(world):
    db = world["db"]
    project, c1, c2 = world["project"], *world["cases"]
    report = ProjectReportUnit(project_id=project.id, case_id=c1.id, report_key="001/a", display_name="a")
    db.add(report)
    db.flush()
    document = AssignedDocument(
        original_filename="a.pdf", uuid_filename="a-uuid.pdf", template_id=project.template_id,
        status="pending",
    )
    db.add(document)
    db.flush()
    db.add(ProjectDocumentAsset(
        project_id=project.id, case_id=c1.id, report_unit_id=report.id,
        assigned_document_id=document.id, relative_path="001/a.pdf",
        normalized_relative_path="001/a.pdf", original_filename="a.pdf",
        storage_filename="a-uuid.pdf", content_sha256="0" * 64, byte_size=1, status="active",
    ))
    db.commit()

    _configure(world, enabled=["data_entry", "entry_qc"])

    def overview():
        data = world["client"].get(
            f"/api/projects/{project.id}/workflow/overview",
            headers=world["headers"](world["admin"]),
        ).json()["data"]
        return {s["key"]: s["counts"] for s in data["stages"] if s["enabled"]}

    assert overview()["data_entry"]["pending"] == 2

    submission = Submission(
        data_json="{}", template_id=project.template_id,
        assigned_document_id=document.id, status="pending_review",
    )
    db.add(submission)
    db.commit()
    counts = overview()
    assert counts["data_entry"]["done"] == 1 and counts["data_entry"]["pending"] == 1
    assert counts["entry_qc"]["in_progress"] == 1

    submission.status = "completed"
    db.commit()
    assert overview()["entry_qc"]["done"] == 1

    manual = _transition(world, world["admin"], c1, "data_entry", "start")
    assert manual.status_code == 409
    assert manual.json()["detail"]["code"] == "stage_derived"


def test_catalog_and_unknown_project(world):
    catalog = world["client"].get(
        "/api/workflow/stages", headers=world["headers"](world["outsider"])
    ).json()["data"]
    assert [s["key"] for s in catalog] == ALL_STAGES
    missing = world["client"].get(
        "/api/projects/9999/workflow", headers=world["headers"](world["admin"])
    )
    assert missing.status_code == 404


def test_entry_qc_api_validations(world):
    from server.models import ProjectReportUnit, ProjectDocumentAsset, Submission, AssignedDocument
    client, db = world["client"], world["db"]
    admin = world["admin"]
    scanner = world["scanner"]
    qc = world["qc"]
    project = world["project"]
    c1 = world["cases"][0]
    
    # Enable entry_qc and assign qc to it
    world["client"].put(
        f"/api/projects/{project.id}/workflow",
        json={"enabled_stages": ["data_entry", "entry_qc"]},
        headers=world["headers"](admin)
    )
    from server.models import ProjectMember
    db.add(ProjectMember(project_id=project.id, user_id=qc.id, member_role="reviewer", is_active=True))
    db.commit()
    
    # Not DONE -> 409
    res = client.post(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc/round1", headers=world["headers"](qc))
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "entry_qc_not_done"
    
    # Make entry_qc DONE but no fields
    # Create 1 report, 1 submission, completed
    report = ProjectReportUnit(project_id=project.id, case_id=c1.id, report_key="r1", display_name="R1")
    db.add(report)
    db.flush()
    a1 = AssignedDocument(original_filename="a", uuid_filename="u1")
    db.add(a1)
    db.flush()
    doc = ProjectDocumentAsset(project_id=project.id, case_id=c1.id, report_unit_id=report.id, assigned_document_id=a1.id, status="active", relative_path="a", normalized_relative_path="a", original_filename="a", storage_filename="a", byte_size=1, content_sha256="b")
    db.add(doc)
    db.flush()
    sub = Submission(assigned_document_id=a1.id, created_by_user_id=scanner.id, status="completed", data_json="{}")
    db.add(sub)
    db.flush()
    db.commit()
    
    res = client.post(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc/round1", headers=world["headers"](qc))
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "no_fields"
    
    # Self review -> scanner shouldn't be able to review
    world["client"].put(
        f"/api/projects/{project.id}/workflow",
        json={"enabled_stages": ["data_entry", "entry_qc"]},
        headers=world["headers"](admin)
    )
    db.add(ProjectMember(project_id=project.id, user_id=scanner.id, member_role="reviewer", is_active=True))
    db.commit()
    res = client.post(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc/round1", headers=world["headers"](scanner))
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "self_review"
    
    # 403 Un-authorized
    outsider = world["outsider"]
    res = client.post(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc/round1", headers=world["headers"](outsider))
    assert res.status_code == 403

def test_entry_qc_calculation_and_snapshot(world):
    from server.models import ProjectReportUnit, ProjectDocumentAsset, Submission, SubmissionQualityAssessment, ProjectPolicy, AssignedDocument
    from decimal import Decimal
    client, db = world["client"], world["db"]
    admin = world["admin"]
    qc = world["qc"]
    project = world["project"]
    c1 = world["cases"][0]
    scanner = world["scanner"]
    
    # Configure members
    world["client"].put(
        f"/api/projects/{project.id}/workflow",
        json={"enabled_stages": ["data_entry", "entry_qc"]},
        headers=world["headers"](admin)
    )
    from server.models import ProjectMember
    db.add(ProjectMember(project_id=project.id, user_id=qc.id, member_role="reviewer", is_active=True))
    db.commit()
    
    # Change threshold to 10%
    db.add(ProjectPolicy(project_id=project.id, error_threshold_percent=Decimal("10.00")))
    db.commit()
    
    # Create 2 reports. r1: 3/50, r2: 1/50 -> Total 4/100 = 4.00%
    r1 = ProjectReportUnit(project_id=project.id, case_id=c1.id, report_key="r1", display_name="R1")
    r2 = ProjectReportUnit(project_id=project.id, case_id=c1.id, report_key="r2", display_name="R2")
    db.add_all([r1, r2])
    db.flush()
    
    a1 = AssignedDocument(original_filename="a1", uuid_filename="u1")
    a2 = AssignedDocument(original_filename="a2", uuid_filename="u2")
    db.add_all([a1, a2])
    db.flush()
    
    d1 = ProjectDocumentAsset(project_id=project.id, case_id=c1.id, report_unit_id=r1.id, assigned_document_id=a1.id, status="active", relative_path="a1", normalized_relative_path="a1", original_filename="a1", storage_filename="a1", byte_size=1, content_sha256="b")
    d2 = ProjectDocumentAsset(project_id=project.id, case_id=c1.id, report_unit_id=r2.id, assigned_document_id=a2.id, status="active", relative_path="a2", normalized_relative_path="a2", original_filename="a2", storage_filename="a2", byte_size=1, content_sha256="b")
    db.add_all([d1, d2])
    db.flush()
    
    s1 = Submission(assigned_document_id=a1.id, created_by_user_id=scanner.id, status="completed", data_json="{}")
    s2 = Submission(assigned_document_id=a2.id, created_by_user_id=scanner.id, status="completed", data_json="{}")
    db.add_all([s1, s2])
    db.flush()
    
    sqa1 = SubmissionQualityAssessment(submission_id=s1.id, input_user_id=scanner.id, visible_field_count=50, changed_field_count=3, is_error_report=False, baseline_data_json="{}")
    sqa2 = SubmissionQualityAssessment(submission_id=s2.id, input_user_id=scanner.id, visible_field_count=50, changed_field_count=1, is_error_report=False, baseline_data_json="{}")
    db.add_all([sqa1, sqa2])
    db.commit()
    
    # Call GET
    res = client.get(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc", headers=world["headers"](admin))
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["live"]["rate_percent"] == 4.0
    assert data["live"]["would_pass"] is True
    
    # Finalize round 1
    res = client.post(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc/round1", headers=world["headers"](qc))
    assert res.status_code == 200
    r_data = res.json()["data"]
    assert r_data["passed"] is True
    assert r_data["rate_percent"] == 4.0
    assert r_data["threshold_percent"] == 10.0
    
    # Double Finalize -> 409
    res = client.post(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc/round1", headers=world["headers"](qc))
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "already_finalized"
    
    # Change threshold to 2% and check snapshot
    policy = db.query(ProjectPolicy).filter_by(project_id=project.id).first()
    policy.error_threshold_percent = Decimal("2.00")
    db.commit()
    
    res = client.get(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc", headers=world["headers"](admin))
    data = res.json()["data"]
    assert data["rounds"][0]["threshold_percent"] == 10.0  # Kept snapshot

def test_entry_qc_boundary(world):
    # 5/100 threshold 5 => NOT PASS
    from server.models import ProjectReportUnit, ProjectDocumentAsset, Submission, SubmissionQualityAssessment, AssignedDocument
    client, db = world["client"], world["db"]
    admin = world["admin"]
    qc = world["qc"]
    project = world["project"]
    c1 = world["cases"][0]
    scanner = world["scanner"]
    
    world["client"].put(
        f"/api/projects/{project.id}/workflow",
        json={"enabled_stages": ["data_entry", "entry_qc"]},
        headers=world["headers"](admin)
    )
    from server.models import ProjectMember
    db.add(ProjectMember(project_id=project.id, user_id=admin.id, member_role="reviewer", is_active=True))
    db.commit()
    
    r1 = ProjectReportUnit(project_id=project.id, case_id=c1.id, report_key="r1", display_name="R1")
    db.add(r1)
    db.flush()
    a1 = AssignedDocument(original_filename="a1", uuid_filename="u1")
    db.add(a1)
    db.flush()
    d1 = ProjectDocumentAsset(project_id=project.id, case_id=c1.id, report_unit_id=r1.id, assigned_document_id=a1.id, status="active", relative_path="a1", normalized_relative_path="a1", original_filename="a1", storage_filename="a1", byte_size=1, content_sha256="b")
    db.add(d1)
    db.flush()
    s1 = Submission(assigned_document_id=a1.id, created_by_user_id=scanner.id, status="completed", data_json="{}")
    db.add(s1)
    db.flush()
    # 5 errors in 100 fields
    sqa1 = SubmissionQualityAssessment(submission_id=s1.id, input_user_id=scanner.id, visible_field_count=100, changed_field_count=5, is_error_report=False, baseline_data_json="{}")
    db.add(sqa1)
    db.commit()
    
    res = client.post(f"/api/projects/{project.id}/workflow/cases/{c1.id}/entry-qc/round1", headers=world["headers"](admin))
    assert res.status_code == 200
    assert res.json()["data"]["passed"] is False  # rate=5, threshold=5 -> rate < threshold is False
    
    # 499 / 10000 -> 4.99 -> PASS
    c2 = world["cases"][1]
    r2 = ProjectReportUnit(project_id=project.id, case_id=c2.id, report_key="r2", display_name="R2")
    db.add(r2)
    db.flush()
    a2 = AssignedDocument(original_filename="a2", uuid_filename="u2")
    db.add(a2)
    db.flush()
    d2 = ProjectDocumentAsset(project_id=project.id, case_id=c2.id, report_unit_id=r2.id, assigned_document_id=a2.id, status="active", relative_path="a2", normalized_relative_path="a2", original_filename="a2", storage_filename="a2", byte_size=1, content_sha256="b")
    db.add(d2)
    db.flush()
    s2 = Submission(assigned_document_id=a2.id, created_by_user_id=scanner.id, status="completed", data_json="{}")
    db.add(s2)
    db.flush()
    sqa2 = SubmissionQualityAssessment(submission_id=s2.id, input_user_id=scanner.id, visible_field_count=10000, changed_field_count=499, is_error_report=False, baseline_data_json="{}")
    db.add(sqa2)
    db.commit()
    res = client.post(f"/api/projects/{project.id}/workflow/cases/{c2.id}/entry-qc/round1", headers=world["headers"](admin))
    assert res.status_code == 200
    assert res.json()["data"]["passed"] is True


