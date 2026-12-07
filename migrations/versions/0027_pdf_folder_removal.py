"""Cập nhật PDF từ folder gốc: xóa PDF không còn trong folder, giữ công của bản nhập bị xóa

Revision ID: 0027_pdf_folder_removal
Revises: 0026_project_stage_states
Create Date: 2026-12-07 23:30:00.000000

Lát XH11 (người dùng chọn 07/12/2026). Admin cập nhật PDF từ folder gốc: PDF có trong dự án nhưng không còn trong
folder thì xóa hẳn (Admin đồng ý danh sách trước), kể cả bản nhập của nó, nhưng công của người nhập / người kiểm vẫn
tính ở trang Thống kê.

- project_upload_sessions.removal_asset_ids_json: id các PDF sẽ xóa, tính lúc mở phiên tải (lúc có đủ manifest).
- removed_work_credits: công của từng bản nhập bị xóa (người nhập, lúc nhập, người kiểm, lúc kiểm, số ô, ô sửa).

Xuống: xóa bảng và cột mới (công đã lưu mất theo).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0027_pdf_folder_removal'
down_revision: Union[str, None] = '0026_project_stage_states'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('project_upload_sessions') as batch:
        batch.add_column(sa.Column('removal_asset_ids_json', sa.Text(), nullable=True))
    op.create_table(
        'removed_work_credits',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('relative_path', sa.String(1024), nullable=False),
        sa.Column('submission_status', sa.String(32), nullable=True),
        sa.Column('input_user_id', sa.Integer(), nullable=True),
        sa.Column('entered_at', sa.DateTime(), nullable=True),
        sa.Column('assessed_input_user_id', sa.Integer(), nullable=True),
        sa.Column('reviewer_user_id', sa.Integer(), nullable=True),
        sa.Column('assessed_at', sa.DateTime(), nullable=True),
        sa.Column('visible_field_count', sa.Integer(), nullable=True),
        sa.Column('changed_field_count', sa.Integer(), nullable=True),
        sa.Column('is_error_report', sa.Boolean(), nullable=True),
        sa.Column('removed_by_user_id', sa.Integer(), nullable=True),
        sa.Column('removed_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['input_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['assessed_input_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['reviewer_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['removed_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_removed_work_credits_project_id', 'removed_work_credits', ['project_id'])
    op.create_index('ix_removed_work_credits_input_user_id', 'removed_work_credits', ['input_user_id'])
    op.create_index('ix_removed_work_credits_reviewer_user_id', 'removed_work_credits', ['reviewer_user_id'])


def downgrade() -> None:
    op.drop_index('ix_removed_work_credits_reviewer_user_id', table_name='removed_work_credits')
    op.drop_index('ix_removed_work_credits_input_user_id', table_name='removed_work_credits')
    op.drop_index('ix_removed_work_credits_project_id', table_name='removed_work_credits')
    op.drop_table('removed_work_credits')
    with op.batch_alter_table('project_upload_sessions') as batch:
        batch.drop_column('removal_asset_ids_json')
