"""remove arrangement, scan, scan_qc stages and scan tables

Revision ID: 0021_remove_scan_stages
Revises: 0020_arrangement_box_year
Create Date: 2026-12-04 15:00:00.000000

Thu hẹp phạm vi (lát T1, quyết định 04/12/2026): hệ thống chỉ giữ Nhập liệu, Check nhập liệu,
Chuẩn hóa, Bàn giao. Bỏ hẳn ba bước Chỉnh lý (arrangement), Scan (scan), Check scan (scan_qc).

Lên:
- Xóa cấu hình bước, thành viên bước, trạng thái và nhật ký chuyển bước của ba bước đó.
- Xóa bảng gói scan (case_scan_files, case_scan_packages) và sổ giao nhận hồ sơ giấy
  (case_paper_handoffs); tính năng dùng chúng đã gỡ ở các lát T2, T3, T6.
- Mục lục chỉnh lý (arrangement_dossiers, arrangement_imports) VẪN GIỮ: là nguồn thông tin hồ sơ
  cho Chuẩn hóa và Bàn giao.

Xuống: tạo lại ba bảng rỗng đúng như ở 0011, 0012, 0016. Dữ liệu đã xóa KHÔNG lấy lại được;
hãy sao lưu cơ sở dữ liệu trước khi nâng.
"""
import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op


revision: str = '0021_remove_scan_stages'
down_revision: Union[str, None] = '0020_arrangement_box_year'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

REMOVED_STAGES = ('arrangement', 'scan', 'scan_qc')
STAGE_TABLES = ('case_stage_events', 'case_stage_states', 'project_stage_members', 'project_stages')
# Thứ tự xóa: bảng tham chiếu tới bảng khác trước.
DROPPED_TABLES = ('case_scan_files', 'case_scan_packages', 'case_paper_handoffs')
# Các migration đã tạo ba bảng trên; bước xuống chạy lại đúng phần tạo bảng của chúng.
RECREATED_BY = ('0011_scan_packages', '0012_scan_catalog_match', '0016_case_paper_handoffs')


def upgrade() -> None:
    keys = ", ".join(f"'{key}'" for key in REMOVED_STAGES)
    for table in STAGE_TABLES:
        op.execute(f"DELETE FROM {table} WHERE stage_key IN ({keys})")
    for table in DROPPED_TABLES:
        op.drop_table(table)


def _revision_module(name):
    path = Path(__file__).resolve().with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"_docops_migration_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def downgrade() -> None:
    for name in RECREATED_BY:
        _revision_module(name).upgrade()
