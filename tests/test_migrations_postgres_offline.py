"""R2: chuỗi migration mới sinh được SQL PostgreSQL mà không cần máy chủ PostgreSQL.

Alembic offline mode (sql=True) không có kết nối nên migration nào đọc dữ liệu
qua op.get_bind() không chạy được: 0001, 0003, 0004, 0010. Vì vậy chỉ kiểm từ
0010_case_input_assignment lên head, phần cần cho đợt triển khai 0011 trở đi.
"""

import dataclasses
import io
from pathlib import Path
import re

import pytest

import server.settings
from server.migration_runner import HEAD_REVISION


ROOT = Path(__file__).resolve().parents[1]
OFFLINE_BASE = "0010_case_input_assignment"
POSTGRES_URL = "postgresql+psycopg://offline@localhost/offline"


@pytest.fixture()
def offline_sql(monkeypatch):
    pytest.importorskip("alembic")
    from alembic import command
    from alembic.config import Config

    # migrations/env.py lấy URL từ server.settings.settings: trỏ sang dialect PostgreSQL.
    monkeypatch.setattr(
        server.settings,
        "settings",
        dataclasses.replace(server.settings.settings, database_url=POSTGRES_URL),
    )

    def generate(action, revision_range):
        buffer = io.StringIO()
        config = Config(str(ROOT / "alembic.ini"), output_buffer=buffer)
        config.set_main_option("script_location", str(ROOT / "migrations"))
        getattr(command, action)(config, revision_range, sql=True)
        return buffer.getvalue()

    return generate


def test_upgrade_to_head_generates_postgres_sql(offline_sql):
    sql = offline_sql("upgrade", f"{OFFLINE_BASE}:head")

    assert "CREATE TABLE case_scan_packages" in sql
    assert "CREATE TABLE case_scan_files" in sql
    assert re.search(
        r"CREATE UNIQUE INDEX uq_case_scan_packages_active_case ON case_scan_packages "
        r"\(case_id\) WHERE status = 'processing'",
        sql,
    )
    assert "ALTER TABLE case_scan_packages ADD COLUMN match_status VARCHAR(20)" in sql
    assert "ALTER TABLE case_scan_packages ADD COLUMN match_summary TEXT" in sql
    assert "CREATE TABLE case_entry_qc_results" in sql
    assert "ALTER TABLE case_entry_qc_results ADD COLUMN resolution VARCHAR(20)" in sql
    assert "ADD CONSTRAINT ck_entry_qc_resolution CHECK (resolution = 'approved')" in sql
    assert "CREATE TABLE case_entry_qc_samplings" in sql
    assert "CREATE TABLE case_entry_qc_sample_items" in sql
    assert "ALTER TABLE project_policies ADD COLUMN entry_qc_round2_enabled BOOLEAN" in sql
    assert "CONSTRAINT chk_sampling_round_2 CHECK (round = 2)" in sql
    # 0021 (lát T1): xóa dữ liệu 3 bước đã bỏ, rồi xóa bảng gói scan và sổ giao nhận giấy.
    for table in ("case_stage_events", "case_stage_states", "project_stage_members", "project_stages"):
        assert f"DELETE FROM {table} WHERE stage_key IN ('arrangement', 'scan', 'scan_qc')" in sql
    assert sql.index("CREATE TABLE case_scan_packages") < sql.rindex("DROP TABLE case_scan_packages")
    assert "DROP TABLE case_paper_handoffs" in sql
    # 0022: bỏ Khối Đảng, xóa ràng buộc rồi cột chuẩn xuất.
    assert sql.index("DROP CONSTRAINT ck_project_policies_export_profile") < sql.index(
        "ALTER TABLE project_policies DROP COLUMN export_profile"
    )
    # 0023 (lát X1): xóa hộp "Chờ PDF" chưa có PDF, dòng gắn theo trước, hộp sau cùng.
    placeholder = "WHERE case_key LIKE '::muc-luc/%'"
    assert sql.index(f"DELETE FROM arrangement_dossiers WHERE case_id IN (SELECT id FROM project_cases {placeholder}") \
        < sql.index("DELETE FROM project_cases WHERE id IN")
    # 0024 (lát X2): xóa bảng tính năng đã bỏ (bảng con trước bảng cha) và cột cũ của chính sách dự án.
    for table in ("case_entry_qc_sample_items", "payroll_lines", "project_work_rates", "notification_recipients",
                  "server_folder_import_reviewers", "project_stage_members", "tasks", "user_capabilities"):
        assert f"DROP TABLE {table}" in sql, table
    assert sql.rindex("DROP TABLE case_entry_qc_sample_items") < sql.rindex("DROP TABLE case_entry_qc_samplings")
    assert sql.rindex("DROP TABLE notification_recipients") < sql.rindex("DROP TABLE notifications")
    assert sql.rindex("DROP TABLE payroll_lines") < sql.rindex("DROP TABLE payroll_periods")
    assert "ALTER TABLE project_policies DROP CONSTRAINT ck_project_policies_factors" in sql
    for column in ("sample_rate_percent", "entry_qc_round2_enabled", "bad_paper_factor", "overtime_factor",
                   "sunday_factor"):
        assert f"ALTER TABLE project_policies DROP COLUMN {column}" in sql, column
    # 0025 (lát XH1): giao việc và Check nhập theo bộ hồ sơ, chỉ thêm bảng/cột.
    assert "CREATE TABLE dossier_assignments" in sql
    assert re.search(
        r"CREATE UNIQUE INDEX uq_dossier_assignments_active ON dossier_assignments "
        r"\(case_id, folder_key, role\) WHERE ended_at IS NULL",
        sql,
    )
    assert "FOREIGN KEY(case_id) REFERENCES project_cases (id) ON DELETE CASCADE" in sql[
        sql.index("CREATE TABLE dossier_assignments"):
    ]
    assert "CREATE TABLE dossier_entry_qc_results" in sql
    assert "CONSTRAINT uq_dossier_entry_qc_round UNIQUE (case_id, folder_key, round)" in sql
    assert "CONSTRAINT ck_dossier_entry_qc_acknowledged CHECK" in sql
    assert "ALTER TABLE project_assignment_history ADD COLUMN folder_key VARCHAR(1024)" in sql
    # Dialect PostgreSQL thật, không phải SQLite.
    assert "TIMESTAMP WITHOUT TIME ZONE" in sql
    assert f"version_num='{HEAD_REVISION}'" in sql


