"""TG19: dashboard thống kê tiến độ và sản lượng (nhân viên, dự án)."""
from datetime import datetime, timedelta
from decimal import Decimal

import jwt
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.database import Base, get_db, get_utc_now
from server.models import (
    AssignedDocument,
    CaseInputAssignment,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectPolicy,
    ProjectReportUnit,
    Submission,
    SubmissionQualityAssessment,
    Template,
    User,
    UserLoginSession,
)
from server.models_scan import CaseScanPackage
from server.routers import analytics
from server.routers.auth import ALGORITHM, SECRET_KEY
from server.services import analytics_service, workflow_service

NOW = datetime(2026, 11, 15, 0, 0)  # UTC, = 07:00 15/11 giờ Việt Nam
UTC = lambda text: datetime.fromisoformat(text)  # noqa: E731


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'analytics.sqlite3').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _project(db, name, template, admin):
    project = Project(name=name, root_folder_name=name, template_id=template.id, template_name_snapshot="T",
                      template_filename_snapshot="t.xlsx", case_level=1, report_mode="pdf",
                      created_by_user_id=admin.id)
    db.add(project)
    db.flush()
    return project


def _pdf(db, project, case, name, status="active"):
    doc = AssignedDocument(original_filename=name, uuid_filename=f"{project.id}-{case.id}-{name}")
    unit = ProjectReportUnit(project_id=project.id, case_id=case.id, report_key=name, display_name=name)
    db.add_all([doc, unit])
    db.flush()
    db.add(ProjectDocumentAsset(
        project_id=project.id, case_id=case.id, report_unit_id=unit.id, assigned_document_id=doc.id,
        relative_path=f"{case.case_key}/{name}", normalized_relative_path=f"{case.case_key}/{name}",
        original_filename=name, storage_filename=f"s-{project.id}-{case.id}-{name}",
        content_sha256="0" * 64, byte_size=1, status=status,
    ))
    db.flush()
    return doc


def _entry(db, doc, user, status, created_at):
    sub = Submission(data_json="{}", created_by_user_id=user.id, assigned_document_id=doc.id,
                     status=status, created_at=created_at)
    db.add(sub)
    db.flush()
    return sub


@pytest.fixture()
def world(db):
    admin = User(username="admin", password="x", role="admin", full_name="Quản trị")
    hc1 = User(username="hc1", password="x", role="user", full_name="Người nhập 1", account_type="staff")
    hc2 = User(username="hc2", password="x", role="user", full_name="Người kiểm 2")
    sc = User(username="sc", password="x", role="user", full_name="Người scan")
    template = Template(name="T", filename="t.xlsx")
    db.add_all([admin, hc1, hc2, sc, template])
    db.flush()

    a = _project(db, "Dự án A", template, admin)
    b = _project(db, "Dự án B", template, admin)
    c1 = ProjectCase(project_id=a.id, case_key="001", display_name="001")
    c2 = ProjectCase(project_id=a.id, case_key="002", display_name="002")
    c3 = ProjectCase(project_id=b.id, case_key="001", display_name="001")
    db.add_all([c1, c2, c3])
    db.flush()

    a1, a2 = _pdf(db, a, c1, "1.pdf"), _pdf(db, a, c1, "2.pdf")
    a3, a4 = _pdf(db, a, c2, "1.pdf"), _pdf(db, a, c2, "2.pdf")
    _pdf(db, a, c2, "3.pdf")
    _pdf(db, b, c3, "1.pdf")
    removed = _pdf(db, a, c2, "old.pdf", status="replaced")

    s1 = _entry(db, a1, hc1, "completed", UTC("2026-11-10T18:00"))       # VN 11/11 01:00
    s2 = _entry(db, a2, hc1, "pending_review", UTC("2026-11-11T03:00"))  # VN 11/11 10:00
    _entry(db, a3, hc1, "draft", UTC("2026-11-08T17:00"))                # VN 09/11 00:00 -> trong khoảng
    _entry(db, a4, hc1, "pending_input_confirmation", UTC("2026-11-08T16:59"))  # VN 08/11 23:59 -> ngoài
    _entry(db, removed, hc1, "completed", UTC("2026-11-12T03:00"))       # PDF đã thay -> không tính

    db.add_all([
        SubmissionQualityAssessment(submission_id=s1.id, input_user_id=hc1.id, baseline_data_json="{}",
                                    visible_field_count=10, changed_field_count=1, is_error_report=True,
                                    reviewer_user_id=hc2.id, assessed_at=UTC("2026-11-12T02:00")),
        SubmissionQualityAssessment(submission_id=s2.id, input_user_id=hc1.id, baseline_data_json="{}",
                                    visible_field_count=10, changed_field_count=5, reviewer_user_id=hc2.id,
                                    assessed_at=None),
        CaseScanPackage(case_id=c1.id, scanned_by_user_id=sc.id, submitted_by_user_id=admin.id,
                        source_path="x", total_pages=30, total_a4_equivalent=32, status="done",
                        started_at=UTC("2026-11-10T09:00"), finished_at=UTC("2026-11-10T10:00")),
        CaseScanPackage(case_id=c2.id, version=1, scanned_by_user_id=sc.id, submitted_by_user_id=admin.id,
                        source_path="y", total_pages=99, total_a4_equivalent=99, status="failed",
                        started_at=UTC("2026-11-10T09:00")),
        # c2 chưa nhập xong và quá hạn; c1 đã nhập xong nên hạn cũ không tính; giao đã kết thúc bỏ qua.
        CaseInputAssignment(project_id=a.id, case_id=c2.id, user_id=hc1.id, due_at=UTC("2026-11-01T00:00")),
        CaseInputAssignment(project_id=a.id, case_id=c1.id, user_id=hc1.id, due_at=UTC("2026-11-01T00:00")),
        CaseInputAssignment(project_id=b.id, case_id=c3.id, user_id=hc2.id, due_at=UTC("2026-11-01T00:00"),
                            ended_at=UTC("2026-11-02T00:00")),
        ProjectPolicy(project_id=a.id, error_threshold_percent=Decimal("3")),
    ])
    db.commit()
    workflow_service.configure_workflow(db, project_id=a.id, enabled_stage_keys=["data_entry", "entry_qc"],
                                        members={}, actor_user_id=admin.id)
    return {"admin": admin, "hc1": hc1, "hc2": hc2, "sc": sc, "a": a, "b": b, "c1": c1, "c2": c2}


