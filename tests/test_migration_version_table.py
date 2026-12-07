"""PG1: alembic_version.version_num đủ dài cho mọi mã revision trên PostgreSQL.

Alembic tự tạo cột VARCHAR(32); 0023_remove_catalog_placeholder_boxes dài 37 ký tự nên
PostgreSQL dừng nâng CSDL ở 0022 (SQLite không kiểm độ dài nên test cũ không bắt được).
"""

from pathlib import Path

from sqlalchemy import create_engine, text

import server.migration_runner as runner
from server.migration_runner import (
    HEAD_REVISION,
    VERSION_NUM_LENGTH,
    upgrade_database,
    version_table_statements,
)


ROOT = Path(__file__).resolve().parents[1]


def _revisions():
    """Mọi mã revision theo chính Alembic (không tự đọc file bằng regex)."""
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(runner._alembic_config(ROOT))
    return {item.revision: item.revision for item in script.walk_revisions()}


def test_every_revision_fits_version_column():
    revisions = _revisions()
    assert len(revisions) >= 25
    assert HEAD_REVISION in revisions.values()
    assert "0025_dossier_assignments" in revisions.values()
    assert "0023_remove_catalog_placeholder_boxes" in revisions.values()
    too_long = {name: rev for name, rev in revisions.items() if len(rev) > VERSION_NUM_LENGTH}
    assert too_long == {}
    # Có ít nhất một mã vượt mặc định 32 của Alembic: đúng trường hợp phải nới cột.
    assert max(len(rev) for rev in revisions.values()) > 32


def test_postgres_creates_wide_version_table_when_missing():
    statements = version_table_statements("postgresql", table_exists=False, current_length=None)
    assert len(statements) == 1
    sql = statements[0]
    assert sql.startswith("CREATE TABLE alembic_version (")
    assert f"version_num VARCHAR({VERSION_NUM_LENGTH}) NOT NULL" in sql
    assert "PRIMARY KEY (version_num)" in sql
    assert VERSION_NUM_LENGTH >= len("0023_remove_catalog_placeholder_boxes")


def test_postgres_widens_short_version_column():
    statements = version_table_statements("postgresql", table_exists=True, current_length=32)
    assert statements == [
        f"ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR({VERSION_NUM_LENGTH})"
    ]


def test_postgres_leaves_wide_enough_column_alone():
    assert version_table_statements(
        "postgresql", table_exists=True, current_length=VERSION_NUM_LENGTH
    ) == []
    assert version_table_statements("postgresql", table_exists=True, current_length=255) == []


def test_sqlite_needs_no_statement():
    assert version_table_statements("sqlite", table_exists=False, current_length=None) == []
    assert version_table_statements("sqlite", table_exists=True, current_length=32) == []


def test_upgrade_database_prepares_version_table_before_upgrading(tmp_path, monkeypatch):
    calls = []
    original = runner.version_table_statements

    def spy(dialect_name, *, table_exists, current_length):
        calls.append((dialect_name, table_exists, current_length))
        return original(dialect_name, table_exists=table_exists, current_length=current_length)

    monkeypatch.setattr(runner, "version_table_statements", spy)
    engine = create_engine(f"sqlite:///{tmp_path / 'pg1.sqlite3'}")
    try:
        first = upgrade_database(engine, base_dir=ROOT)
        assert first.current == HEAD_REVISION
        # Lần đầu chưa có alembic_version; lần sau đã có, đọc được độ dài cột hiện tại.
        assert calls == [("sqlite", False, None)]
        upgrade_database(engine, base_dir=ROOT)
        assert len(calls) == 2
        assert calls[1][0] == "sqlite" and calls[1][1] is True
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD_REVISION
    finally:
        engine.dispose()
