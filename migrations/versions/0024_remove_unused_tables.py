"""remove tables and columns of features no longer in the product

Revision ID: 0024_remove_unused_tables
Revises: 0023_remove_catalog_placeholder_boxes
Create Date: 2026-12-07 12:00:00.000000

Lát X2 (người dùng duyệt 07/12/2026: ngoài phạm vi 4 bước thì xóa hết). Các bảng/cột dưới đây không còn
chức năng nào đọc hay ghi (chỉ còn được dọn khi xóa người dùng/dự án):

- Chi trả sản lượng (gỡ ở TG1, UI3): project_work_rates, payroll_periods, payroll_lines; cột hệ số
  bad_paper_factor, overtime_factor, sunday_factor của project_policies.
- Check nhập vòng 2 (gỡ ở TG18): case_entry_qc_samplings, case_entry_qc_sample_items; cột
  sample_rate_percent, entry_qc_round2_enabled của project_policies.
- Thông báo (gỡ ở R2): notifications, notification_recipients.
- Nhập thư mục máy chủ (gỡ ở R1): server_folder_import_jobs, server_folder_import_reviewers.
- Thành viên bước (gỡ ở T8): project_stage_members.
- Bảng cũ từ trước dự án, chưa từng có chức năng dùng: tasks, user_capabilities.

Lên: xóa bảng (bảng tham chiếu tới bảng khác trước) và các cột trên. Dữ liệu trong đó mất theo.
Xuống: tạo lại bảng/cột rỗng như lúc chúng được tạo (0001, 0005, 0008, 0015, 0018, 0019); không khôi
phục dữ liệu.
"""
from pathlib import Path
import importlib.util
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from migrations.schema_0001 import build_metadata


revision: str = '0024_remove_unused_tables'
down_revision: Union[str, None] = '0023_remove_catalog_placeholder_boxes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Thứ tự xóa: bảng tham chiếu tới bảng khác trước.
DROPPED_TABLES = (
    'case_entry_qc_sample_items',
    'case_entry_qc_samplings',
    'payroll_lines',
    'payroll_periods',
    'project_work_rates',
    'notification_recipients',
    'notifications',
    'server_folder_import_reviewers',
    'server_folder_import_jobs',
    'project_stage_members',
    'tasks',
    'user_capabilities',
)
BASELINE_TABLES = (
    'notifications',
    'notification_recipients',
    'server_folder_import_jobs',
    'server_folder_import_reviewers',
    'tasks',
    'user_capabilities',
)
POLICY_TABLE = 'project_policies'
POLICY_CHECKS = ('ck_project_policies_sample_rate', 'ck_project_policies_factors')
POLICY_COLUMNS = (
    'sample_rate_percent',
    'entry_qc_round2_enabled',
    'bad_paper_factor',
    'overtime_factor',
    'sunday_factor',
)


def upgrade() -> None:
    for table in DROPPED_TABLES:
        op.drop_table(table)
    with op.batch_alter_table(POLICY_TABLE) as batch_op:
        for check in POLICY_CHECKS:
            batch_op.drop_constraint(check, type_='check')
        for column in POLICY_COLUMNS:
            batch_op.drop_column(column)


def _revision_module(name):
    path = Path(__file__).resolve().with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"_docops_migration_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def downgrade() -> None:
    metadata = build_metadata()
    metadata.create_all(
        bind=op.get_bind(), tables=[metadata.tables[name] for name in BASELINE_TABLES],
    )
    # 0005: chỉ bảng thành viên bước (0005 còn tạo các bảng quy trình đang dùng).
    op.create_table(
        "project_stage_members",
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("stage_key", sa.String(32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("project_id", "user_id", "stage_key"),
    )
    op.create_index(
        "ix_project_stage_members_user_id", "project_stage_members", ["user_id"]
    )
    # 0008: cột và ràng buộc tỷ lệ mẫu, hệ số đơn giá.
    with op.batch_alter_table(POLICY_TABLE) as batch_op:
        batch_op.add_column(sa.Column("sample_rate_percent", sa.Numeric(5, 2), nullable=True))
        batch_op.add_column(sa.Column("bad_paper_factor", sa.Numeric(4, 2), nullable=True))
        batch_op.add_column(sa.Column("overtime_factor", sa.Numeric(4, 2), nullable=True))
        batch_op.add_column(sa.Column("sunday_factor", sa.Numeric(4, 2), nullable=True))
        batch_op.create_check_constraint(
            "ck_project_policies_sample_rate",
            "sample_rate_percent >= 0 AND sample_rate_percent <= 100",
        )
        batch_op.create_check_constraint(
            "ck_project_policies_factors",
            "bad_paper_factor > 0 AND bad_paper_factor <= 10 "
            "AND overtime_factor > 0 AND overtime_factor <= 10 "
            "AND sunday_factor > 0 AND sunday_factor <= 10",
        )
    # 0015 (bảng lấy mẫu vòng 2 + cột entry_qc_round2_enabled), 0018, 0019: chỉ tạo đúng những thứ trên.
    for name in ('0015_entry_qc_round2', '0018_project_work_rates', '0019_payroll_periods'):
        _revision_module(name).upgrade()
