"""XH8 (D5): Chuẩn hóa và Bàn giao làm theo cả dự án.

Người dùng chốt 07/12/2026: Admin chỉ chạy Chuẩn hóa khi mọi bộ hồ sơ của dự án đã qua Check nhập (đạt, hoặc không đạt
đã được người nhập xác nhận; bộ chỉ có bìa là bộ chưa xong, D12); Chuẩn hóa xong mới Bàn giao; bỏ Chuẩn hóa/Bàn giao
theo từng hộp. Trạng thái theo hộp cũ chuyển sang theo dự án theo cách "tính từ các hộp".
"""

from datetime import datetime
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text

from server.models import CaseStageState, DossierEntryQcResult, ProjectStage, ProjectStageEvent, ProjectStageState
from server.services import workflow_service
from server.services.project_workspace_service import sync_project_assets_to_documents
from tests.test_dossier_entry_qc import BOX4, D07, D08, _actor, _add_pdf, _finalize, _submit, w  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def _move(db, w, stage, action, reason=None, user=None):
    return workflow_service.transition_project_stage(
        db, project_id=w["project"].id, stage_key=stage, action=action, actor=_actor(user or w["admin"]),
        reason=reason)


def _error(call):
    with pytest.raises(HTTPException) as caught:
        call()
    detail = caught.value.detail
    return caught.value.status_code, (detail.get("code") if isinstance(detail, dict) else detail), detail


def _stages(db, w):
    return {item["key"]: item for item in workflow_service.get_project_stages(db, project_id=w["project"].id)["stages"]}


def _pass_all(db, w):
    for name in ("a", "b", "c", "d"):
        _submit(db, w, name, total=10, errors=0)
    _finalize(db, w, D07, w["kiem"])
    _finalize(db, w, D08, w["kiem"])
    _finalize(db, w, BOX4, w["kiem"], box="box4")


def test_normalization_waits_for_every_dossier_of_the_project(db, w):
    status, code, detail = _error(lambda: _move(db, w, "normalization", "start"))
    assert (status, code) == (409, "entry_qc_not_finalized")
    assert "Còn 3/3 bộ hồ sơ của dự án chưa chốt" in detail["message"]
    stages = _stages(db, w)
    assert (stages["normalization"]["actions"], stages["normalization"]["blocked_code"]) == ([], "entry_qc_not_finalized")
    assert stages["handover"]["blocked_message"] == "Bước Chuẩn hóa chưa hoàn tất."

    for name in ("a", "b", "c", "d"):
        _submit(db, w, name, total=10, errors=0)
    _finalize(db, w, D07, w["kiem"])
    _finalize(db, w, D08, w["kiem"])
    # Hộp 3 xong hết nhưng hộp 4 chưa: dự án chưa Chuẩn hóa được (D5: theo cả dự án, không theo hộp).
    status, code, detail = _error(lambda: _move(db, w, "normalization", "start"))
    assert code == "entry_qc_not_finalized" and "1/3" in detail["message"] and "Hộp 4" in detail["message"]
    _finalize(db, w, BOX4, w["kiem"], box="box4")
    assert _stages(db, w)["normalization"]["actions"] == ["start"]
    assert _move(db, w, "normalization", "start")["statuses"] == {"normalization": "in_progress"}


def test_failed_dossier_must_be_acknowledged_first(db, w):
    for name in ("a", "b", "d"):
        _submit(db, w, name, total=10, errors=0)
    _submit(db, w, "c", total=10, errors=5)
    for key, box in ((D07, "box3"), (D08, "box3"), (BOX4, "box4")):
        _finalize(db, w, key, w["kiem"], box=box)
    status, code, detail = _error(lambda: _move(db, w, "normalization", "start"))
    assert (status, code) == (409, "entry_qc_failed") and "Hồ sơ 0008" in detail["message"]
    row = db.query(DossierEntryQcResult).filter_by(folder_key=D08).one()
    row.acknowledged_at, row.acknowledged_by_user_id = datetime(2026, 12, 7), w["nhap"].id
    db.commit()
    assert _move(db, w, "normalization", "start")["statuses"]["normalization"] == "in_progress"


