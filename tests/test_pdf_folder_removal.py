"""XH11: Admin cập nhật PDF từ folder gốc; PDF không còn trong folder thì xóa khỏi dự án.

Người dùng chọn 07/12/2026: xóa hẳn (kể cả bản nhập) nhưng giữ mọi số liệu công nhân viên ở Thống kê; hiện danh sách,
Admin đồng ý mới xóa; bộ đã chốt Check nhập bị rút file thì chặn; bộ còn PDF khác thì người giữ giữ nguyên, bộ hết PDF
thì thu hồi (XH10); hộp không còn PDF thì ẩn.
"""

import hashlib
from datetime import datetime

import pytest
from sqlalchemy import text

from server.database import get_utc_now
from server.models import (
    AssignedDocument,
    DossierAssignment,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectPdfDeletionAudit,
    RemovedWorkCredit,
    Submission,
    SubmissionQualityAssessment,
)
from server.routers.project_uploads import ProjectUploadFinalizeRequest, api_finalize_project_upload_session
from server.services import analytics_service, workflow_service
from server.services.dossier_lock_service import LOCKED_CODE
from server.services.project_upload_service import (
    create_or_resume_upload_session,
    get_upload_session,
    write_upload_chunk,
)
from tests.test_dossier_entry_qc import (  # noqa: F401
    BOX4, D07, D08, _actor, _code, _finalize, _hold_input, _input_status, _submit, w,
)

NOW = datetime(2026, 12, 7, 3, 0)


