"""XH6b (D11): bộ hồ sơ đã chốt Check nhập liệu bị khóa sửa; Admin "Mở lại bộ" (bắt buộc lý do).

Người dùng chọn 07/12/2026 (rà fa5a90c): kết quả chốt phải gắn với đúng dữ liệu đã chốt. Bộ đã có kết quả thì mọi lệnh
sửa bản nhập, xóa / tải thêm / cập nhật PDF của bộ bị chặn (409 dossier_entry_qc_finalized); tải lên có một file rơi
vào bộ đã chốt thì từ chối cả lần tải. Khóa bàn giao (423) kiểm trước.
"""

import hashlib
from datetime import datetime

import pytest

from server.models import CaseStageEvent, ProjectDocumentAsset, Submission
from server.models_entry_qc import DossierEntryQcResult
from server.routers.submissions import api_delete_submission, api_reopen_submission_review
from server.routers.workflow import DossierReopenRequest, api_reopen_dossier_entry_qc
from server.services import entry_qc_service, handover_lock_service
from server.services.dossier_lock_service import LOCKED_CODE, ensure_upload_paths_editable
from server.services.project_admin_service import hard_delete_project_pdf
from server.services.project_upload_service import (
    create_or_resume_upload_session,
    finalize_upload_session,
    write_upload_chunk,
)
from tests.test_dossier_entry_qc import D07, D08, _actor, _code, _finalize, _get, _submit, w  # noqa: F401


def _doc(w, name):
    return w["assets"][name].assigned_document_id


def _passed_d07(db, w):
    sub_a = _submit(db, w, "a", total=50, errors=0)
    sub_b = _submit(db, w, "b", total=50, errors=0)
    _finalize(db, w, D07, w["kiem"])
    return sub_a, sub_b


def _reopen(db, w, user, reason="Sai số hồ sơ", folder_key=D07, box="box3"):
    request = DossierReopenRequest(case_id=w[box].id, folder_key=folder_key, reason=reason)
    return api_reopen_dossier_entry_qc(w["project"].id, request, current_user=_actor(user), db=db)["data"]


def raw_item(relative_path, content):
    return {"relative_path": relative_path, "size": len(content), "sha256": hashlib.sha256(content).hexdigest(),
            "last_modified": "1787247000000"}


def _upload(db, w, key, paths, *, keep_rest=True):
    """Tải lên như trình duyệt: manifest là cả folder gốc. keep_rest: các PDF đang dùng không nêu trong ``paths``
    vẫn có trong folder, không đổi (XH11: PDF vắng mặt trong folder sẽ bị xóa)."""
    items = [raw_item(p, c) for p, c in paths]
    if keep_rest:
        named = {p.casefold() for p, _c in paths}
        items += [{"relative_path": asset.relative_path, "size": asset.byte_size, "sha256": asset.content_sha256,
                   "last_modified": "1787247000000"}
                  for asset in db.query(ProjectDocumentAsset).filter_by(project_id=w["project"].id, status="active")
                  if asset.relative_path.casefold() not in named]
    return create_or_resume_upload_session(db, project_id=w["project"].id, created_by_user_id=w["admin"].id,
                                           client_session_key=key, raw_items=items)


def test_finalized_dossier_blocks_editing_its_documents_only(db, w):
    sub_a, _ = _passed_d07(db, w)
    sub_c = _submit(db, w, "c", total=10, errors=0)
    assert _code(lambda: handover_lock_service.ensure_document_editable(db, _doc(w, "a"))) == (409, LOCKED_CODE)
    assert _code(lambda: handover_lock_service.ensure_document_editable(db, _doc(w, "bia"))) == (409, LOCKED_CODE)
    error = pytest.raises(Exception, handover_lock_service.ensure_document_editable, db, _doc(w, "b")).value
    assert "Hồ sơ 0007" in error.detail["message"] and "Mở lại bộ" in error.detail["message"]
    # Bộ 08 cùng hộp chưa chốt: sửa bình thường; văn bản không thuộc dự án nào cũng vậy.
    handover_lock_service.ensure_document_editable(db, _doc(w, "c"))
    handover_lock_service.ensure_document_editable(db, None)
    handover_lock_service.ensure_submissions_editable(db, [sub_c])
    # Một hồ sơ trong lệnh hàng loạt thuộc bộ đã chốt: chặn cả lệnh.
    assert _code(lambda: handover_lock_service.ensure_submissions_editable(db, [sub_c, sub_a])) == (409, LOCKED_CODE)


