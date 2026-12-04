"""Bộ bước thử cho phần chung của máy trạng thái quy trình (lát T1).

Quy trình thật chỉ còn 4 bước (Nhập liệu, Check nhập liệu, Chuẩn hóa, Bàn giao); hai bước
nhập/kiểm tính từ dữ liệu nhập liệu nên không có bước "làm" + bước "kiểm" nào chuyển tay.
Máy trạng thái vẫn hỗ trợ cặp đó (trả lại, nguyên tắc bốn mắt, bước liền trước), nên test
phần chung chèn thêm ba bước thử đứng trước Nhập liệu. Không dùng trong mã chạy thật.
"""
import pytest

from server.services import workflow_engine as engine

EXTRA_STAGES = (
    engine.StageDef("sort", "Phân loại", "work"),
    engine.StageDef("prep", "Chuẩn bị", "work"),
    engine.StageDef("prep_qc", "Kiểm chuẩn bị", "qc", reviews="prep"),
)


def install_extra_stages(monkeypatch):
    catalog = EXTRA_STAGES + engine.STAGE_CATALOG
    monkeypatch.setattr(engine, "STAGE_CATALOG", catalog)
    monkeypatch.setattr(engine, "STAGES_BY_KEY", {stage.key: stage for stage in catalog})
    monkeypatch.setattr(engine, "STAGE_KEYS", tuple(stage.key for stage in catalog))


@pytest.fixture()
def extra_stages(monkeypatch):
    install_extra_stages(monkeypatch)
