from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest
from sqlalchemy import create_engine, inspect, text

from migrations.schema_0001 import SCHEMA, SCHEMA_SHA256, build_metadata
from scripts.generate_migration_schema_snapshot import build_snapshot
from server.migration_runner import (
    HEAD_REVISION,
    current_database_revision,
    migration_state,
    upgrade_database,
    validate_existing_database,
)


ROOT = Path(__file__).resolve().parents[1]


def _removed_baseline_tables() -> set[str]:
    """Baseline (0001) tables a later revision dropped (0024, lát X2); 0001 itself stays frozen."""
    path = ROOT / "migrations" / "versions" / "0024_remove_unused_tables.py"
    spec = importlib.util.spec_from_file_location("_docops_test_0024", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(module.BASELINE_TABLES)


def test_frozen_baseline_snapshot_is_reproducible():
    canonical = json.dumps(SCHEMA, ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == SCHEMA_SHA256

    # Models still describe every baseline table, except those a later revision dropped.
    removed = _removed_baseline_tables()
    assert removed == {"notifications", "notification_recipients", "server_folder_import_jobs",
                       "server_folder_import_reviewers", "tasks", "user_capabilities"}
    assert removed <= {table["name"] for table in SCHEMA["tables"]}
    expected = {"tables": [table for table in SCHEMA["tables"] if table["name"] not in removed]}
    assert build_snapshot() == expected


def test_server_import_path_contains_no_schema_mutation():
    source = (ROOT / "server" / "main.py").read_text(encoding="utf-8")

    forbidden = (
        "metadata.create_all",
        "ensure_submission_view_schema(",
        "ensure_user_profile_schema(",
        "ensure_auth_session_schema(",
        "ensure_submission_metadata_schema(",
        "ensure_project_status_schema(",
        "ensure_submission_status_schema(",
        "ensure_performance_indexes(",
        "backfill_submission_metadata(",
    )
    assert all(item not in source for item in forbidden)


def test_existing_schema_requires_explicit_adoption():
    pytest.importorskip("alembic")
    engine = create_engine("sqlite+pysqlite:///:memory:")
    build_metadata().create_all(engine)

    with pytest.raises(RuntimeError, match="--adopt-existing"):
        upgrade_database(engine, base_dir=ROOT)

    result = upgrade_database(engine, base_dir=ROOT, adopt_existing=True)

    assert result.adopted_existing is True
    assert result.current == HEAD_REVISION
    assert migration_state(engine).ready is True
    with engine.connect() as connection:
        assert current_database_revision(connection) == HEAD_REVISION


def test_fresh_database_upgrades_to_versioned_baseline():
    pytest.importorskip("alembic")
    engine = create_engine("sqlite+pysqlite:///:memory:")

    result = upgrade_database(engine, base_dir=ROOT)

    assert result.previous is None
    assert result.adopted_existing is False
    assert result.current == HEAD_REVISION
    with engine.connect() as connection:
        # Head lacks only the baseline tables 0024 dropped; everything else still matches 0001.
        assert sorted(validate_existing_database(connection)) == sorted(
            f"missing table: {name}" for name in _removed_baseline_tables()
        )
    assert "submissions" in inspect(engine).get_table_names()


def test_validation_rejects_incomplete_existing_schema():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY)")

    with engine.connect() as connection:
        differences = validate_existing_database(connection)

    assert "missing column: users.username" in differences
    assert "missing table: submissions" in differences


def test_validation_rejects_missing_constraints_and_wrong_index_shape():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    build_metadata().create_all(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP INDEX ix_submissions_template_id")
        connection.exec_driver_sql(
            "CREATE INDEX ix_submissions_template_id "
            "ON submissions (created_at)"
        )
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.exec_driver_sql(
            "ALTER TABLE user_login_sessions "
            "RENAME TO original_user_login_sessions"
        )
        connection.exec_driver_sql(
            "CREATE TABLE user_login_sessions AS "
            "SELECT * FROM original_user_login_sessions WHERE 0"
        )

    with engine.connect() as connection:
        differences = validate_existing_database(connection)

    assert "index mismatch: submissions.ix_submissions_template_id" in differences
    assert any(
        item.startswith("missing unique constraint: user_login_sessions(")
        for item in differences
    )
    assert any(
        item.startswith("missing foreign key: user_login_sessions.user_id")
        for item in differences
    )


def test_baseline_revision_upgrade_and_downgrade_without_importing_models(
    monkeypatch,
):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    connection = engine.connect()
    fake_op = SimpleNamespace(get_bind=lambda: connection)
    monkeypatch.setitem(sys.modules, "alembic", SimpleNamespace(op=fake_op))
    revision_path = (
        ROOT
        / "migrations"
        / "versions"
        / "0001_current_schema_baseline.py"
    )
    spec = importlib.util.spec_from_file_location(
        "migration_0001_test",
        revision_path,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    module.upgrade()
    assert "submissions" in inspect(connection).get_table_names()
    module.downgrade()
    assert inspect(connection).get_table_names() == []
    connection.close()


def test_second_revision_adds_and_removes_confirmation_foreign_key(monkeypatch):
    calls = []

    class FakeBatchOperation:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def create_foreign_key(self, *args):
            calls.append(("create", args))

        def drop_constraint(self, *args, **kwargs):
            calls.append(("drop", args, kwargs))

    fake_op = SimpleNamespace(
        batch_alter_table=lambda table_name: (
            calls.append(("table", table_name)) or FakeBatchOperation()
        )
    )
    monkeypatch.setitem(sys.modules, "alembic", SimpleNamespace(op=fake_op))
    revision_path = (
        ROOT
        / "migrations"
        / "versions"
        / "0002_review_confirmation_fk.py"
    )
    spec = importlib.util.spec_from_file_location(
        "migration_0002_test",
        revision_path,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    assert module.down_revision == "0001_current_schema"
    module.upgrade()
    module.downgrade()

    assert calls == [
        ("table", "submission_review_histories"),
        (
            "create",
            (
                module.CONSTRAINT_NAME,
                "users",
                ["confirmed_by_user_id"],
                ["id"],
            ),
        ),
        ("table", "submission_review_histories"),
        (
            "drop",
            (module.CONSTRAINT_NAME,),
            {"type_": "foreignkey"},
        ),
    ]


def _load_metadata_backfill_revision(monkeypatch, connection):
    fake_op = SimpleNamespace(get_bind=lambda: connection)
    monkeypatch.setitem(sys.modules, "alembic", SimpleNamespace(op=fake_op))
    revision_path = (
        ROOT
        / "migrations"
        / "versions"
        / "0003_backfill_submission_metadata.py"
    )
    spec = importlib.util.spec_from_file_location(
        "migration_0003_test",
        revision_path,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_metadata_backfill_revision_is_frozen_and_versioned():
    source = (
        ROOT
        / "migrations"
        / "versions"
        / "0003_backfill_submission_metadata.py"
    ).read_text(encoding="utf-8")

    assert 'revision = "0003_submission_metadata"' in source
    assert 'down_revision = "0002_review_confirmation_fk"' in source
    assert "from server" not in source
    assert "import server" not in source


def test_metadata_backfill_revision_preserves_values_and_is_idempotent(
    monkeypatch,
):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE assigned_documents (
                id INTEGER PRIMARY KEY,
                original_filename VARCHAR(255),
                uuid_filename VARCHAR(255),
                assigned_to_user_id INTEGER,
                created_at DATETIME
            )
        """))
        connection.execute(text("""
            CREATE TABLE assigned_document_folders (
                id INTEGER PRIMARY KEY,
                document_id INTEGER,
                folder_group VARCHAR(1024)
            )
        """))
        connection.execute(text("""
            CREATE TABLE submissions (
                id INTEGER PRIMARY KEY,
                data_json TEXT NOT NULL,
                created_by_user_id INTEGER,
                status VARCHAR(50),
                assigned_document_id INTEGER,
                folder_path VARCHAR(1024),
                folder_path_key VARCHAR(64)
            )
        """))
        connection.execute(text("""
            INSERT INTO assigned_documents VALUES
              (10, 'same.pdf', 'old-uuid.pdf', 7, '2026-08-13 01:00:00'),
              (11, 'same.pdf', 'new-uuid.pdf', 7, '2026-08-14 01:00:00')
        """))
        connection.execute(text("""
            INSERT INTO assigned_document_folders VALUES
              (20, 10, 'old\\folder'),
              (21, 11, '/new/folder/')
        """))
        original_json = {
            1: '{  "col_8": "uuid", "_pdf_uuid": "dir/new-uuid.pdf"  }',
            2: '{"col_8":"filename","_pdf_filename":"same.pdf"}',
            3: json.dumps({
                "col_8": "fallback",
                "_folder_path": "\\fallback\\path\\",
            }),
            4: '{"col_8":"already indexed"}',
        }
        for submission_id, data_json in original_json.items():
            connection.execute(text("""
                INSERT INTO submissions VALUES (
                    :id, :data_json, 7, :status, :document_id,
                    :folder_path, :folder_path_key
                )
            """), {
                "id": submission_id,
                "data_json": data_json,
                "status": "completed" if submission_id == 4 else "draft",
                "document_id": 99 if submission_id == 4 else None,
                "folder_path": "kept" if submission_id == 4 else None,
                "folder_path_key": "already-set" if submission_id == 4 else None,
            })

        module = _load_metadata_backfill_revision(monkeypatch, connection)
        assert module.down_revision == "0002_review_confirmation_fk"
        assert module._backfill(connection, batch_size=1) == 3
        assert module._backfill(connection, batch_size=1) == 0

        rows = connection.execute(text("""
            SELECT id, data_json, status, assigned_document_id,
                   folder_path, folder_path_key
            FROM submissions ORDER BY id
        """)).mappings().all()

    assert {row["id"]: row["data_json"] for row in rows} == original_json
    assert rows[0]["assigned_document_id"] == 11
    assert rows[0]["folder_path"] == "new/folder"
    assert rows[0]["folder_path_key"] == module._folder_path_key("new/folder")
    assert rows[1]["assigned_document_id"] == 11
    assert rows[2]["assigned_document_id"] is None
    assert rows[2]["folder_path"] == "fallback/path"
    assert rows[2]["folder_path_key"] == module._folder_path_key("fallback/path")
    assert rows[3]["status"] == "completed"
    assert rows[3]["assigned_document_id"] == 99
    assert rows[3]["folder_path_key"] == "already-set"


def _load_legacy_workflow_revision(monkeypatch, connection):
    fake_op = SimpleNamespace(get_bind=lambda: connection)
    monkeypatch.setitem(sys.modules, "alembic", SimpleNamespace(op=fake_op))
    revision_path = (
        ROOT
        / "migrations"
        / "versions"
        / "0004_normalize_legacy_workflow.py"
    )
    spec = importlib.util.spec_from_file_location(
        "migration_0004_test",
        revision_path,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_legacy_workflow_revision_is_frozen_and_versioned(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.connect() as connection:
        module = _load_legacy_workflow_revision(monkeypatch, connection)

    assert module.revision == "0004_normalize_legacy_workflow"
    assert module.down_revision == "0003_submission_metadata"
    source = (
        ROOT
        / "migrations"
        / "versions"
        / "0004_normalize_legacy_workflow.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source
    assert "import server" not in source


def test_legacy_workflow_revision_normalizes_values_idempotently(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username VARCHAR(255) NOT NULL,
                full_name VARCHAR(255),
                max_concurrent_sessions INTEGER
            )
        """))
        connection.execute(text("""
            CREATE TABLE projects (
                id INTEGER PRIMARY KEY,
                status VARCHAR(32)
            )
        """))
        connection.execute(text("""
            CREATE TABLE submissions (
                id INTEGER PRIMARY KEY,
                status VARCHAR(50)
            )
        """))
        connection.execute(text("""
            CREATE TABLE submission_review_histories (
                id INTEGER PRIMARY KEY,
                submission_id INTEGER NOT NULL,
                event_type VARCHAR(32) NOT NULL
            )
        """))
        connection.execute(text("""
            INSERT INTO users VALUES
              (1, 'legacy-user', NULL, 0),
              (2, 'valid-user', 'Valid User', 3)
        """))
        connection.execute(text("""
            INSERT INTO projects VALUES
              (1, 'configuring'),
              (2, 'importing'),
              (3, 'ready'),
              (4, 'unknown'),
              (5, 'completed')
        """))
        connection.execute(text("""
            INSERT INTO submissions VALUES
              (1, 'rejected'),
              (2, 'approved'),
              (3, 'approved'),
              (4, 'draft')
        """))
        connection.execute(text("""
            INSERT INTO submission_review_histories VALUES
              (1, 3, 'input_corrected')
        """))

        module = _load_legacy_workflow_revision(monkeypatch, connection)
        module._normalize_legacy_values(connection)
        module._normalize_legacy_values(connection)

        users = connection.execute(text(
            "SELECT id, full_name, max_concurrent_sessions FROM users ORDER BY id"
        )).all()
        projects = connection.execute(text(
            "SELECT id, status FROM projects ORDER BY id"
        )).all()
        submissions = connection.execute(text(
            "SELECT id, status FROM submissions ORDER BY id"
        )).all()

    assert users == [(1, "legacy-user", 1), (2, "Valid User", 3)]
    assert projects == [
        (1, "new"),
        (2, "in_progress"),
        (3, "in_progress"),
        (4, "new"),
        (5, "completed"),
    ]
    assert submissions == [
        (1, "pending_review"),
        (2, "pending_input_confirmation"),
        (3, "completed"),
        (4, "draft"),
    ]


def test_user_account_type_revision_defaults_existing_users_to_staff():
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0006_user_account_type.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0005_workflow_stages")
        connection.execute(text(
            "INSERT INTO users (username, password, full_name, role, max_concurrent_sessions) "
            "VALUES ('legacy', 'x', 'Legacy', 'user', 1)"
        ))

        command.upgrade(config, "0006_user_account_type")
        assert current_database_revision(connection) == "0006_user_account_type"
        row = connection.execute(text(
            "SELECT account_type, expires_on FROM users WHERE username = 'legacy'"
        )).one()
        assert tuple(row) == ("staff", None)
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text("UPDATE users SET account_type = 'boss'"))
        assert validate_existing_database(connection) == []

        command.downgrade(config, "0005_workflow_stages")
        columns = {column["name"] for column in inspect(connection).get_columns("users")}
        assert {"account_type", "expires_on"}.isdisjoint(columns)
        assert connection.execute(text("SELECT username FROM users")).scalar_one() == "legacy"


def test_user_lock_revision_adds_unlocked_flag_and_event_log():
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (ROOT / "migrations" / "versions" / "0007_user_lock.py").read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0006_user_account_type")
        connection.execute(text(
            "INSERT INTO users (username, password, full_name, role, max_concurrent_sessions) "
            "VALUES ('legacy', 'x', 'Legacy', 'user', 1)"
        ))

        command.upgrade(config, "0007_user_lock")
        assert current_database_revision(connection) == "0007_user_lock"
        assert connection.execute(text(
            "SELECT is_locked FROM users WHERE username = 'legacy'"
        )).scalar_one() in (False, 0)
        # Revision 0006's CHECK constraint survives (no table rebuild).
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text("UPDATE users SET account_type = 'boss'"))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text(
                "INSERT INTO user_lock_events (user_id, action, created_at) "
                "VALUES (1, 'delete', CURRENT_TIMESTAMP)"
            ))
        assert validate_existing_database(connection) == []
        indexes = {index["name"] for index in inspect(connection).get_indexes("user_lock_events")}
        assert indexes == {"ix_user_lock_events_user_id", "ix_user_lock_events_actor_user_id"}

        command.downgrade(config, "0006_user_account_type")
        assert "user_lock_events" not in inspect(connection).get_table_names()
        columns = {column["name"] for column in inspect(connection).get_columns("users")}
        assert "is_locked" not in columns and "account_type" in columns