def dashboard(db, **kwargs):
    kwargs.setdefault("start", "2026-11-09")
    kwargs.setdefault("end", "2026-11-15")
    return analytics_service.get_dashboard(db, now=NOW, **kwargs)


def test_kpi_counts_only_active_pdfs_and_vn_day_range(db, world):
    data = dashboard(db)
    kpi = data["kpi"]
    assert data["range"] == {"start": "2026-11-09", "end": "2026-11-15", "days": 7}
    assert kpi["pdf_total"] == 6
    assert kpi["entered_total"] == 4
    assert kpi["entered_percent"] == 66.67
    assert kpi["completed_total"] == 1
    assert kpi["pending_review"] == 1
    assert kpi["awaiting_input_confirmation"] == 1
    assert kpi["entered_in_range"] == 3          # bản lúc 23:59 ngày 08/11 giờ VN nằm ngoài khoảng
    assert kpi["reviewed_in_range"] == 1         # bản chưa kiểm xong (assessed_at trống) không tính
    assert kpi["error_rate_percent"] == 10.0
    assert kpi["error_threshold_percent"] == 3.0  # ngưỡng chặt nhất trong các dự án
    # Lát T6: bước Scan đã bỏ; gói scan cũ còn trong CSDL không được tính.
    assert "scan_pages_in_range" not in kpi
    assert kpi["overdue_boxes"] == 1
    assert kpi["boxes_total"] == 3
    assert kpi["active_staff"] == 2              # người chỉ có gói scan cũ không còn tính là đang làm


def test_daily_series_buckets_by_vietnam_day(db, world):
    daily = {row["date"]: row for row in dashboard(db)["daily"]}
    assert list(daily) == [f"2026-11-{day:02d}" for day in range(9, 16)]
    assert daily["2026-11-09"]["entered"] == 1
    assert daily["2026-11-10"]["entered"] == 0
    assert daily["2026-11-11"]["entered"] == 2
    assert daily["2026-11-12"]["reviewed"] == 1
    assert daily["2026-11-10"] == {"date": "2026-11-10", "entered": 0, "reviewed": 0}, "không còn trang scan"
    assert sum(row["entered"] for row in daily.values()) == 3


def test_staff_productivity(db, world):
    staff = {row["username"]: row for row in dashboard(db)["staff"]}
    hc1, hc2 = staff["hc1"], staff["hc2"]
    assert (hc1["entered"], hc1["active_days"], hc1["entered_per_day"]) == (3, 2, 1.5)
    assert (hc1["assessed_entries"], hc1["error_entries"], hc1["error_rate_percent"]) == (1, 1, 10.0)
    assert (hc1["open_boxes"], hc1["overdue_boxes"]) == (2, 1)
    assert hc1["name"] == "Người nhập 1" and hc1["account_type"] == "staff"
    assert (hc2["reviewed"], hc2["entered"], hc2["error_rate_percent"], hc2["open_boxes"]) == (1, 0, None, 0)
    # Lát T6: người scan và người nộp gói scan cũ không còn trong bảng sản lượng.
    assert "sc" not in staff and "admin" not in staff
    assert not [key for row in staff.values() for key in row if key.startswith("scan")]
    assert [row["username"] for row in dashboard(db)["staff"]][0] == "hc1"


