"""Cài đặt dự án có Năm của hồ sơ (khi thư mục không có thư mục Năm)

Revision ID: 0029_project_policy_default_year
Revises: 0028_project_policy_fonds
Create Date: 2026-12-08 18:00:00.000000

Lát SN8 (người dùng 08/12/2026): dự án tải lên theo <Hộp>/<Hồ sơ>, không có thư mục Năm, thì Kế hoạch đổi tên báo
"Không đọc được năm". Admin nhập Năm của hồ sơ trong Cài đặt dự án; chỉ dùng khi thư mục không có Năm.

- project_policies.default_year: có thể trống (dòng cũ trống).

Xuống: xóa cột (giá trị đã nhập mất theo).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0029_project_policy_default_year'
down_revision: Union[str, None] = '0028_project_policy_fonds'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('project_policies') as batch:
        batch.add_column(sa.Column('default_year', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('project_policies') as batch:
        batch.drop_column('default_year')
