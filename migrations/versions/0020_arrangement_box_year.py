"""arrangement box year

Revision ID: 0020_arrangement_box_year
Revises: 0019_payroll_periods
Create Date: 2026-12-03 10:00:00.000000

Mục lục chỉnh lý có cột Năm: hộp đánh số lại từ 001 mỗi năm, nên một hộp là (năm, hộp) và
khóa của hồ sơ trong mục lục là (dự án, năm, hộp, hồ sơ, hậu tố).

- Thêm cột arrangement_dossiers.box_year, có thể trống.
- Điền năm cho các dòng cũ từ thư mục của hộp: thư mục ngay trên thư mục hộp là năm 4 chữ số
  (khóa hộp "1997/001"). Hộp chưa có thư mục scan (khóa "::muc-luc/hop-N") để trống; lần nhập
  mục lục có cột Năm sau đó sẽ gán năm.
- Thay ràng buộc duy nhất cũ (không có năm) bằng ràng buộc có năm. SQLite dựng lại bảng
  arrangement_dossiers: không bảng nào tham chiếu tới nó nên không kéo theo xóa dữ liệu.
"""
import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0020_arrangement_box_year'
down_revision: Union[str, None] = '0019_payroll_periods'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_KEY = 'uq_arrangement_dossiers_key'
NEW_KEY = 'uq_arrangement_dossiers_year_key'
OLD_COLUMNS = ['project_id', 'box_number', 'dossier_number', 'dossier_suffix']
NEW_COLUMNS = ['project_id', 'box_year', 'box_number', 'dossier_number', 'dossier_suffix']
FIRST_VALID_YEAR = 1945


def _year_of_box_folder(case_key):
    """Year folder right above the box folder ("1997/001" -> 1997), else None."""
    key = str(case_key or '')
    if key.startswith('::'):
        return None
    parts = [part for part in key.replace('\\', '/').split('/') if part]
    if len(parts) < 2 or not re.fullmatch(r'\d{4}', parts[-2]):
        return None
    year = int(parts[-2])
    return year if year >= FIRST_VALID_YEAR else None


def upgrade() -> None:
    op.add_column('arrangement_dossiers', sa.Column('box_year', sa.Integer(), nullable=True))

    if op.get_context().dialect.name == 'postgresql':
        # Một câu SQL, chạy được cả khi sinh SQL ngoại tuyến (không đọc dữ liệu về Python).
        op.execute(
            "UPDATE arrangement_dossiers SET box_year = "
            "CAST(substring(c.case_key from '(?:^|/)([0-9]{4})/[^/]+$') AS INTEGER) "
            "FROM project_cases c "
            "WHERE c.id = arrangement_dossiers.case_id "
            "AND c.case_key NOT LIKE '::%' "
            "AND substring(c.case_key from '(?:^|/)([0-9]{4})/[^/]+$') IS NOT NULL "
            f"AND CAST(substring(c.case_key from '(?:^|/)([0-9]{{4}})/[^/]+$') AS INTEGER) >= {FIRST_VALID_YEAR}"
        )
    else:
        _backfill_in_python(op.get_bind())

    with op.batch_alter_table('arrangement_dossiers') as batch_op:
        batch_op.drop_constraint(OLD_KEY, type_='unique')
        batch_op.create_unique_constraint(NEW_KEY, NEW_COLUMNS)


def _backfill_in_python(connection) -> None:
    rows = connection.execute(sa.text(
        'SELECT d.id, c.case_key FROM arrangement_dossiers d '
        'JOIN project_cases c ON c.id = d.case_id'
    )).fetchall()
    for dossier_id, case_key in rows:
        year = _year_of_box_folder(case_key)
        if year is not None:
            connection.execute(
                sa.text('UPDATE arrangement_dossiers SET box_year = :year WHERE id = :id'),
                {'year': year, 'id': dossier_id},
            )


def downgrade() -> None:
    with op.batch_alter_table('arrangement_dossiers') as batch_op:
        batch_op.drop_constraint(NEW_KEY, type_='unique')
        batch_op.create_unique_constraint(OLD_KEY, OLD_COLUMNS)
        batch_op.drop_column('box_year')
