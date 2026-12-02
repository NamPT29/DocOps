"""TG18: Check nhập liệu chỉ còn một vòng — không còn lấy mẫu/check chéo vòng 2."""
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.database import Base
from server.main import app
from server.models import Project, ProjectCase, ProjectPolicy, Template, User
from server.models_entry_qc import CaseEntryQcResult
from server.services import entry_qc_service, project_policy_service


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'single_round.sqlite3').as_posix()}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def box(db):
    admin = User(username="admin", password="x", role="admin")
    template = Template(name="T", filename="t.xlsx")
    db.add_all([admin, template])
    db.flush()
    project = Project(name="P", root_folder_name="P", template_id=template.id, template_name_snapshot="T",
                      template_filename_snapshot="t.xlsx", case_level=1, report_mode="pdf",
                      created_by_user_id=admin.id)
    db.add(project)
    db.flush()
    case = ProjectCase(project_id=project.id, case_key="001", display_name="001")
    db.add(case)
    db.commit()
    return admin, project, case


def result(project, case, admin, *, round_no=1, passed=True, rate="0"):
    return CaseEntryQcResult(project_id=project.id, case_id=case.id, round=round_no, reports_total=1,
                             reports_assessed=1, error_reports=0, total_fields=1, error_fields=0,
                             rate_percent=Decimal(rate), threshold_percent=Decimal("5"), passed=passed,
                             created_by_user_id=admin.id)


def test_no_round2_routes_remain():
    paths = [getattr(route, "path", "") for route in app.routes]
    assert not [path for path in paths if "round2" in path]


def test_box_passing_the_single_round_moves_on(db, box):
    admin, project, case = box
    assert entry_qc_service.check_entry_qc_gate(db, project.id, case.id)["code"] == "entry_qc_not_finalized"
    db.add(result(project, case, admin))
    db.commit()
    # Trước đây: chặn "entry_qc_round2_required" khi dự án bật vòng 2 (mặc định).
    assert entry_qc_service.check_entry_qc_gate(db, project.id, case.id) == {"blocked": False, "code": None, "message": None}
    # Cột vòng 2 cũ trong chính sách dự án (còn trong CSDL) không còn tác dụng.
    db.add(ProjectPolicy(project_id=project.id, entry_qc_round2_enabled=True))
    db.commit()
    assert entry_qc_service.check_entry_qc_gate(db, project.id, case.id)["blocked"] is False


def test_failed_single_round_still_needs_admin_approval(db, box):
    admin, project, case = box
    db.add(result(project, case, admin, passed=False, rate="9"))
    db.commit()
    assert entry_qc_service.check_entry_qc_gate(db, project.id, case.id)["code"] == "entry_qc_failed"


def test_summary_has_no_round2_and_hides_legacy_round2_rows(db, box):
    admin, project, case = box
    db.add_all([result(project, case, admin), result(project, case, admin, round_no=2, rate="2")])
    db.commit()
    summary = entry_qc_service.get_entry_qc_summary(db, project.id, case.id, {"id": admin.id, "role": "admin"})
    assert "round2" not in summary
    assert [row["round"] for row in summary["rounds"]] == [1]


def test_round2_policy_settings_are_gone():
    assert "sample_rate_percent" not in project_policy_service.POLICY_KEYS
    assert "entry_qc_round2_enabled" not in project_policy_service.POLICY_KEYS
    assert "sample_rate_percent" not in project_policy_service.QC01_DEFAULTS