@pytest.fixture()
def db(tmp_path):
    """Như fixture db chung nhưng bật khóa ngoại SQLite (AGENTS.md bài học 4): xóa bản nhập / PDF phải đúng thứ tự."""
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    from server.database import Base

    engine = create_engine(f"sqlite:///{(tmp_path / 'fk.sqlite3').as_posix()}",
                           connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr("server.routers.project_uploads.enforce_heavy_api_rate_limit", lambda *a, **k: None)


def _folder(db, w, *, without=(), extra=()):
    """Manifest của folder gốc: mọi PDF đang dùng trừ ``without`` (tên trong w["assets"]), cộng file mới."""
    skip = {w["assets"][name].id for name in without}
    items = [{"relative_path": asset.relative_path, "size": asset.byte_size, "sha256": asset.content_sha256,
              "last_modified": "1787247000000"}
             for asset in db.query(ProjectDocumentAsset).filter_by(project_id=w["project"].id, status="active")
             if asset.id not in skip]
    items += [{"relative_path": path, "size": len(content), "sha256": hashlib.sha256(content).hexdigest(),
               "last_modified": "1787247000000"} for path, content in extra]
    return items


def _open(db, w, key, **kwargs):
    return create_or_resume_upload_session(db, project_id=w["project"].id, created_by_user_id=w["admin"].id,
                                           client_session_key=key, raw_items=_folder(db, w, **kwargs))


def _finish(db, w, session, *, confirm, extra=()):
    contents = dict(extra)
    for item in session["files"]:
        write_upload_chunk(db, session_id=session["id"], file_id=item["file_id"], offset=0,
                           chunk=contents[item["relative_path"]])
    request = ProjectUploadFinalizeRequest(confirm_removal=True) if confirm else None
    return api_finalize_project_upload_session(session["id"], request, current_user=_actor(w["admin"]),
                                               db=db)["session"]


def _assess(db, w, submission, *, reviewer, total, errors, at):
    row = db.query(SubmissionQualityAssessment).filter_by(submission_id=submission.id).one()
    row.reviewer_user_id, row.assessed_at = reviewer.id, at
    row.visible_field_count, row.changed_field_count = total, errors
    db.commit()


def test_removal_needs_admin_consent_and_deletes_pdf_with_entries(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
    stored = tmp_path / w["assets"]["c"].storage_filename
    stored.write_bytes(b"%PDF-c")
    _hold_input(db, w, D08)
    submission_id = _submit(db, w, "c", total=20, errors=1).id
    document_id = w["assets"]["c"].assigned_document_id

    session = _open(db, w, "rut-c", without=["c"])
    assert session["requested_files"] == 0
    assert session["removal"] == {
        "pdf_count": 1, "pdf_with_entries": 1, "submission_count": 1, "box_count": 0, "boxes": [],
        "emptied_dossier_count": 1, "emptied_dossiers": ["2020 / Hộp 3 / Hồ sơ 0008"],
        "partial_dossier_count": 0, "partial_dossiers": [],
    }
    assert get_upload_session(db, session_id=session["id"])["removal"]["pdf_count"] == 1, "mở lại phiên vẫn thấy"

    error = _code(lambda: _finish(db, w, session, confirm=False))
    assert error == (409, "removal_not_confirmed")
    db.rollback()
    assert db.get(ProjectDocumentAsset, w["assets"]["c"].id) is not None and stored.is_file(), "chưa đồng ý: giữ"

    result = _finish(db, w, session, confirm=True)
    assert (result["removed_pdfs"], result["removed_submissions"], result["removed_files_left"]) == (1, 1, 0)
    assert db.query(ProjectDocumentAsset).filter_by(relative_path="2020/003/0008/c.pdf").count() == 0
    assert db.get(AssignedDocument, document_id) is None
    db.expire_all()
    assert db.get(Submission, submission_id) is None
    assert db.query(SubmissionQualityAssessment).filter_by(submission_id=submission_id).count() == 0
    assert not stored.exists(), "file trên máy chủ bị xóa"
    audit = db.query(ProjectPdfDeletionAudit).one()
    assert (audit.relative_path, audit.deleted_by_user_id) == ("2020/003/0008/c.pdf", w["admin"].id)
    credit = db.query(RemovedWorkCredit).one()
    assert (credit.relative_path, credit.input_user_id, credit.visible_field_count, credit.changed_field_count,
            credit.removed_by_user_id) == ("2020/003/0008/c.pdf", w["nhap"].id, 20, 1, w["admin"].id)
    # Bộ 0008 hết PDF: thu hồi cả hai vai, người nhập thấy đã bị thu hồi (XH10).
    assert db.query(DossierAssignment).filter_by(folder_key=D08, ended_at=None).count() == 0
    assert [item["folder_key"] for item in _input_status(db, w)["revoked"]] == [D08]
    # Bộ khác giữ nguyên.
    assert {asset.relative_path for asset in db.query(ProjectDocumentAsset)} == {
        "2020/003/0007/a.pdf", "2020/003/0007/b.pdf", "2020/003/0007/bia.pdf", "2020/004/d.pdf"}
    # Người dùng 08/12/2026 ("Nhập 12/69" dù dự án còn 12 PDF): đơn vị báo cáo của PDF đã xóa không còn tính vào mẫu.
    from server.repositories.workflow_repository import WorkflowRepository
    from server.services.project_service import list_projects

    metrics = list_projects(db, current_user=_actor(w["admin"]))[0]["metrics"]
    assert (metrics["total_pdfs"], metrics["required_reports"]) == (4, 4)
    progress = WorkflowRepository(db).entry_progress_by_case(w["project"].id)
    assert progress[w["box3"].id]["report_total"] == 3, "hộp 3 còn 3 PDF (a, b, bìa)"


def test_dossier_keeping_other_pdfs_keeps_its_holder(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    _hold_input(db, w, D07)
    extra = [("2020/003/0007/moi.pdf", b"%PDF-moi")]
    session = _open(db, w, "rut-b", without=["b"], extra=extra)
    assert session["removal"]["partial_dossiers"] == ["2020 / Hộp 3 / Hồ sơ 0007"]
    assert session["removal"]["emptied_dossier_count"] == 0
    result = _finish(db, w, session, confirm=True, extra=extra)
    assert (result["imported_files"], result["removed_pdfs"], result["removed_submissions"]) == (1, 1, 0)
    assert result["released_dossiers"] == {"dossier_removed": 0, "pdf_replaced": 0}
    assert {row.role for row in db.query(DossierAssignment).filter_by(folder_key=D07, ended_at=None)} == {
        "input", "reviewer"}
    assert _input_status(db, w)["revoked"] == []
    assert db.query(RemovedWorkCredit).count() == 0, "PDF chưa có bản nhập: không có công để giữ"


def test_box_without_pdf_is_hidden_from_workflow(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    session = _open(db, w, "rut-hop4", without=["d"])
    assert (session["removal"]["box_count"], session["removal"]["boxes"]) == (1, ["2020 / Hộp 4"])
    assert session["removal"]["emptied_dossiers"] == ["2020 / Hộp 4"]
    _finish(db, w, session, confirm=True)
    overview = workflow_service.get_overview(db, project_id=w["project"].id)
    assert overview["cases_total"] == 1
    assert [case.case_key for case in workflow_service.case_status_matrix(db, project_id=w["project"].id)[1]] == [
        "2020/003"]
    assert db.get(ProjectCase, w["box4"].id) is not None, "dòng hộp giữ lại cho lịch sử"


def test_finalized_dossier_losing_a_pdf_blocks_the_update(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    late = _open(db, w, "rut-c", without=["c"])  # mở phiên khi bộ 0008 chưa chốt
    _submit(db, w, "a", total=50, errors=0)
    _submit(db, w, "b", total=50, errors=0)
    _finalize(db, w, D07, w["kiem"])
    error = _code(lambda: _open(db, w, "rut-b", without=["b"]))
    assert error == (409, LOCKED_CODE)
    db.rollback()
    assert db.get(ProjectDocumentAsset, w["assets"]["b"].id) is not None
    # Bộ được chốt sau khi mở phiên: hoàn tất cũng chặn.
    _submit(db, w, "c", total=10, errors=0)
    _finalize(db, w, D08, w["kiem"])
    assert _code(lambda: _finish(db, w, late, confirm=True)) == (409, LOCKED_CODE)
    db.rollback()
    assert db.get(ProjectDocumentAsset, w["assets"]["c"].id) is not None


def test_staff_statistics_keep_credit_of_removed_entries(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    at = datetime(2026, 12, 6, 2, 0)
    for name, errors in (("c", 2), ("d", 0)):
        submission = _submit(db, w, name, total=10, errors=errors)
        submission.created_at = at
        _assess(db, w, submission, reviewer=w["kiem"], total=10, errors=errors, at=at)

    def snapshot():
        data = analytics_service.get_dashboard(db, start="2026-12-01", end="2026-12-07", now=NOW)
        staff = {row["user_id"]: row for row in data["staff"]}
        keep = ("entered", "reviewed", "assessed_entries", "error_entries", "error_rate_percent", "active_days")
        daily = {day["date"]: (day["entered"], day["reviewed"]) for day in data["daily"]}
        kpi = {key: data["kpi"][key] for key in ("entered_in_range", "reviewed_in_range", "error_rate_percent")}
        return ({user: {key: staff[user][key] for key in keep} for user in (w["nhap"].id, w["kiem"].id)},
                daily, kpi, data["kpi"]["entered_total"], data["kpi"]["pdf_total"])

    before = snapshot()
    assert before[0][w["nhap"].id]["entered"] == 2 and before[0][w["kiem"].id]["reviewed"] == 2
    session = _open(db, w, "rut-c", without=["c"])
    _finish(db, w, session, confirm=True)
    after = snapshot()
    assert after[:3] == before[:3], "công nhân viên, biểu đồ theo ngày, chỉ số trong kỳ không đổi"
    assert (after[3], after[4]) == (before[3] - 1, before[4] - 1), "tiến độ dự án: PDF đã xóa không còn tính"


def test_unchanged_full_folder_removes_nothing(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    session = _open(db, w, "du")
    assert session["removal"] is None
    result = _finish(db, w, session, confirm=False)
    assert result["removed_pdfs"] == 0
    assert db.query(ProjectDocumentAsset).count() == 5
    assert db.query(ProjectPdfDeletionAudit).count() == 0
    assert get_utc_now()


def test_staff_with_kept_credit_cannot_be_deleted(db, w, tmp_path, monkeypatch):
    from server.repositories.user_repository import UserRepository

    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    helper = _submit(db, w, "c", total=5, errors=0, by=w["kiem2"])
    db.query(SubmissionQualityAssessment).filter_by(submission_id=helper.id).delete()
    db.commit()
    assert UserRepository(db).deletion_blockers(w["kiem2"].id) == []
    _finish(db, w, _open(db, w, "rut-c", without=["c"]), confirm=True)
    assert UserRepository(db).deletion_blockers(w["kiem2"].id) == ["công của bản nhập đã xóa cùng PDF"]


def test_consent_is_not_required_when_listed_pdfs_are_already_gone(db, w, tmp_path, monkeypatch):
    """XH11b: PDF trong danh sách chờ xóa đã bị xóa từ trước (nút ✕) thì hoàn tất không đòi đồng ý nữa."""
    from server.services.project_admin_service import hard_delete_project_pdf

    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    session = _open(db, w, "rut-c", without=["c"])
    assert session["removal"]["pdf_count"] == 1
    hard_delete_project_pdf(db, project_id=w["project"].id, asset_id=w["assets"]["c"].id,
                            deleted_by_user_id=w["admin"].id)
    assert get_upload_session(db, session_id=session["id"])["removal"] is None
    result = _finish(db, w, session, confirm=False)
    assert (result["state"], result["removed_pdfs"]) == ("completed", 0)

