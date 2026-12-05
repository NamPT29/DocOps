"""Lát T1 (thu hẹp phạm vi 04/12/2026): quy trình chỉ còn Nhập liệu, Check nhập liệu, Chuẩn hóa, Bàn giao.

Kiểm bộ bước thật (bộ bước thử stage_catalog_fixture đã xóa ở T8) và migration 0021
xóa dữ liệu ba bước Chỉnh lý, Scan, Check scan cùng các bảng gói scan, sổ giao nhận hồ sơ giấy.
"""
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text

from server.database import Base
from server.migration_runner import HEAD_REVISION, current_database_revision
from server.services import workflow_engine as engine
from server.services import workflow_service

ROOT = Path(__file__).resolve().parents[1]
KEPT = ("data_entry", "entry_qc", "normalization", "handover")
REMOVED = ("arrangement", "scan", "scan_qc")
DROPPED_TABLES = {"case_scan_packages", "case_scan_files", "case_paper_handoffs"}


def test_pipeline_has_only_the_four_kept_stages():
    assert engine.STAGE_KEYS == KEPT
    assert [stage["key"] for stage in workflow_service.stage_catalog()] == list(KEPT)
    for key in REMOVED:
        with pytest.raises(engine.WorkflowError) as unknown:
            engine.get_stage(key)
        assert unknown.value.code == "unknown_stage"
    # Nhập liệu là bước đầu: không có bước liền trước, hồ sơ vào quy trình bằng cách tải PDF.
    assert engine.previous_enabled("data_entry", list(KEPT)) is None
    assert engine.is_available("data_entry", {}, list(KEPT))


def test_configuring_a_removed_stage_is_refused():
    for key in REMOVED:
        with pytest.raises(HTTPException) as refused:
            workflow_service._validate_enabled([key, "data_entry"])
        assert refused.value.status_code == 400
        assert refused.value.detail["code"] == "unknown_stage"


def test_models_no_longer_define_the_dropped_tables():
    assert not DROPPED_TABLES & set(Base.metadata.tables)


def _insert(connection, sql):
    connection.execute(text(sql))


def test_migration_0021_deletes_removed_stage_data_and_drops_scan_tables():
    pytest.importorskip("alembic")
    from alembic import command

    from server.migration_runner import _alembic_config

    source = (ROOT / "migrations" / "versions" / "0021_remove_scan_stages.py").read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source
    # 0021 không còn là head (0022 bỏ chuẩn xuất khối Đảng); vẫn phải nằm trên đường nâng tới head.
    assert HEAD_REVISION != "0021_remove_scan_stages"

    engine_ = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine_.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=ON"))
        config.attributes["connection"] = connection
        command.upgrade(config, "0020_arrangement_box_year")
        _insert(connection, "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
                            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)")
        _insert(connection, "INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')")
        _insert(connection, "INSERT INTO projects (id, name, root_folder_name, template_id, template_name_snapshot, "
                            "template_filename_snapshot, case_level, report_mode, status, created_by_user_id, "
                            "created_at, updated_at) VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 2, 'pdf', 'new', 1, "
                            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
        _insert(connection, "INSERT INTO project_cases (id, project_id, case_key, display_name, created_at, updated_at) "
                            "VALUES (1, 1, '2020/001', 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
        for position, key in enumerate(REMOVED + KEPT):
            _insert(connection, "INSERT INTO project_stages (project_id, stage_key, position, is_enabled, created_at, "
                                f"updated_at) VALUES (1, '{key}', {position}, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
            _insert(connection, "INSERT INTO project_stage_members (project_id, user_id, stage_key, is_active, "
                                f"created_at, updated_at) VALUES (1, 1, '{key}', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
            _insert(connection, "INSERT INTO case_stage_states (project_id, case_id, stage_key, status, rework_count, "
                                f"created_at, updated_at) VALUES (1, 1, '{key}', 'done', 0, CURRENT_TIMESTAMP, "
                                "CURRENT_TIMESTAMP)")
            _insert(connection, "INSERT INTO case_stage_events (project_id, case_id, stage_key, action, to_status, "
                                f"created_at) VALUES (1, 1, '{key}', 'complete', 'done', CURRENT_TIMESTAMP)")
        _insert(connection, "INSERT INTO case_scan_packages (id, case_id, version, submitted_by_user_id, "
                            "scan_user_name_level, source_path, status, started_at) "
                            "VALUES (1, 1, 1, 1, 1, 'x', 'done', CURRENT_TIMESTAMP)")
        _insert(connection, "INSERT INTO case_scan_files (package_id, relative_path) VALUES (1, 'a.pdf')")
        _insert(connection, "INSERT INTO case_paper_handoffs (project_id, case_id, milestone, happened_at, handed_by, "
                            "received_by, recorded_by_user_id) VALUES (1, 1, 'to_scan', CURRENT_TIMESTAMP, 'A', 'B', 1)")

        command.upgrade(config, "0021_remove_scan_stages")
        assert current_database_revision(connection) == "0021_remove_scan_stages"
        tables = set(inspect(connection).get_table_names())
        assert not DROPPED_TABLES & tables
        for table in ("project_stages", "project_stage_members", "case_stage_states", "case_stage_events"):
            keys = {row[0] for row in connection.execute(text(f"SELECT stage_key FROM {table}"))}
            assert keys == set(KEPT), table
        assert {"arrangement_dossiers", "arrangement_imports", "project_cases"} <= tables, "mục lục và hộp vẫn giữ"
        assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []

        # Xuống: ba bảng được tạo lại, rỗng (dữ liệu đã xóa không lấy lại được); lên lại vẫn chạy.
        command.downgrade(config, "0020_arrangement_box_year")
        tables = set(inspect(connection).get_table_names())
        assert DROPPED_TABLES <= tables
        assert {column["name"] for column in inspect(connection).get_columns("case_scan_packages")} >= {
            "match_status", "match_summary",
        }
        for table in DROPPED_TABLES:
            assert connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() == 0
        command.upgrade(config, "head")
        assert current_database_revision(connection) == HEAD_REVISION
        assert not DROPPED_TABLES & set(inspect(connection).get_table_names())