def test_project_policy_revision_is_additive_and_checks_limits():
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0008_project_policies.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0008_project_policies")
        assert current_database_revision(connection) == "0008_project_policies"
        assert validate_existing_database(connection) == []
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text(
            "INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"
        ))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 1, 'pdf', 'new', 1, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        # An all-NULL row (follow QC-01 everywhere) is valid.
        connection.execute(text(
            "INSERT INTO project_policies (project_id, updated_at) VALUES (1, CURRENT_TIMESTAMP)"
        ))
        for bad_value in (
            "error_threshold_percent = 101",
            "box_deadline_days = 0",
            "sunday_factor = 0",
            "export_profile = 'XYZ'",
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(text(f"UPDATE project_policies SET {bad_value}"))

        command.downgrade(config, "0007_user_lock")
        assert "project_policies" not in inspect(connection).get_table_names()
        assert connection.execute(text("SELECT COUNT(*) FROM projects")).scalar_one() == 1


def test_arrangement_catalog_revision_is_additive():
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0009_arrangement_catalog.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0009_arrangement_catalog")
        assert current_database_revision(connection) == "0009_arrangement_catalog"
        assert validate_existing_database(connection) == []
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 1, 'pdf', 'new', 1, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_cases (id, project_id, case_key, display_name, created_at, updated_at) "
            "VALUES (1, 1, '::muc-luc/hop-20', 'Hộp 20', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        insert = (
            "INSERT INTO arrangement_dossiers (project_id, case_id, box_number, dossier_number, "
            "dossier_suffix, fonds_code, fonds_name, catalog_number, title, start_date, end_date, "
            "start_year, maintenance_code, sheet_count, bad_paper, source_row, created_at, updated_at) "
            "VALUES (1, 1, 20, {number}, '{suffix}', '01', 'Phông', '1', 'Hồ sơ', '05/01/2020', "
            "'28/12/2020', 2020, '01', {sheets}, 0, 2, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(text(insert.format(number=12, suffix="", sheets=5)))
        connection.execute(text(insert.format(number=12, suffix="a", sheets=5)))
        for bad in (
            insert.format(number=12, suffix="a", sheets=5),  # duplicate key
            insert.format(number=13, suffix="", sheets=0),  # sheet count must be >= 1
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(text(bad))

        command.downgrade(config, "0008_project_policies")
        tables = set(inspect(connection).get_table_names())
        assert {"arrangement_dossiers", "arrangement_imports"}.isdisjoint(tables)


def test_case_input_assignment_revision_is_additive_and_backfills():
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0010_case_input_assignment.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0009_arrangement_catalog")

        # Setup legacy pre-0010 data
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'u1', 'x', 'U1', 'user', 1), (2, 'u2', 'x', 'U2', 'user', 1)"
        ))
        connection.execute(text(
            "INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"
        ))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, "
            "case_level, report_mode, status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 1, 'pdf', 'new', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_cases (id, project_id, case_key, display_name, assigned_input_user_id, created_at, updated_at) "
            "VALUES (1, 1, 'c1', 'Box 1', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
            "       (2, 1, 'c2', 'Box 2', NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO submissions (id, template_id, created_by_user_id, data_json, status, created_at) "
            "VALUES (1, 1, 1, '{}', 'draft', CURRENT_TIMESTAMP), "
            "       (2, 1, 1, '{}', 'pending_review', CURRENT_TIMESTAMP), "
            "       (3, 1, 2, '{}', 'completed', CURRENT_TIMESTAMP)"
        ))

        # Upgrade to 0010
        command.upgrade(config, "0010_case_input_assignment")
        assert current_database_revision(connection) == "0010_case_input_assignment"
        assert validate_existing_database(connection) == []

        # Check backfilled submitted_by_user_id
        subs = dict(connection.execute(text(
            "SELECT id, submitted_by_user_id FROM submissions ORDER BY id"
        )).fetchall())
        assert subs[1] is None  # draft stays None
        assert subs[2] == 1     # pending_review backfilled
        assert subs[3] == 2     # completed backfilled

        # Check backfilled active case_input_assignments
        assignments = connection.execute(text(
            "SELECT case_id, user_id, assigned_by_user_id, due_at, deadline_days, ended_at "
            "FROM case_input_assignments"
        )).fetchall()
        assert len(assignments) == 1
        assert assignments[0][0] == 1  # case_id == 1
        assert assignments[0][1] == 1  # user_id == 1
        assert assignments[0][2] is None  # assigned_by_user_id is None
        assert assignments[0][3] is None  # due_at is None (no deadline)
        assert assignments[0][4] is None  # deadline_days is None
        assert assignments[0][5] is None  # ended_at is None (active)

        # Check partial unique constraint on active assignments
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text(
                "INSERT INTO case_input_assignments (project_id, case_id, user_id, assigned_at) "
                "VALUES (1, 1, 2, CURRENT_TIMESTAMP)"
            ))

        # But an ended assignment on the same case succeeds
        connection.execute(text(
            "INSERT INTO case_input_assignments (project_id, case_id, user_id, assigned_at, ended_at) "
            "VALUES (1, 1, 2, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))

        # Downgrade to 0009
        command.downgrade(config, "0009_arrangement_catalog")
        tables = set(inspect(connection).get_table_names())
        assert "case_input_assignments" not in tables
        sub_cols = {c["name"] for c in inspect(connection).get_columns("submissions")}
        assert "submitted_by_user_id" not in sub_cols



def test_request_paths_do_not_call_submission_metadata_backfill():
    request_paths = [
        ROOT / "server" / "routers",
        ROOT / "server" / "services",
    ]
    offenders = []
    for directory in request_paths:
        for path in directory.glob("*.py"):
            if "backfill_submission_metadata" in path.read_text(encoding="utf-8"):
                offenders.append(path.relative_to(ROOT).as_posix())

    assert offenders == []


def test_scan_packages_revision_is_additive():
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy import inspect, text
    from sqlalchemy.exc import IntegrityError
    from server.migration_runner import _alembic_config

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0010_case_input_assignment")
        
        command.upgrade(config, "0011_scan_packages")
        assert current_database_revision(connection) == "0011_scan_packages"
        assert validate_existing_database(connection) == []
        
        # Setup dummy data for constraints test
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'u1', 'x', 'U1', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 1, 'pdf', 'new', 1, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_cases (id, project_id, case_key, display_name, created_at, updated_at) "
            "VALUES (1, 1, 'c1', 'Hộp 1', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        
        # Insert a processing package
        connection.execute(text(
            "INSERT INTO case_scan_packages (case_id, version, submitted_by_user_id, scan_user_name_level, source_path, status, started_at) "
            "VALUES (1, 1, 1, 1, '/tmp/a', 'processing', CURRENT_TIMESTAMP)"
        ))
        
        # Inserting another processing package for same case should fail (partial unique index)
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text(
                "INSERT INTO case_scan_packages (case_id, version, submitted_by_user_id, scan_user_name_level, source_path, status, started_at) "
                "VALUES (1, 2, 1, 1, '/tmp/b', 'processing', CURRENT_TIMESTAMP)"
            ))
            
        # Updating the first one to 'done' should allow a new 'processing' one
        connection.execute(text(
            "UPDATE case_scan_packages SET status = 'done' WHERE case_id = 1 AND version = 1"
        ))
        connection.execute(text(
            "INSERT INTO case_scan_packages (case_id, version, submitted_by_user_id, scan_user_name_level, source_path, status, started_at) "
            "VALUES (1, 2, 1, 1, '/tmp/b', 'processing', CURRENT_TIMESTAMP)"
        ))
        
        # Test unique constraint on case_id, version
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text(
                "INSERT INTO case_scan_packages (case_id, version, submitted_by_user_id, scan_user_name_level, source_path, status, started_at) "
                "VALUES (1, 2, 1, 1, '/tmp/c', 'failed', CURRENT_TIMESTAMP)"
            ))

        command.downgrade(config, "0010_case_input_assignment")
        tables = set(inspect(connection).get_table_names())
        assert "case_scan_packages" not in tables
        assert "case_scan_files" not in tables

