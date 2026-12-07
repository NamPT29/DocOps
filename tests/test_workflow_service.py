from datetime import timedelta

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from server.database import Base, get_db, get_utc_now
from server.models import (
    AssignedDocument,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectMember,
    ProjectReportUnit,
    ProjectStage,
    ProjectStageState,
    Submission,
    Template,
    User,
    UserLoginSession,
)
from server.routers import workflow
from server.routers.auth import ALGORITHM, SECRET_KEY
# Quy trình thật 4 bước (T8): Nhập liệu, Check nhập tính từ dữ liệu; Chuẩn hóa, Bàn giao chỉ Admin chuyển tay.
ALL_STAGES = ["data_entry", "entry_qc", "normalization", "handover"]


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
    # XH8 (D5): Chuẩn hóa, Bàn giao theo cả dự án; ``case`` giữ cho chữ ký cũ, không dùng.
    return world["client"].post(
        f"/api/projects/{world['project'].id}/workflow/stages/{stage}/transition",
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
    assert _configure(world, enabled=["nope"]).status_code == 400
    # XH7a: Nhập liệu, Check nhập liệu bắt buộc: bỏ ra khỏi yêu cầu vẫn được lưu là đang bật.
    forced = _configure(world, enabled=[])
    assert forced.status_code == 200
    forced_stages = {s["key"]: s for s in forced.json()["data"]["stages"]}
    assert [key for key, s in forced_stages.items() if s["enabled"]] == ["data_entry", "entry_qc"]
    assert [key for key, s in forced_stages.items() if s["mandatory"]] == ["data_entry", "entry_qc"]
    rows = {row.stage_key: row.is_enabled for row in world["db"].query(ProjectStage).filter_by(
        project_id=world["project"].id)}
    assert rows == {"data_entry": True, "entry_qc": True, "normalization": False, "handover": False}
    assert _configure(world, enabled=["entry_qc"]).status_code == 200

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
    """JS cũ còn gửi "members": máy chủ bỏ qua (T8); bảng thành viên bước đã xóa (X2)."""
    from server.database import Base
    from sqlalchemy import inspect
    response = world["client"].put(
        f"/api/projects/{world['project'].id}/workflow",
        json={"enabled_stages": ["normalization", "handover"],
              "members": {"handover": [world["admin"].id]}},
        headers=world["headers"](world["admin"]),
    )
    assert response.status_code == 200
    assert "project_stage_members" not in Base.metadata.tables
    assert "project_stage_members" not in inspect(world["db"].get_bind()).get_table_names()


@pytest.fixture()
def entry_cleared(monkeypatch):
    """XH7a: Nhập liệu, Check nhập luôn bật; các test chuyển bước thủ công giả lập dự án đã qua hai bước đó
    (cổng Check nhập theo bộ của dự án kiểm riêng ở tests/test_project_stages.py)."""
    from server.services import workflow_service as service

    monkeypatch.setattr(service, "check_project_entry_qc_gate",
                        lambda *_args: {"blocked": False, "code": None, "message": None})


def test_manual_stages_cycle_is_admin_only_and_audited(world, entry_cleared):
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

    # XH8: nhật ký bước theo dự án (GET /workflow/stages, chỉ Admin).
    assert world["client"].get(f"/api/projects/{world['project'].id}/workflow/stages",
                               headers=world["headers"](staff)).status_code == 403
    events = world["client"].get(
        f"/api/projects/{world['project'].id}/workflow/stages",
        headers=world["headers"](admin),
    ).json()["data"]["events"]
    assert [(e["stage_key"], e["action"]) for e in reversed(events)] == [
        ("normalization", "start"), ("normalization", "complete"), ("handover", "start"),
    ]
    assert all(e["actor_user_id"] == admin.id for e in events)
    assert events[0]["created_at"].endswith("+00:00")


def test_admin_start_sets_assignee_and_reopen_keeps_it(world, entry_cleared):
    _configure(world)
    c1 = world["cases"][0]
    admin = world["admin"]
    assert _transition(world, admin, c1, "normalization", "start").status_code == 200
    assert _transition(world, admin, c1, "normalization", "complete").status_code == 200
    assert _transition(world, admin, c1, "normalization", "reopen", "sửa mã").status_code == 200
    state = world["db"].query(ProjectStageState).filter_by(
        project_id=world["project"].id, stage_key="normalization").one()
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
