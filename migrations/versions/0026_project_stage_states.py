"""Chuẩn hóa, Bàn giao theo cả dự án (D5): trạng thái và nhật ký bước của dự án

Revision ID: 0026_project_stage_states
Revises: 0025_dossier_assignments
Create Date: 2026-12-07 23:00:00.000000

Lát XH8 (kế hoạch docs/plans/2026-12-07-giao-viec-theo-bo-ho-so.md, D5). Chuẩn hóa và Bàn giao không còn theo
từng hộp: mỗi dự án một trạng thái cho mỗi bước.

- project_stage_states: trạng thái bước Chuẩn hóa / Bàn giao của dự án (dòng vắng = Chờ).
- project_stage_events: nhật ký chuyển bước của dự án (chỉ ghi thêm).

Chuyển dữ liệu (người dùng chọn 07/12/2026 "tính từ các hộp"): với mỗi dự án và mỗi bước có trạng thái theo hộp
trong case_stage_states: mọi hộp của dự án đều Xong -> Xong (completed_at = lần xong muộn nhất); có hộp đã bắt đầu
(đang làm, xong một phần, trả lại cũ) -> Đang làm (started_at = lần bắt đầu sớm nhất); không thì không ghi (Chờ).
case_stage_states, case_stage_events giữ nguyên để xem lại. Xuống: xóa hai bảng mới.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0026_project_stage_states'
down_revision: Union[str, None] = '0025_dossier_assignments'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Mỗi (dự án, bước) có hộp đã bắt đầu: mọi hộp của dự án đều Xong -> Xong, không thì Đang làm. Viết bằng một câu SQL
# để chạy được cả khi sinh SQL ngoại tuyến (PostgreSQL) lẫn SQLite.
CONVERT_SQL = """
INSERT INTO project_stage_states
    (project_id, stage_key, status, rework_count, started_at, completed_at, created_at, updated_at)
SELECT s.project_id, s.stage_key,
       CASE WHEN COUNT(*) = (SELECT COUNT(*) FROM project_cases c WHERE c.project_id = s.project_id)
                 AND SUM(CASE WHEN s.status = 'done' THEN 0 ELSE 1 END) = 0
            THEN 'done' ELSE 'in_progress' END,
       0,
       MIN(s.started_at),
       CASE WHEN COUNT(*) = (SELECT COUNT(*) FROM project_cases c WHERE c.project_id = s.project_id)
                 AND SUM(CASE WHEN s.status = 'done' THEN 0 ELSE 1 END) = 0
            THEN MAX(s.completed_at) ELSE NULL END,
       CURRENT_TIMESTAMP,
       CURRENT_TIMESTAMP
FROM case_stage_states s
WHERE s.stage_key IN ('normalization', 'handover')
GROUP BY s.project_id, s.stage_key
HAVING SUM(CASE WHEN s.status <> 'pending' THEN 1 ELSE 0 END) > 0
"""


def upgrade() -> None:
    op.create_table(
        'project_stage_states',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('stage_key', sa.String(32), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('assigned_user_id', sa.Integer(), nullable=True),
        sa.Column('rework_count', sa.Integer(), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['assigned_user_id'], ['users.id']),
        sa.CheckConstraint("status IN ('pending', 'in_progress', 'done', 'rejected')",
                           name='ck_project_stage_states_status'),
        sa.CheckConstraint('rework_count >= 0', name='ck_project_stage_states_rework'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'stage_key', name='uq_project_stage_states_project_stage'),
    )
    op.create_index('ix_project_stage_states_project_id', 'project_stage_states', ['project_id'])
    op.create_table(
        'project_stage_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('stage_key', sa.String(32), nullable=False),
        sa.Column('action', sa.String(24), nullable=False),
        sa.Column('from_status', sa.String(16), nullable=True),
        sa.Column('to_status', sa.String(16), nullable=False),
        sa.Column('actor_user_id', sa.Integer(), nullable=True),
        sa.Column('reason', sa.String(500), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_project_stage_events_project_id', 'project_stage_events', ['project_id'])
    op.create_index('ix_project_stage_events_created_at', 'project_stage_events', ['created_at'])

    op.execute(CONVERT_SQL)


def downgrade() -> None:
    op.drop_index('ix_project_stage_events_created_at', table_name='project_stage_events')
    op.drop_index('ix_project_stage_events_project_id', table_name='project_stage_events')
    op.drop_table('project_stage_events')
    op.drop_index('ix_project_stage_states_project_id', table_name='project_stage_states')
    op.drop_table('project_stage_states')