def test_cover_only_dossier_blocks_as_data_error(db, w):
    _pass_all(db, w)
    _add_pdf(db, w["project"], w["box3"], "2020/003/0009/bia.pdf")
    sync_project_assets_to_documents(db, project_id=w["project"].id)
    db.commit()
    _status, code, detail = _error(lambda: _move(db, w, "normalization", "start"))
    assert code == "entry_qc_not_finalized" and "chỉ có file bìa" in detail["message"]


def test_full_cycle_is_admin_only_audited_and_shared_by_every_box(db, w):
    _pass_all(db, w)
    assert _error(lambda: _move(db, w, "normalization", "start", user=w["kiem"]))[0] == 403
    assert _error(lambda: _move(db, w, "handover", "start"))[1] == "stage_blocked"
    _move(db, w, "normalization", "start")
    assert _stages(db, w)["normalization"]["actions"] == ["complete"]
    _move(db, w, "normalization", "complete")
    assert _stages(db, w)["normalization"]["actions"] == ["reopen"]
    _move(db, w, "handover", "start")
    assert _stages(db, w)["normalization"]["actions"] == [], "Bàn giao đã bắt đầu: không mở lại Chuẩn hóa"
    assert _error(lambda: _move(db, w, "normalization", "reopen", "sửa mã"))[1] == "downstream_started"
    _move(db, w, "handover", "complete")
    assert _error(lambda: _move(db, w, "handover", "reopen"))[:2] == (400, "reason_required")
    _move(db, w, "handover", "reopen", "  thiếu biên bản ")

    states = {row.stage_key: row for row in db.query(ProjectStageState).filter_by(project_id=w["project"].id)}
    assert (states["normalization"].status, states["handover"].status) == ("done", "in_progress")
    assert states["normalization"].assigned_user_id == w["admin"].id
    assert states["normalization"].started_at is not None and states["normalization"].completed_at is not None
    events = db.query(ProjectStageEvent).filter_by(project_id=w["project"].id).order_by(ProjectStageEvent.id).all()
    assert [(e.stage_key, e.action, e.from_status, e.to_status) for e in events] == [
        ("normalization", "start", "pending", "in_progress"),
        ("normalization", "complete", "in_progress", "done"),
        ("handover", "start", "pending", "in_progress"),
        ("handover", "complete", "in_progress", "done"),
        ("handover", "reopen", "done", "in_progress"),
    ]
    assert events[-1].reason == "thiếu biên bản" and all(e.actor_user_id == w["admin"].id for e in events)
    assert db.query(CaseStageState).count() == 0, "không ghi trạng thái theo hộp nữa"
    api_events = workflow_service.get_project_stages(db, project_id=w["project"].id)["events"]
    assert api_events[0]["action"] == "reopen" and api_events[0]["created_at"].endswith("+00:00")

    # Mọi hộp mang trạng thái của dự án (bảng tiến độ, thống kê đọc ma trận theo hộp).
    enabled, cases, matrix = workflow_service.case_status_matrix(db, project_id=w["project"].id)
    assert {matrix[case.id]["normalization"]["status"] for case in cases} == {"done"}
    assert {matrix[case.id]["handover"]["status"] for case in cases} == {"in_progress"}


def test_old_box_transition_is_refused_and_old_box_states_are_ignored(db, w):
    db.add(CaseStageState(project_id=w["project"].id, case_id=w["box3"].id, stage_key="normalization", status="done"))
    db.commit()
    _enabled, cases, matrix = workflow_service.case_status_matrix(db, project_id=w["project"].id)
    assert {matrix[case.id]["normalization"]["status"] for case in cases} == {"pending"}
    status, code, detail = _error(lambda: workflow_service.transition_case_stage(
        db, project_id=w["project"].id, case_id=w["box3"].id, stage_key="normalization", action="start",
        actor=_actor(w["admin"])))
    assert (status, code) == (409, "project_level_stage") and "cả dự án" in detail["message"]