def test_failed_and_acknowledged_dossiers_are_locked_too(db, w):
    _submit(db, w, "c", total=10, errors=5)
    assert _finalize(db, w, D08, w["kiem"])["state"] == "failed"
    assert _code(lambda: handover_lock_service.ensure_document_editable(db, _doc(w, "c"))) == (409, LOCKED_CODE)
    row = db.query(DossierEntryQcResult).one()
    row.acknowledged_at, row.acknowledged_by_user_id = datetime(2026, 12, 7), w["nhap"].id
    db.commit()
    assert _code(lambda: handover_lock_service.ensure_document_editable(db, _doc(w, "c"))) == (409, LOCKED_CODE)


def test_submission_routes_are_blocked_and_handover_lock_wins(db, w):
    sub_a, _ = _passed_d07(db, w)
    admin = _actor(w["admin"])
    assert _code(lambda: api_reopen_submission_review(sub_a.id, current_user=admin, db=db)) == (409, LOCKED_CODE)
    assert _code(lambda: api_delete_submission(sub_a.id, current_user=admin, db=db)) == (409, LOCKED_CODE)
    assert db.get(Submission, sub_a.id).status == "completed", "bản nhập giữ nguyên"
    w["project"].handover_locked_at = datetime(2026, 12, 1)
    db.commit()
    assert _code(lambda: api_delete_submission(sub_a.id, current_user=admin, db=db)) == (423, "project_handed_over")


