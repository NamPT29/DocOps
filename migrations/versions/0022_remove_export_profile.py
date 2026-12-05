"""remove project export profile

Revision ID: 0022_remove_export_profile
Revises: 0021_remove_scan_stages
Create Date: 2026-12-05 16:00:00.000000

Bỏ hồ sơ xuất Khối Đảng (DANG-HD40), quyết định của người dùng 05/12/2026: hệ thống chỉ xuất
theo chuẩn Khối Nhà nước (NN-SIP), nên cài đặt "Chuẩn xuất" của dự án không còn gì để chọn.

Lên: xóa ràng buộc ck_project_policies_export_profile và cột project_policies.export_profile.
Giá trị đã lưu trong cột mất theo; chúng chưa từng có tác dụng (đóng gói luôn xuất NN-SIP).
SQLite dựng lại bảng project_policies: không bảng nào tham chiếu tới nó.

Xuống: tạo lại cột rỗng và ràng buộc đúng như ở 0008.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0022_remove_export_profile'
down_revision: Union[str, None] = '0021_remove_scan_stages'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = 'project_policies'
COLUMN = 'export_profile'
CHECK = 'ck_project_policies_export_profile'


def upgrade() -> None:
    with op.batch_alter_table(TABLE) as batch_op:
        batch_op.drop_constraint(CHECK, type_='check')
        batch_op.drop_column(COLUMN)


def downgrade() -> None:
    with op.batch_alter_table(TABLE) as batch_op:
        batch_op.add_column(sa.Column(COLUMN, sa.String(16), nullable=True))
        batch_op.create_check_constraint(CHECK, "export_profile IN ('NN-SIP', 'DANG-HD40')")