def test_upgrade_sql_has_no_sqlite_only_syntax(offline_sql):
    sql = offline_sql("upgrade", f"{OFFLINE_BASE}:head")

    for sqlite_only in ("PRAGMA", "AUTOINCREMENT", "_alembic_tmp_", "sqlite_"):
        assert sqlite_only not in sql


def test_downgrade_from_head_generates_postgres_sql(offline_sql):
    sql = offline_sql("downgrade", f"head:{OFFLINE_BASE}")

    # 0025 xuống bỏ cột lịch sử và hai bảng theo bộ hồ sơ.
    assert "ALTER TABLE project_assignment_history DROP COLUMN folder_key" in sql
    assert "DROP INDEX uq_dossier_assignments_active" in sql
    assert sql.index("DROP TABLE dossier_entry_qc_results") < sql.index("DROP TABLE dossier_assignments")
    assert sql.index("DROP TABLE dossier_assignments") < sql.index("CREATE TABLE notifications")
    # 0024 xuống tạo lại bảng gốc 0001 và bảng thành viên bước, rỗng.
    assert "CREATE TABLE notifications" in sql and "CREATE TABLE user_capabilities" in sql
    assert "CREATE TABLE project_stage_members" in sql
    # 0022 xuống tạo lại cột và ràng buộc chuẩn xuất như ở 0008.
    assert "ALTER TABLE project_policies ADD COLUMN export_profile VARCHAR(16)" in sql
    assert "ADD CONSTRAINT ck_project_policies_export_profile CHECK" in sql
    # 0021 xuống tạo lại các bảng đã xóa trước khi 0016, 0012, 0011 xuống xóa chúng.
    assert sql.index("CREATE TABLE case_scan_packages") < sql.index("DROP TABLE case_scan_packages")
    assert sql.index("CREATE TABLE case_paper_handoffs") < sql.index("DROP TABLE case_paper_handoffs")
    assert "DROP TABLE case_scan_files" in sql
    assert "DROP TABLE case_entry_qc_results" in sql
    assert "DROP CONSTRAINT ck_entry_qc_resolution" in sql
    assert "DROP TABLE case_entry_qc_sample_items" in sql
    assert "DROP TABLE case_entry_qc_samplings" in sql
    assert "ALTER TABLE project_policies DROP COLUMN entry_qc_round2_enabled" in sql
    assert f"version_num='{OFFLINE_BASE}'" in sql