def test_pdf_of_finalized_dossier_cannot_be_deleted(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    _passed_d07(db, w)
    bia, c = w["assets"]["bia"], w["assets"]["c"]
    call = lambda: hard_delete_project_pdf(db, project_id=w["project"].id, asset_id=bia.id,  # noqa: E731
                                           deleted_by_user_id=w["admin"].id)
    assert _code(call) == (409, LOCKED_CODE)
    db.rollback()
    assert db.get(ProjectDocumentAsset, bia.id).status == "active"
    # Bộ chưa chốt: xóa PDF chưa có bản nhập vẫn được.
    hard_delete_project_pdf(db, project_id=w["project"].id, asset_id=c.id, deleted_by_user_id=w["admin"].id)
    assert db.get(ProjectDocumentAsset, c.id) is None


def test_upload_into_finalized_dossier_rejects_whole_session(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    _passed_d07(db, w)
    error = pytest.raises(Exception, _upload, db, w, "k1", [
        ("2020/003/0008/moi.pdf", b"%PDF-08"), ("2020/003/0007/them.pdf", b"%PDF-07")]).value
    assert (error.status_code, error.detail["code"]) == (409, LOCKED_CODE)
    assert "Hồ sơ 0007" in error.detail["message"]
    # Đổi nội dung PDF đã có của bộ: cũng chặn; khóa hộp không phân biệt hoa thường.
    assert _code(lambda: _upload(db, w, "k2", [("2020/003/0007/A.PDF", b"%PDF-khac")]))[0] == 409
    # File không đổi (không phải tải) thì không chặn; bộ khác, hộp mới vẫn tải được.
    unchanged = b"%PDF-a-unchanged"
    asset = w["assets"]["a"]
    asset.content_sha256, asset.byte_size = hashlib.sha256(unchanged).hexdigest(), len(unchanged)
    db.commit()
    session = _upload(db, w, "k3", [("2020/003/0007/a.pdf", unchanged), ("2020/003/0008/moi.pdf", b"%PDF-08"),
                                    ("2020/009/0001/x.pdf", b"%PDF-new-box")])
    assert sorted(item["relative_path"] for item in session["files"]) == [
        "2020/003/0008/moi.pdf", "2020/009/0001/x.pdf"]
    ensure_upload_paths_editable(db, w["project"].id, [])


def test_finalize_upload_rechecks_dossier_finalized_after_session_opened(db, w, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_STORAGE_PATH", str(tmp_path))
    content = b"%PDF-late"
    session = _upload(db, w, "late", [("2020/003/0007/tre.pdf", content)])
    write_upload_chunk(db, session_id=session["id"], file_id=session["files"][0]["file_id"], offset=0, chunk=content)
    _passed_d07(db, w)
    assert _code(lambda: finalize_upload_session(db, session_id=session["id"])) == (409, LOCKED_CODE)
    db.rollback()
    assert db.query(ProjectDocumentAsset).filter_by(relative_path="2020/003/0007/tre.pdf").count() == 0


def test_reopen_unlocks_logs_and_allows_refinalize(db, w):
    sub_a, _ = _passed_d07(db, w)
    assert _get(db, w, D07, w["admin"])["can_reopen"] is True
    assert _get(db, w, D07, w["kiem"])["can_reopen"] is False, "chỉ Admin"
    assert _get(db, w, D08, w["admin"])["can_reopen"] is False, "bộ chưa chốt"

    data = _reopen(db, w, w["admin"], reason="  Người nhập   gõ sai số hồ sơ  ")
    assert (data["state"], data["reason"], data["previous"]["state"]) == (
        "not_finalized", "Người nhập gõ sai số hồ sơ", "passed")
    assert db.query(DossierEntryQcResult).count() == 0
    event = db.query(CaseStageEvent).one()
    assert (event.stage_key, event.action, event.from_status, event.to_status) == (
        "entry_qc", "reopen_dossier", "passed", "not_finalized")
    assert (event.case_id, event.actor_user_id) == (w["box3"].id, w["admin"].id)
    assert "Người nhập gõ sai số hồ sơ" in event.reason and "Hồ sơ 0007" in event.reason
    assert "Kết quả cũ: 0.0% / ngưỡng 5.0%, đạt, chốt bởi Tên kiem-xh5" in event.reason
    after = _get(db, w, D07, w["admin"])
    assert (after["state"], after["can_reopen"], after["result"]) == ("not_finalized", False, None)

    # Sửa lại được, rồi chốt lại.
    handover_lock_service.ensure_document_editable(db, _doc(w, "a"))
    api_reopen_submission_review(sub_a.id, current_user=_actor(w["admin"]), db=db)
    assert db.get(Submission, sub_a.id).status == "pending_review"
    db.get(Submission, sub_a.id).status = "completed"
    db.commit()
    assert _finalize(db, w, D07, w["kiem"])["state"] == "passed"
    assert _code(lambda: handover_lock_service.ensure_document_editable(db, _doc(w, "a"))) == (409, LOCKED_CODE)


def test_reopen_keeps_acknowledgement_in_log(db, w):
    _submit(db, w, "c", total=10, errors=5)
    _finalize(db, w, D08, w["kiem"])
    row = db.query(DossierEntryQcResult).one()
    row.acknowledged_at, row.acknowledged_by_user_id = datetime(2026, 12, 7, 1), w["nhap"].id
    db.commit()
    _reopen(db, w, w["admin"], folder_key=D08)
    event = db.query(CaseStageEvent).one()
    assert event.from_status == "acknowledged"
    assert "không đạt" in event.reason and "xác nhận bởi Tên nhap-xh5" in event.reason


def test_reopen_guards(db, w):
    assert _code(lambda: _reopen(db, w, w["admin"])) == (409, "not_finalized")
    _passed_d07(db, w)
    assert _code(lambda: entry_qc_service.reopen_dossier_entry_qc(
        db, project_id=w["project"].id, case_id=w["box3"].id, folder_key=D07, reason="x",
        actor=_actor(w["kiem"]))) == (403, "forbidden")
    assert _code(lambda: _reopen(db, w, w["admin"], reason="   ")) == (400, "reason_required")
    assert _code(lambda: _reopen(db, w, w["admin"], reason="x" * 301)) == (400, "text_too_long")
    assert _code(lambda: entry_qc_service.reopen_dossier_entry_qc(
        db, project_id=w["project"].id + 99, case_id=w["box3"].id, folder_key=D07, reason="x",
        actor=_actor(w["admin"])))[0] == 404
    assert db.query(DossierEntryQcResult).count() == 1 and db.query(CaseStageEvent).count() == 0

    w["project"].handover_locked_at = datetime(2026, 12, 1)
    db.commit()
    assert _get(db, w, D07, w["admin"])["can_reopen"] is False, "đã khóa bàn giao: không mở lại"
    assert _code(lambda: _reopen(db, w, w["admin"])) == (423, "project_handed_over")
    assert db.query(DossierEntryQcResult).count() == 1
