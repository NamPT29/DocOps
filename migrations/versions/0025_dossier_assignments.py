"""giao việc theo bộ hồ sơ: phân công và kết quả Check nhập liệu theo bộ hồ sơ

Revision ID: 0025_dossier_assignments
Revises: 0024_remove_unused_tables
Create Date: 2026-12-07 18:00:00.000000

Lát XH1 (kế hoạch docs/plans/2026-12-07-giao-viec-theo-bo-ho-so.md, người dùng duyệt 07/12/2026).
Bộ hồ sơ = thư mục hồ sơ ngay dưới thư mục hộp; khóa `folder_key` = đường dẫn thư mục đó trong dự án
(ví dụ `2020/003/0007`); dự án không có cấp hồ sơ thì cả hộp là một bộ (`folder_key` = thư mục hộp).

- dossier_assignments: ai đang nhập / đang kiểm một bộ hồ sơ, có hạn riêng. Mỗi (bộ, vai trò) chỉ một dòng
  đang hiệu lực (chỉ mục duy nhất có điều kiện `ended_at IS NULL`), giống case_input_assignments của hộp.
- dossier_entry_qc_results: kết quả Check nhập liệu theo bộ, lưu kèm ngưỡng đã dùng; bộ không đạt được trả về
  người nhập, người nhập xác nhận đã xem (acknowledged_at, acknowledged_by_user_id). Không có cột duyệt ngoại lệ
  (bỏ "Admin duyệt kèm lý do", D4).
- project_assignment_history.folder_key: lịch sử giao/thu hồi ghi được bộ hồ sơ (trống với dòng cũ theo hộp).

Chỉ thêm bảng/cột, KHÔNG chuyển dữ liệu (D8): phân công theo hộp cũ không mang sang, mọi bộ bắt đầu "chưa giao".
Xuống: xóa đúng các bảng/cột trên (dữ liệu trong đó mất theo).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0025_dossier_assignments'
down_revision: Union[str, None] = '0024_remove_unused_tables'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ACTIVE = sa.text("ended_at IS NULL")


def upgrade() -> None:
    op.create_table(
        'dossier_assignments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('case_id', sa.Integer(), nullable=False),
        sa.Column('folder_key', sa.String(1024), nullable=False),
        sa.Column('role', sa.String(16), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('assigned_by_user_id', sa.Integer(), nullable=True),
        sa.Column('assigned_at', sa.DateTime(), nullable=False),
        sa.Column('due_at', sa.DateTime(), nullable=True),
        sa.Column('deadline_days', sa.Integer(), nullable=True),
        sa.Column('ended_at', sa.DateTime(), nullable=True),
        sa.Column('ended_by_user_id', sa.Integer(), nullable=True),
        sa.Column('end_reason', sa.String(255), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['case_id'], ['project_cases.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['assigned_by_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['ended_by_user_id'], ['users.id']),
        sa.CheckConstraint("role IN ('input', 'reviewer')", name='ck_dossier_assignments_role'),
        sa.CheckConstraint('deadline_days IS NULL OR deadline_days > 0', name='ck_dossier_assignments_deadline'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_dossier_assignments_project_id', 'dossier_assignments', ['project_id'])
    op.create_index('ix_dossier_assignments_case_id', 'dossier_assignments', ['case_id'])
    op.create_index('ix_dossier_assignments_user_id', 'dossier_assignments', ['user_id'])
    op.create_index(
        'uq_dossier_assignments_active',
        'dossier_assignments',
        ['case_id', 'folder_key', 'role'],
        unique=True,
        sqlite_where=ACTIVE,
        postgresql_where=ACTIVE,
    )

    op.create_table(
        'dossier_entry_qc_results',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('case_id', sa.Integer(), nullable=False),
        sa.Column('folder_key', sa.String(1024), nullable=False),
        sa.Column('round', sa.Integer(), nullable=False),
        sa.Column('reports_total', sa.Integer(), nullable=False),
        sa.Column('reports_assessed', sa.Integer(), nullable=False),
        sa.Column('error_reports', sa.Integer(), nullable=False),
        sa.Column('total_fields', sa.Integer(), nullable=False),
        sa.Column('error_fields', sa.Integer(), nullable=False),
        sa.Column('rate_percent', sa.Numeric(6, 2), nullable=False),
        sa.Column('threshold_percent', sa.Numeric(5, 2), nullable=False),
        sa.Column('passed', sa.Boolean(), nullable=False),
        sa.Column('created_by_user_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('acknowledged_at', sa.DateTime(), nullable=True),
        sa.Column('acknowledged_by_user_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['case_id'], ['project_cases.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['acknowledged_by_user_id'], ['users.id']),
        sa.UniqueConstraint('case_id', 'folder_key', 'round', name='uq_dossier_entry_qc_round'),
        sa.CheckConstraint('round > 0', name='ck_dossier_entry_qc_round_positive'),
        sa.CheckConstraint(
            'reports_total >= 0 AND reports_assessed >= 0 AND error_reports >= 0 '
            'AND total_fields >= 0 AND error_fields >= 0',
            name='ck_dossier_entry_qc_counts_non_neg',
        ),
        sa.CheckConstraint('rate_percent >= 0 AND rate_percent <= 100', name='ck_dossier_entry_qc_rate_range'),
        sa.CheckConstraint(
            '(acknowledged_at IS NULL) = (acknowledged_by_user_id IS NULL)',
            name='ck_dossier_entry_qc_acknowledged',
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_dossier_entry_qc_results_project_id', 'dossier_entry_qc_results', ['project_id'])
    op.create_index('ix_dossier_entry_qc_results_case_id', 'dossier_entry_qc_results', ['case_id'])

    with op.batch_alter_table('project_assignment_history') as batch_op:
        batch_op.add_column(sa.Column('folder_key', sa.String(1024), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('project_assignment_history') as batch_op:
        batch_op.drop_column('folder_key')
    op.drop_index('ix_dossier_entry_qc_results_case_id', table_name='dossier_entry_qc_results')
    op.drop_index('ix_dossier_entry_qc_results_project_id', table_name='dossier_entry_qc_results')
    op.drop_table('dossier_entry_qc_results')
    op.drop_index('uq_dossier_assignments_active', table_name='dossier_assignments')
    op.drop_index('ix_dossier_assignments_user_id', table_name='dossier_assignments')
    op.drop_index('ix_dossier_assignments_case_id', table_name='dossier_assignments')
    op.drop_index('ix_dossier_assignments_project_id', table_name='dossier_assignments')
    op.drop_table('dossier_assignments')