def test_entry_qc_round2_revision_is_additive():
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy import inspect
    from server.migration_runner import _alembic_config, current_database_revision, validate_existing_database

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0014_entry_qc_resolution")
        
        command.upgrade(config, "0015_entry_qc_round2")
        assert current_database_revision(connection) == "0015_entry_qc_round2"
        assert validate_existing_database(connection) == []
        
        tables = set(inspect(connection).get_table_names())
        assert "case_entry_qc_samplings" in tables
        assert "case_entry_qc_sample_items" in tables
        
        # Check column exists
        columns = [c["name"] for c in inspect(connection).get_columns("project_policies")]
        assert "entry_qc_round2_enabled" in columns
        
        command.downgrade(config, "0014_entry_qc_resolution")
        tables = set(inspect(connection).get_table_names())
        assert "case_entry_qc_samplings" not in tables
        assert "case_entry_qc_sample_items" not in tables
        
        columns = [c["name"] for c in inspect(connection).get_columns("project_policies")]
        assert "entry_qc_round2_enabled" not in columns
        
        # Up again
        command.upgrade(config, "0015_entry_qc_round2")
        tables = set(inspect(connection).get_table_names())
        assert "case_entry_qc_samplings" in tables




def test_arrangement_box_year_revision_backfills_and_keys_boxes_by_year():
    """0020: hộp đánh số lại mỗi năm, khóa mục lục có Năm; điền năm từ thư mục <Năm>/<Hộp>."""
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0020_arrangement_box_year.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=ON"))
        config.attributes["connection"] = connection
        command.upgrade(config, "0019_payroll_periods")
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 2, 'pdf', 'new', 1, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        for case_id, key in ((1, "1997/001"), (2, "::muc-luc/hop-3"), (3, "phong/001")):
            connection.execute(text(
                "INSERT INTO project_cases (id, project_id, case_key, display_name, created_at, updated_at) "
                f"VALUES ({case_id}, 1, '{key}', 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))
        insert = (
            "INSERT INTO arrangement_dossiers (project_id, case_id, {year_column}box_number, dossier_number, "
            "dossier_suffix, fonds_code, fonds_name, catalog_number, title, start_date, end_date, "
            "start_year, maintenance_code, sheet_count, bad_paper, source_row, created_at, updated_at) "
            "VALUES (1, {case_id}, {year_value}{box}, {number}, '', '01', 'Phông', '1', 'Hồ sơ', "
            "'05/01/2020', '28/12/2020', 2020, '01', 5, 0, 2, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )

        def row(case_id, box, number, year=None):
            if year is None:
                return insert.format(year_column="", year_value="", case_id=case_id, box=box, number=number)
            return insert.format(year_column="box_year, ", year_value=f"{year}, ",
                                 case_id=case_id, box=box, number=number)

        connection.execute(text(row(1, 1, 1)))
        connection.execute(text(row(2, 3, 1)))
        connection.execute(text(row(3, 2, 1)))

        command.upgrade(config, "0020_arrangement_box_year")
        assert current_database_revision(connection) == "0020_arrangement_box_year"
        years = dict(connection.execute(text(
            "SELECT case_id, box_year FROM arrangement_dossiers"
        )).fetchall())
        assert years == {1: 1997, 2: None, 3: None}, "only a 4-digit folder above the box is a year"
        assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        uniques = inspect(connection).get_unique_constraints("arrangement_dossiers")
        assert [(u["name"], u["column_names"]) for u in uniques] == [(
            "uq_arrangement_dossiers_year_key",
            ["project_id", "box_year", "box_number", "dossier_number", "dossier_suffix"],
        )]

        # Hộp 1 hồ sơ 1 năm 1998 is another dossier than năm 1997; the same year twice is not.
        connection.execute(text(row(1, 1, 1, year=1998)))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text(row(1, 1, 1, year=1997)))

        connection.execute(text("DELETE FROM arrangement_dossiers WHERE box_year = 1998"))
        command.downgrade(config, "0019_payroll_periods")
        columns = {c["name"] for c in inspect(connection).get_columns("arrangement_dossiers")}
        assert "box_year" not in columns
        assert connection.execute(text("SELECT COUNT(*) FROM arrangement_dossiers")).scalar() == 3


def test_remove_export_profile_revision_drops_only_the_export_profile():
    """0022: bỏ Khối Đảng (DANG-HD40), xóa cột export_profile; các cài đặt khác của dự án giữ nguyên."""
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0022_remove_export_profile.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=ON"))
        config.attributes["connection"] = connection
        command.upgrade(config, "0021_remove_scan_stages")
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        for project_id in (1, 2):
            connection.execute(text(
                "INSERT INTO projects (id, name, root_folder_name, template_id, "
                "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
                "status, created_by_user_id, created_at, updated_at) "
                f"VALUES ({project_id}, 'P{project_id}', 'p{project_id}', 1, 't', 't.xlsx', 1, 'pdf', 'new', 1, "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))
        connection.execute(text(
            "INSERT INTO project_policies (project_id, error_threshold_percent, box_deadline_days, "
            "organ_code, file_notation, export_profile, updated_at, updated_by_user_id) "
            "VALUES (1, 4.5, 3, 'H99.12', 'HC', 'DANG-HD40', CURRENT_TIMESTAMP, 1)"
        ))
        connection.execute(text(
            "INSERT INTO project_policies (project_id, export_profile, updated_at) "
            "VALUES (2, 'NN-SIP', CURRENT_TIMESTAMP)"
        ))

        command.upgrade(config, "0022_remove_export_profile")
        assert current_database_revision(connection) == "0022_remove_export_profile"
        inspector = inspect(connection)
        columns = {c["name"] for c in inspector.get_columns("project_policies")}
        assert "export_profile" not in columns
        checks = {c["name"] for c in inspector.get_check_constraints("project_policies")}
        assert "ck_project_policies_export_profile" not in checks
        assert {
            "ck_project_policies_error_threshold", "ck_project_policies_sample_rate",
            "ck_project_policies_box_deadline", "ck_project_policies_factors",
        } <= checks
        foreign_keys = {
            (fk["constrained_columns"][0], fk["referred_table"], (fk.get("options") or {}).get("ondelete"))
            for fk in inspector.get_foreign_keys("project_policies")
        }
        assert foreign_keys == {("project_id", "projects", "CASCADE"), ("updated_by_user_id", "users", None)}
        assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        rows = connection.execute(text(
            "SELECT project_id, error_threshold_percent, box_deadline_days, organ_code, file_notation, "
            "updated_by_user_id FROM project_policies ORDER BY project_id"
        )).fetchall()
        assert [tuple(row) for row in rows] == [(1, 4.5, 3, "H99.12", "HC", 1), (2, None, None, None, None, None)]

        # Ràng buộc còn lại vẫn chặn giá trị sai; xóa dự án vẫn xóa theo cài đặt.
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text("UPDATE project_policies SET box_deadline_days = 0 WHERE project_id = 1"))
        connection.execute(text("DELETE FROM projects WHERE id = 2"))
        assert connection.execute(text("SELECT COUNT(*) FROM project_policies")).scalar() == 1

        command.downgrade(config, "0021_remove_scan_stages")
        inspector = inspect(connection)
        assert "export_profile" in {c["name"] for c in inspector.get_columns("project_policies")}
        assert "ck_project_policies_export_profile" in {
            c["name"] for c in inspector.get_check_constraints("project_policies")
        }
        assert connection.execute(text("SELECT export_profile, organ_code FROM project_policies")).fetchall() == [
            (None, "H99.12")
        ]
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text("UPDATE project_policies SET export_profile = 'XYZ'"))