def test_disabled_and_derived_stages(db, w):
    _pass_all(db, w)
    db.query(ProjectStage).filter_by(project_id=w["project"].id, stage_key="handover").one().is_enabled = False
    db.commit()
    assert _stages(db, w)["handover"]["enabled"] is False
    assert _error(lambda: _move(db, w, "handover", "start"))[1] == "stage_disabled"
    assert _error(lambda: _move(db, w, "entry_qc", "start"))[1] == "stage_derived"
    assert _error(lambda: _move(db, w, "nope", "start"))[:2] == (400, "unknown_stage")
    config = {s["key"]: s for s in workflow_service.get_workflow_config(db, project_id=w["project"].id)["stages"]}
    assert [key for key, s in config.items() if s["project_level"]] == ["normalization", "handover"]


# --- migration 0026: trạng thái theo hộp cũ -> theo dự án ("tính từ các hộp") -------------------------------------


def _fill(connection, table, values):
    """Thêm một dòng, tự điền các cột bắt buộc còn thiếu (đủ cho test chuyển dữ liệu)."""
    row = dict(values)
    for column in inspect(connection).get_columns(table):
        name = column["name"]
        if name in row or column["nullable"] or column.get("default") is not None or name == "id":
            continue
        kind = str(column["type"]).upper()
        row[name] = (datetime(2026, 12, 1) if "DATE" in kind or "TIME" in kind
                     else 1 if "INT" in kind or "BOOL" in kind else f"{table}-{name}")
    row = {name: (value.isoformat(sep=" ") if isinstance(value, datetime) else value) for name, value in row.items()}
    names = ", ".join(row)
    connection.execute(text(f"INSERT INTO {table} ({names}) VALUES ({', '.join(':' + n for n in row)})"), row)


def test_migration_converts_box_states_to_project_states():
    pytest.importorskip("alembic")
    from alembic import command

    from server.migration_runner import _alembic_config

    source = (ROOT / "migrations" / "versions" / "0026_project_stage_states.py").read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source
    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0025_dossier_assignments")
        _fill(connection, "users", {"id": 1, "username": "admin", "role": "admin"})
        _fill(connection, "templates", {"id": 1})
        for project_id in (1, 2, 3, 4):
            _fill(connection, "projects", {"id": project_id, "template_id": 1, "created_by_user_id": 1,
                                           "report_mode": "pdf", "status": "ready"})
        case_id = 0
        for project_id, count in ((1, 2), (2, 2), (3, 1), (4, 1)):
            for _ in range(count):
                case_id += 1
                _fill(connection, "project_cases", {"id": case_id, "project_id": project_id, "case_key": f"k{case_id}"})

        def state(project_id, case, stage, status, started=None, completed=None):
            _fill(connection, "case_stage_states", {"project_id": project_id, "case_id": case, "stage_key": stage,
                                                    "status": status, "rework_count": 0, "started_at": started,
                                                    "completed_at": completed})

        # Dự án 1: hai hộp đều xong Chuẩn hóa; Bàn giao: một hộp đang làm.
        state(1, 1, "normalization", "done", datetime(2026, 11, 2), datetime(2026, 11, 5))
        state(1, 2, "normalization", "done", datetime(2026, 11, 1), datetime(2026, 11, 9))
        state(1, 1, "handover", "in_progress", datetime(2026, 11, 10))
        # Dự án 2: một hộp xong, hộp kia chưa có dòng -> đang làm.
        state(2, 3, "normalization", "done", datetime(2026, 11, 3), datetime(2026, 11, 4))
        # Dự án 3: dòng chờ -> không ghi (Chờ). Dự án 4: không có dòng.
        state(3, 5, "normalization", "pending")

        command.upgrade(config, "0026_project_stage_states")
        rows = connection.execute(text(
            "SELECT project_id, stage_key, status, started_at, completed_at, rework_count "
            "FROM project_stage_states ORDER BY project_id, stage_key")).fetchall()
        as_text = [(p, s, st, str(a)[:10] if a else None, str(c)[:10] if c else None, r) for p, s, st, a, c, r in rows]
        assert as_text == [
            (1, "handover", "in_progress", "2026-11-10", None, 0),
            (1, "normalization", "done", "2026-11-01", "2026-11-09", 0),
            (2, "normalization", "in_progress", "2026-11-03", None, 0),
        ]
        assert connection.execute(text("SELECT COUNT(*) FROM case_stage_states")).scalar_one() == 5, "giữ để xem lại"
        command.downgrade(config, "0025_dossier_assignments")
        assert not {"project_stage_states", "project_stage_events"} & set(inspect(connection).get_table_names())
