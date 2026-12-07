"""TG18: Check nhập liệu chỉ còn một vòng — không còn lấy mẫu/check chéo vòng 2.

Từ XH5 Check nhập tính theo bộ hồ sơ: tính, chốt, cổng đi theo bộ ở tests/test_dossier_entry_qc.py.
"""
from server.main import app
from server.models import ProjectPolicy
from server.services import project_policy_service


def test_no_round2_routes_remain():
    # app.routes không liệt kê route của router con (FastAPI bọc lại), nên đọc bảng đường dẫn OpenAPI.
    paths = app.openapi()["paths"]
    assert "/api/projects/{project_id}/workflow/dossiers/entry-qc/finalize" in paths  # bảng không rỗng
    assert not [path for path in paths if "round2" in path]
    # Cột vòng 2 cũ trong chính sách dự án đã xóa (migration 0024, lát X2).
    assert "entry_qc_round2_enabled" not in ProjectPolicy.__table__.columns
    assert "sample_rate_percent" not in ProjectPolicy.__table__.columns


def test_round2_policy_settings_are_gone():
    assert "sample_rate_percent" not in project_policy_service.POLICY_KEYS
    assert "entry_qc_round2_enabled" not in project_policy_service.POLICY_KEYS
    assert "sample_rate_percent" not in project_policy_service.QC01_DEFAULTS