def test_remove_catalog_placeholder_boxes_deletes_boxes_awaiting_pdf_and_their_rows():
    """0023 (lát X1): xóa hộp "Chờ PDF" chưa có PDF cùng dòng gắn với nó; hộp có PDF giữ nguyên."""
    pytest.importorskip("alembic")
    from alembic import command

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0023_remove_catalog_placeholder_boxes.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=ON"))
        config.attributes["connection"] = connection
        command.upgrade(config, "0022_remove_export_profile")
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 2, 'pdf', 'new', 1, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        cases = {
            1: "2020/001",                    # hộp thật, có PDF
            2: "::muc-luc/nam-2020/hop-2",    # chờ PDF, có đủ loại dòng gắn theo
            3: "::muc-luc/hop-5",             # chờ PDF từ trước cột Năm
            4: "::muc-luc/nam-2020/hop-4",    # khóa chờ PDF nhưng đã có đơn vị báo cáo: không đụng
        }
        for case_id, key in cases.items():
            connection.execute(text(
                "INSERT INTO project_cases (id, project_id, case_key, display_name, created_at, updated_at) "
                f"VALUES ({case_id}, 1, '{key}', 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))
        for case_id in (1, 4):
            connection.execute(text(
                "INSERT INTO project_report_units (project_id, case_id, report_key, display_name, status, "
                f"created_at, updated_at) VALUES (1, {case_id}, 'r{case_id}', 'r', 'new', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))
        for case_id, (year, box, number) in {1: (2020, 1, 1), 2: (2020, 2, 2), 3: (None, 5, 3), 4: (2020, 4, 4)}.items():
            connection.execute(text(
                "INSERT INTO arrangement_dossiers (project_id, case_id, box_year, box_number, dossier_number, "
                "dossier_suffix, fonds_code, fonds_name, catalog_number, title, start_date, end_date, "
                "start_year, maintenance_code, sheet_count, bad_paper, source_row, created_at, updated_at) "
                f"VALUES (1, {case_id}, {'NULL' if year is None else year}, {box}, {number}, '', '01', "
                "'Phông', '1', 'Hồ sơ', '05/01/2020', '28/12/2020', 2020, '01', 5, 0, 2, "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))
        for case_id in (1, 2):
            connection.execute(text(
                "INSERT INTO case_stage_states (project_id, case_id, stage_key, status, rework_count, "
                f"created_at, updated_at) VALUES (1, {case_id}, 'normalization', 'pending', 0, "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))
            connection.execute(text(
                "INSERT INTO case_stage_events (project_id, case_id, stage_key, action, to_status, created_at) "
                f"VALUES (1, {case_id}, 'normalization', 'start', 'in_progress', CURRENT_TIMESTAMP)"
            ))
            connection.execute(text(
                "INSERT INTO case_input_assignments (project_id, case_id, user_id, assigned_at) "
                f"VALUES (1, {case_id}, 1, CURRENT_TIMESTAMP)"
            ))
            connection.execute(text(
                "INSERT INTO project_assignment_history (project_id, case_id, assignment_role, "
                f"changed_by_user_id, created_at) VALUES (1, {case_id}, 'input', 1, CURRENT_TIMESTAMP)"
            ))
            connection.execute(text(
                "INSERT INTO case_entry_qc_results (project_id, case_id, round, threshold_percent, passed, "
                "reports_total, reports_assessed, error_reports, total_fields, error_fields, rate_percent, "
                f"created_at) VALUES (1, {case_id}, 1, 5, 1, 0, 0, 0, 0, 0, 0, CURRENT_TIMESTAMP)"
            ))

        command.upgrade(config, "0023_remove_catalog_placeholder_boxes")
        assert current_database_revision(connection) == "0023_remove_catalog_placeholder_boxes"

        def case_ids(table):
            return sorted(row[0] for row in connection.execute(text(f"SELECT case_id FROM {table}")))

        assert sorted(row[0] for row in connection.execute(text("SELECT id FROM project_cases"))) == [1, 4]
        assert case_ids("arrangement_dossiers") == [1, 4]
        for table in ("case_stage_states", "case_stage_events", "case_input_assignments",
                      "project_assignment_history", "case_entry_qc_results"):
            assert case_ids(table) == [1], table
        assert case_ids("project_report_units") == [1, 4]
        assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []

        # Xuống không khôi phục được dữ liệu đã xóa và không đụng dữ liệu còn lại.
        command.downgrade(config, "0022_remove_export_profile")
        assert current_database_revision(connection) == "0022_remove_export_profile"
        assert sorted(row[0] for row in connection.execute(text("SELECT id FROM project_cases"))) == [1, 4]


def test_remove_unused_tables_drops_features_no_longer_in_the_product():
    """0024 (lát X2): xóa bảng/cột của tính năng đã bỏ; dữ liệu đang dùng giữ nguyên; xuống tạo lại rỗng."""
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (ROOT / "migrations" / "versions" / "0024_remove_unused_tables.py").read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source
    dropped = {
        "case_entry_qc_sample_items", "case_entry_qc_samplings", "payroll_lines", "payroll_periods",
        "project_work_rates", "notification_recipients", "notifications", "server_folder_import_reviewers",
        "server_folder_import_jobs", "project_stage_members", "tasks", "user_capabilities",
    }
    old_columns = {"sample_rate_percent", "entry_qc_round2_enabled", "bad_paper_factor", "overtime_factor",
                   "sunday_factor"}

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=ON"))
        config.attributes["connection"] = connection
        command.upgrade(config, "0023_remove_catalog_placeholder_boxes")
        assert dropped <= set(inspect(connection).get_table_names())
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 2, 'pdf', 'new', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_policies (project_id, error_threshold_percent, sample_rate_percent, "
            "box_deadline_days, entry_qc_round2_enabled, organ_code, file_notation, bad_paper_factor, "
            "overtime_factor, sunday_factor, updated_at, updated_by_user_id) "
            "VALUES (1, 4.5, 30, 3, 1, 'H99.12', 'HC', 1.2, 1.5, 2, CURRENT_TIMESTAMP, 1)"
        ))
        connection.execute(text(
            "INSERT INTO notifications (id, title, message, created_by_user_id, created_at) "
            "VALUES (1, 'a', 'b', 1, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text("INSERT INTO notification_recipients (notification_id, user_id) VALUES (1, 1)"))
        connection.execute(text(
            "INSERT INTO project_stage_members (project_id, user_id, stage_key, is_active, created_at, updated_at) "
            "VALUES (1, 1, 'handover', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO user_capabilities (user_id, can_input, can_review, updated_at) "
            "VALUES (1, 1, 0, CURRENT_TIMESTAMP)"
        ))

        command.upgrade(config, "0024_remove_unused_tables")
        assert current_database_revision(connection) == "0024_remove_unused_tables"
        inspector = inspect(connection)
        assert not dropped & set(inspector.get_table_names())
        assert not old_columns & {c["name"] for c in inspector.get_columns("project_policies")}
        checks = {c["name"] for c in inspector.get_check_constraints("project_policies")}
        assert checks == {"ck_project_policies_error_threshold", "ck_project_policies_box_deadline"}
        row = connection.execute(text(
            "SELECT error_threshold_percent, box_deadline_days, organ_code, file_notation, updated_by_user_id "
            "FROM project_policies"
        )).one()
        assert tuple(row) == (4.5, 3, "H99.12", "HC", 1), "cài đặt đang dùng giữ nguyên"
        assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        # Ràng buộc còn lại của chính sách dự án vẫn chặn giá trị sai.
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(text("UPDATE project_policies SET box_deadline_days = 0"))

        command.downgrade(config, "0023_remove_catalog_placeholder_boxes")
        inspector = inspect(connection)
        assert dropped <= set(inspector.get_table_names())
        assert old_columns <= {c["name"] for c in inspector.get_columns("project_policies")}
        assert {"ck_project_policies_sample_rate", "ck_project_policies_factors"} <= {
            c["name"] for c in inspector.get_check_constraints("project_policies")
        }
        for table in dropped:
            assert connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() == 0, table
        assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        command.upgrade(config, "head")
        assert current_database_revision(connection) == HEAD_REVISION


def test_dossier_assignments_revision_is_additive():
    """0025 (lát XH1): thêm bảng giao việc / Check nhập theo bộ hồ sơ; không chuyển dữ liệu (D8); xuống bỏ sạch."""
    pytest.importorskip("alembic")
    from alembic import command
    from sqlalchemy.exc import IntegrityError

    from server.migration_runner import _alembic_config

    source = (ROOT / "migrations" / "versions" / "0025_dossier_assignments.py").read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source
    new_tables = {"dossier_assignments", "dossier_entry_qc_results"}

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=ON"))
        config.attributes["connection"] = connection
        command.upgrade(config, "0024_remove_unused_tables")
        assert not new_tables & set(inspect(connection).get_table_names())
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1), (2, 'u2', 'x', 'U2', 'user', 1), "
            "(3, 'u3', 'x', 'U3', 'user', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 2, 'pdf', 'new', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_cases (id, project_id, case_key, display_name, assigned_input_user_id, "
            "created_at, updated_at) VALUES "
            "(1, 1, '2020/003', 'Hộp 3', 2, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
            "(2, 1, '2020/004', 'Hộp 4', NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO case_input_assignments (project_id, case_id, user_id, assigned_at) "
            "VALUES (1, 1, 2, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_assignment_history (id, project_id, case_id, assignment_role, to_user_id, "
            "changed_by_user_id, created_at) VALUES (1, 1, 1, 'input', 2, 1, CURRENT_TIMESTAMP)"
        ))

        command.upgrade(config, "0025_dossier_assignments")
        assert current_database_revision(connection) == "0025_dossier_assignments"
        inspector = inspect(connection)
        assert new_tables <= set(inspector.get_table_names())
        # D8: không chuyển dữ liệu — phân công theo hộp cũ giữ nguyên, bảng mới rỗng.
        for table in new_tables:
            assert connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() == 0, table
        assert connection.execute(text(
            "SELECT case_id, user_id, ended_at FROM case_input_assignments"
        )).fetchall() == [(1, 2, None)]
        assert connection.execute(text(
            "SELECT id, to_user_id, folder_key FROM project_assignment_history"
        )).fetchall() == [(1, 2, None)]
        history_column = next(
            c for c in inspector.get_columns("project_assignment_history") if c["name"] == "folder_key"
        )
        assert history_column["nullable"] is True
        active_index = next(
            i for i in inspector.get_indexes("dossier_assignments") if i["name"] == "uq_dossier_assignments_active"
        )
        assert active_index["column_names"] == ["case_id", "folder_key", "role"]
        assert active_index["unique"]

        def assign(case_id, folder_key, role, user_id, ended=False, deadline_days="NULL"):
            connection.execute(text(
                "INSERT INTO dossier_assignments (project_id, case_id, folder_key, role, user_id, "
                "assigned_by_user_id, assigned_at, deadline_days, ended_at) VALUES "
                f"(1, {case_id}, '{folder_key}', '{role}', {user_id}, 1, CURRENT_TIMESTAMP, {deadline_days}, "
                f"{'CURRENT_TIMESTAMP' if ended else 'NULL'})"
            ))

        # Mỗi (bộ, vai trò) chỉ một dòng đang hiệu lực.
        assign(1, "2020/003/0007", "input", 2)
        with pytest.raises(IntegrityError), connection.begin_nested():
            assign(1, "2020/003/0007", "input", 3)
        # Dòng đã kết thúc không chặn; vai trò kiểm, bộ khác, hộp khác là độc lập.
        assign(1, "2020/003/0007", "input", 3, ended=True)
        assign(1, "2020/003/0007", "reviewer", 3)
        assign(1, "2020/003/0008", "input", 3)
        assign(2, "2020/003/0007", "input", 3)
        for bad in (
            lambda: assign(1, "2020/003/0009", "checker", 2),
            lambda: assign(1, "2020/003/0010", "input", 2, deadline_days=0),
            lambda: assign(1, "2020/003/0011", "input", 99),
            lambda: assign(99, "2020/003/0012", "input", 2),
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                bad()

        def qc_result(case_id, folder_key, round_no, rate="1.5", ack_at="NULL", ack_by="NULL"):
            connection.execute(text(
                "INSERT INTO dossier_entry_qc_results (project_id, case_id, folder_key, round, reports_total, "
                "reports_assessed, error_reports, total_fields, error_fields, rate_percent, threshold_percent, "
                "passed, created_by_user_id, acknowledged_at, acknowledged_by_user_id) VALUES "
                f"(1, {case_id}, '{folder_key}', {round_no}, 2, 2, 1, 20, 1, {rate}, 5, 1, 1, {ack_at}, {ack_by})"
            ))

        qc_result(1, "2020/003/0007", 1)
        qc_result(1, "2020/003/0007", 2, ack_at="CURRENT_TIMESTAMP", ack_by=2)
        qc_result(1, "2020/003/0008", 1)
        assert connection.execute(text(
            "SELECT created_at IS NOT NULL FROM dossier_entry_qc_results WHERE round = 2"
        )).scalar() == 1
        for bad in (
            lambda: qc_result(1, "2020/003/0007", 1),
            lambda: qc_result(1, "2020/003/0009", 0),
            lambda: qc_result(1, "2020/003/0009", 1, rate="100.5"),
            lambda: qc_result(1, "2020/003/0009", 1, ack_at="CURRENT_TIMESTAMP"),
            lambda: qc_result(1, "2020/003/0009", 1, ack_by=2),
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                bad()
        assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []

        # Xóa hộp thì phân công và kết quả theo bộ của hộp đó mất theo (CASCADE).
        connection.execute(text("DELETE FROM project_cases WHERE id = 2"))
        assert connection.execute(text(
            "SELECT COUNT(*) FROM dossier_assignments WHERE case_id = 2"
        )).scalar() == 0
        assert connection.execute(text("SELECT COUNT(*) FROM dossier_assignments")).scalar() == 4
        connection.execute(text("DELETE FROM project_assignment_history"))
        connection.execute(text("DELETE FROM case_input_assignments"))
        connection.execute(text("DELETE FROM project_cases WHERE id = 1"))
        for table in new_tables:
            assert connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() == 0, table

        connection.execute(text(
            "INSERT INTO project_cases (id, project_id, case_key, display_name, created_at, updated_at) "
            "VALUES (3, 1, '2020/005', 'Hộp 5', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_assignment_history (project_id, case_id, assignment_role, to_user_id, "
            "changed_by_user_id, created_at, folder_key) VALUES (1, 3, 'input', 2, 1, CURRENT_TIMESTAMP, '2020/005/0001')"
        ))
        assign(3, "2020/005/0001", "input", 2)

        command.downgrade(config, "0024_remove_unused_tables")
        inspector = inspect(connection)
        assert not new_tables & set(inspector.get_table_names())
        assert "folder_key" not in {c["name"] for c in inspector.get_columns("project_assignment_history")}
        assert connection.execute(text(
            "SELECT case_id, to_user_id FROM project_assignment_history"
        )).fetchall() == [(3, 2)], "lịch sử cũ giữ nguyên khi xuống"
        assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        command.upgrade(config, "head")
        assert current_database_revision(connection) == HEAD_REVISION


def test_project_policy_fonds_revision_adds_and_removes_columns():
    """MB1: 0028 thêm Mã phông, Tên phông, Mục lục số (trống được) vào project_policies; xuống thì bỏ."""
    pytest.importorskip("alembic")
    from alembic import command

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0028_project_policy_fonds.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    new_columns = {"fonds_code", "fonds_name", "catalog_number"}
    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0027_pdf_folder_removal")
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 1, 'pdf', 'new', 1, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_policies (project_id, organ_code, updated_at) "
            "VALUES (1, 'H05', CURRENT_TIMESTAMP)"
        ))

        command.upgrade(config, "0028_project_policy_fonds")
        assert current_database_revision(connection) == "0028_project_policy_fonds"
        columns = {c["name"] for c in inspect(connection).get_columns("project_policies")}
        assert new_columns <= columns
        row = connection.execute(text(
            "SELECT organ_code, fonds_code, fonds_name, catalog_number FROM project_policies"
        )).one()
        assert tuple(row) == ("H05", None, None, None)
        connection.execute(text("UPDATE project_policies SET fonds_name = 'Bộ Y tế'"))

        command.downgrade(config, "0027_pdf_folder_removal")
        columns = {c["name"] for c in inspect(connection).get_columns("project_policies")}
        assert not (new_columns & columns)
        assert connection.execute(text("SELECT organ_code FROM project_policies")).scalar_one() == "H05"


def test_project_policy_default_year_revision_adds_and_removes_column():
    """SN8: 0029 thêm Năm của hồ sơ (trống được) vào project_policies; xuống thì bỏ."""
    pytest.importorskip("alembic")
    from alembic import command

    from server.migration_runner import _alembic_config

    source = (
        ROOT / "migrations" / "versions" / "0029_project_policy_default_year.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0028_project_policy_fonds")
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 1, 'pdf', 'new', 1, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_policies (project_id, organ_code, updated_at) "
            "VALUES (1, 'H05', CURRENT_TIMESTAMP)"
        ))

        command.upgrade(config, "0029_project_policy_default_year")
        assert current_database_revision(connection) == "0029_project_policy_default_year"
        columns = {c["name"] for c in inspect(connection).get_columns("project_policies")}
        assert "default_year" in columns
        assert tuple(connection.execute(text(
            "SELECT organ_code, default_year FROM project_policies"
        )).one()) == ("H05", None)
        connection.execute(text("UPDATE project_policies SET default_year = 2005"))

        command.downgrade(config, "0028_project_policy_fonds")
        columns = {c["name"] for c in inspect(connection).get_columns("project_policies")}
        assert "default_year" not in columns
        assert connection.execute(text("SELECT organ_code FROM project_policies")).scalar_one() == "H05"


