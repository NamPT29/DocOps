"""remove catalogue boxes awaiting PDF

Revision ID: 0023_remove_catalog_placeholder_boxes
Revises: 0022_remove_export_profile
Create Date: 2026-12-07 10:00:00.000000

Bỏ luồng "nhập mục lục trước, tải PDF sau" (lát X1, người dùng duyệt 07/12/2026): mục lục chỉ nhận
hộp đã có thư mục PDF trong dự án, nên không còn hộp "Chờ PDF" (khóa ``::muc-luc/nam-<năm>/hop-N``,
hoặc ``::muc-luc/hop-N`` từ trước cột Năm).

Lên: xóa các hộp chờ PDF chưa có đơn vị báo cáo/PDF nào, cùng mọi dòng gắn với chúng (dòng mục lục,
trạng thái/nhật ký quy trình, phân công, kết quả check nhập). Dòng mục lục mất theo: tải PDF của hộp
rồi nhập lại file mục lục. Hộp chờ PDF (nếu có) đã có PDF thì giữ nguyên, không đụng.

Xuống: không khôi phục được dữ liệu đã xóa; không làm gì.
"""
from typing import Sequence, Union

from alembic import op


revision: str = '0023_remove_catalog_placeholder_boxes'
down_revision: Union[str, None] = '0022_remove_export_profile'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PLACEHOLDER_CASES = (
    "SELECT id FROM project_cases WHERE case_key LIKE '::muc-luc/%' "
    "AND id NOT IN (SELECT case_id FROM project_report_units) "
    "AND id NOT IN (SELECT case_id FROM project_document_assets)"
)
# Bảng có cột case_id trỏ project_cases (xóa trước hộp, theo thứ tự khóa ngoại).
CASE_TABLES = (
    'arrangement_dossiers',
    'case_stage_events',
    'case_stage_states',
    'case_input_assignments',
    'project_assignment_history',
    'case_entry_qc_results',
    'project_pdf_deletion_audit',
)


def upgrade() -> None:
    op.execute(
        "DELETE FROM case_entry_qc_sample_items WHERE sampling_id IN "
        f"(SELECT id FROM case_entry_qc_samplings WHERE case_id IN ({PLACEHOLDER_CASES}))"
    )
    op.execute(f"DELETE FROM case_entry_qc_samplings WHERE case_id IN ({PLACEHOLDER_CASES})")
    for table in CASE_TABLES:
        op.execute(f"DELETE FROM {table} WHERE case_id IN ({PLACEHOLDER_CASES})")
    op.execute(
        f"DELETE FROM project_cases WHERE id IN (SELECT id FROM ({PLACEHOLDER_CASES}) AS placeholder_cases)"
    )


def downgrade() -> None:
    """Dữ liệu đã xóa không khôi phục được."""
