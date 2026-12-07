"""XH10: Admin cập nhật PDF làm bộ đang giao không còn hoặc bị thay PDF.

Người dùng chọn 07/12/2026: bộ không còn PDF nào thì kết thúc mọi phân công của bộ; Admin thay PDF trong bộ (tải lại
cùng đường dẫn, nội dung khác) thì người nhập bị thu hồi (người kiểm giữ nguyên). Người nhập thấy "đã bị thu hồi"
trong 3 ngày và xin được bộ khác.
"""

from datetime import timedelta

from server.models import DossierAssignment, ProjectAssignmentHistory
from server.routers.projects import DossierRevokeRequest, api_revoke_dossier
from server.services.project_admin_service import hard_delete_project_pdf
from server.services.project_upload_service import finalize_upload_session, write_upload_chunk
from tests.test_dossier_entry_qc import (  # noqa: F401
    BOX4, D07, D08, _actor, _hold_input, _input_status, _submit, w,
)
from tests.test_dossier_lock import _upload


def _complete_upload(db, w, key, paths):
    session = _upload(db, w, key, paths)
    contents = dict(paths)
    for item in session["files"]:
        content = contents[item["relative_path"]]
        write_upload_chunk(db, session_id=session["id"], file_id=item["file_id"], offset=0, chunk=content)
    return finalize_upload_session(db, session_id=session["id"])


def _rows(db, w, folder_key, *, active):
    query = db.query(DossierAssignment).filter_by(project_id=w["project"].id, folder_key=folder_key)
    query = query.filter(DossierAssignment.ended_at.is_(None) if active else DossierAssignment.ended_at.isnot(None))
    return {row.role: row for row in query.all()}


def test_replacing_a_pdf_revokes_the_input_holder_only(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    _hold_input(db, w, D07)
    _submit(db, w, "a", total=10, errors=0)
    assert _input_status(db, w)["can_request"] is False, "đang giữ bộ chưa nộp xong"

    result = _complete_upload(db, w, "thay", [("2020/003/0007/b.pdf", b"%PDF-ban-moi")])
    assert result["released_dossiers"] == {"dossier_removed": 0, "pdf_replaced": 1}
    ended = _rows(db, w, D07, active=False)
    assert set(ended) == {"input"} and ended["input"].end_reason == "pdf_replaced"
    assert ended["input"].ended_by_user_id == w["admin"].id
    assert set(_rows(db, w, D07, active=True)) == {"reviewer"}, "người kiểm giữ nguyên bộ"
    history = db.query(ProjectAssignmentHistory).filter_by(folder_key=D07, assignment_role="input").one()
    assert (history.from_user_id, history.to_user_id, history.reason) == (w["nhap"].id, None, "pdf_replaced")

    status = _input_status(db, w)
    assert status["held"] == [] and status["can_request"] is True
    assert [(item["folder_key"], item["label"], item["end_reason"], item["reason_label"])
            for item in status["revoked"]] == [
        (D07, "2020 / Hộp 3 / Hồ sơ 0007", "pdf_replaced", "Admin thay PDF trong bộ hồ sơ")]
    assert status["revoked"][0]["ended_at"]


def test_adding_or_reuploading_unchanged_pdf_does_not_revoke(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    _hold_input(db, w, D08)
    first = _complete_upload(db, w, "them", [("2020/003/0008/them.pdf", b"%PDF-them")])
    assert first["released_dossiers"] == {"dossier_removed": 0, "pdf_replaced": 0}, "thêm PDF mới không phải thay"
    again = _complete_upload(db, w, "lai", [("2020/003/0008/them.pdf", b"%PDF-them")])
    assert again["released_dossiers"] == {"dossier_removed": 0, "pdf_replaced": 0}
    assert set(_rows(db, w, D08, active=True)) == {"input", "reviewer"}
    assert _input_status(db, w)["revoked"] == []


def test_deleting_the_last_pdf_ends_every_assignment_of_the_dossier(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    _hold_input(db, w, BOX4, box="box4")
    _hold_input(db, w, D08)
    hard_delete_project_pdf(db, project_id=w["project"].id, asset_id=w["assets"]["d"].id,
                            deleted_by_user_id=w["admin"].id)
    ended = _rows(db, w, BOX4, active=False)
    assert {role: row.end_reason for role, row in ended.items()} == {
        "input": "dossier_removed", "reviewer": "dossier_removed"}
    assert _rows(db, w, BOX4, active=True) == {}
    assert set(_rows(db, w, D08, active=True)) == {"input", "reviewer"}, "bộ khác không bị ảnh hưởng"
    revoked = _input_status(db, w)["revoked"]
    assert [(item["folder_key"], item["reason_label"]) for item in revoked] == [
        (BOX4, "Admin cập nhật PDF, bộ hồ sơ không còn trong dự án")]


def test_notice_lasts_three_days_and_hides_when_held_again(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    _hold_input(db, w, D07)
    _complete_upload(db, w, "thay", [("2020/003/0007/a.pdf", b"%PDF-a-moi")])
    row = _rows(db, w, D07, active=False)["input"]
    row.ended_at = row.ended_at - timedelta(days=2, hours=23)
    db.commit()
    assert [item["folder_key"] for item in _input_status(db, w)["revoked"]] == [D07], "còn trong 3 ngày"
    row.ended_at = row.ended_at - timedelta(hours=2)
    db.commit()
    assert _input_status(db, w)["revoked"] == [], "quá 3 ngày thì ẩn"

    row.ended_at = row.ended_at + timedelta(days=2)
    db.commit()
    _hold_input(db, w, D07)
    assert _input_status(db, w)["revoked"] == [], "đã giữ lại bộ đó thì không báo thu hồi"


def test_admin_revoke_is_shown_with_its_reason(db, w):
    _hold_input(db, w, D08)
    request = DossierRevokeRequest(case_id=w["box3"].id, folder_key=D08, role="input", reason="other",
                                   note="Đổi người")
    api_revoke_dossier(w["project"].id, request, current_user=_actor(w["admin"]), db=db)
    revoked = _input_status(db, w)["revoked"]
    assert [(item["folder_key"], item["reason_label"]) for item in revoked] == [
        (D08, "Admin thu hồi: Khác: Đổi người")]
    assert _input_status(db, w, w["kiem"])["revoked"] == [], "chỉ báo cho người bị thu hồi"