def test_project_policy_ocr_read_mode_revision_adds_and_removes_column():
    """OB5: 0030 thêm Cách đọc OCR gợi ý (trống được) vào project_policies; xuống thì bỏ."""
    pytest.importorskip("alembic")
    from alembic import command

    from server.migration_runner import HEAD_REVISION, _alembic_config

    assert HEAD_REVISION == "0030_project_policy_ocr_read_mode"
    source = (
        ROOT / "migrations" / "versions" / "0030_project_policy_ocr_read_mode.py"
    ).read_text(encoding="utf-8")
    assert "from server" not in source and "import server" not in source

    engine = create_engine("sqlite+pysqlite:///:memory:")
    config = _alembic_config(ROOT)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0029_project_policy_default_year")
        connection.execute(text(
            "INSERT INTO users (id, username, password, full_name, role, max_concurrent_sessions) "
            "VALUES (1, 'pm', 'x', 'PM', 'admin', 1)"
        ))
        connection.execute(text("INSERT INTO templates (id, name, filename) VALUES (1, 't', 't.xlsx')"))
        connection.execute(text(
            "INSERT INTO projects (id, name, root_folder_name, template_id, "
            "template_name_snapshot, template_filename_snapshot, case_level, report_mode, "
            "status, created_by_user_id, created_at, updated_at) "
            "VALUES (1, 'P', 'p', 1, 't', 't.xlsx', 1, 'pdf', 'new', 1, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO project_policies (project_id, organ_code, default_year, updated_at) "
            "VALUES (1, 'H05', 2005, CURRENT_TIMESTAMP)"
        ))

        command.upgrade(config, "0030_project_policy_ocr_read_mode")
        assert current_database_revision(connection) == "0030_project_policy_ocr_read_mode"
        assert tuple(connection.execute(text(
            "SELECT organ_code, default_year, ocr_read_mode FROM project_policies"
        )).one()) == ("H05", 2005, None)
        connection.execute(text("UPDATE project_policies SET ocr_read_mode = 'image'"))

        command.downgrade(config, "0029_project_policy_default_year")
        columns = {c["name"] for c in inspect(connection).get_columns("project_policies")}
        assert "ocr_read_mode" not in columns and "default_year" in columns
