"""Cài đặt dự án có Mã phông, Tên phông, Mục lục số

Revision ID: 0028_project_policy_fonds
Revises: 0027_pdf_folder_removal
Create Date: 2026-12-08 10:00:00.000000

Lát MB1 (người dùng chọn 08/12/2026). Mục lục tạo từ bìa (QC-16) cần Mã phông, Tên phông, Mục lục số, nhưng
bìa để trống các ô này: lấy từ Cài đặt dự án, áp cho mọi hồ sơ của dự án.

- project_policies.fonds_code, fonds_name, catalog_number: có thể trống (dòng cũ trống).

Xuống: xóa ba cột (giá trị đã nhập mất theo).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0028_project_policy_fonds'
down_revision: Union[str, None] = '0027_pdf_folder_removal'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('project_policies') as batch:
        batch.add_column(sa.Column('fonds_code', sa.String(50), nullable=True))
        batch.add_column(sa.Column('fonds_name', sa.String(255), nullable=True))
        batch.add_column(sa.Column('catalog_number', sa.String(50), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('project_policies') as batch:
        batch.drop_column('catalog_number')
        batch.drop_column('fonds_name')
        batch.drop_column('fonds_code')