def test_stages_and_project_rows(db, world):
    data = dashboard(db)
    stages = {row["key"]: row for row in data["stages"]}
    assert list(stages) == ["data_entry", "entry_qc"]
    assert stages["data_entry"]["counts"] == {"done": 1, "in_progress": 1, "pending": 0, "rejected": 0}
    assert stages["entry_qc"]["counts"] == {"done": 0, "in_progress": 1, "pending": 1, "rejected": 0}
    assert (stages["data_entry"]["backlog"], stages["entry_qc"]["backlog"]) == (1, 1)
    assert data["bottleneck"] == "Nhập liệu"
    rows = {row["name"]: row for row in data["project_rows"]}
    a, b = rows["Dự án A"], rows["Dự án B"]
    assert (a["pdf_total"], a["entered"], a["completed"], a["entered_percent"]) == (5, 4, 1, 80.0)
    assert (a["error_rate_percent"], a["error_threshold_percent"], a["boxes_total"]) == (10.0, 3.0, 2)
    assert (b["pdf_total"], b["entered"], b["entered_percent"], b["error_rate_percent"]) == (1, 0, 0.0, None)
    assert b["error_threshold_percent"] == 5.0
    assert b["bottleneck"] is None


def test_project_filter(db, world):
    data = dashboard(db, project_id=world["b"].id)
    assert [row["name"] for row in data["project_rows"]] == ["Dự án B"]
    assert {row["name"] for row in data["projects"]} == {"Dự án A", "Dự án B"}
    assert data["kpi"]["pdf_total"] == 1
    assert data["kpi"]["entered_total"] == 0
    assert data["kpi"]["overdue_boxes"] == 0
    assert data["staff"] == []
    with pytest.raises(HTTPException) as missing:
        dashboard(db, project_id=999)
    assert missing.value.status_code == 404


def test_range_validation_and_default():
    today = datetime(2026, 12, 2).date()
    start, end = analytics_service.resolve_range(None, None, today=today)
    assert (start.isoformat(), end.isoformat()) == ("2026-11-03", "2026-12-02")
    for bad in [("2026-11-10", "2026-11-09"), ("2025-01-01", "2026-01-02"), ("2026-13-01", None), ("x", "y")]:
        with pytest.raises(HTTPException) as error:
            analytics_service.resolve_range(*bad, today=today)
        assert error.value.status_code == 400
    start, end = analytics_service.resolve_range("2025-01-02", "2026-01-02", today=today)
    assert (end - start).days + 1 == 366


def test_default_range_uses_vietnam_today(db, world):
    # 17:30 UTC ngày 14/11 đã là 15/11 giờ Việt Nam.
    data = analytics_service.get_dashboard(db, now=UTC("2026-11-14T17:30"))
    assert data["range"]["end"] == "2026-11-15"


def _token(db, user):
    login = UserLoginSession(session_id=f"s-{user.id}", user_id=user.id, browser_id=f"b-{user.id}",
                             expires_at=get_utc_now() + timedelta(minutes=10))
    db.add(login)
    db.commit()
    return {"Authorization": "Bearer " + jwt.encode({"sub": str(user.id), "sid": login.session_id},
                                                    SECRET_KEY, algorithm=ALGORITHM)}


def test_endpoint_is_admin_only_and_validates(db, world):
    app = FastAPI()
    app.include_router(analytics.router)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    admin, user = _token(db, world["admin"]), _token(db, world["hc1"])

    assert client.get("/api/analytics/dashboard").status_code == 401
    assert client.get("/api/analytics/dashboard", headers=user).status_code == 403
    ok = client.get("/api/analytics/dashboard?start=2000-01-01&end=2000-01-07", headers=admin)
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "ok"
    assert body["data"]["range"]["days"] == 7
    assert body["data"]["kpi"]["pdf_total"] == 6
    assert body["data"]["kpi"]["entered_in_range"] == 0
    bad = client.get("/api/analytics/dashboard?start=2026-11-10&end=2026-11-01", headers=admin)
    assert bad.status_code == 400
    assert client.get("/api/analytics/dashboard?project_id=999", headers=admin).status_code == 404
