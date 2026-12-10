"""Cài đặt dự án có Cách đọc OCR gợi ý (ưu tiên lớp chữ PDF hay luôn đọc ảnh)

Revision ID: 0030_project_policy_ocr_read_mode
Revises: 0029_project_policy_default_year
Create Date: 2026-12-10 12:00:00.000000

Lát OB5 (người dùng 10/12/2026): admin chọn cho từng dự án cách đọc OCR gợi ý: "text_layer" (ưu tiên lớp chữ PDF
do máy scan tạo, thiếu mới đọc ảnh; như trước) hoặc "image" (luôn đọc ảnh bằng Tesseract, có VietOCR thì đọc lại
dòng số và dòng ngày).

- project_policies.ocr_read_mode: có thể trống (trống = mặc định "text_layer", dòng cũ trống).

Xuống: xóa cột (giá trị đã chọn mất theo).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0030_project_policy_ocr_read_mode'
down_revision: Union[str, None] = '0029_project_policy_default_year'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('project_policies') as batch:
        batch.add_column(sa.Column('ocr_read_mode', sa.String(length=20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('project_policies') as batch:
        batch.drop_column('ocr_read_mode')
