"""XH7: người kiểm tra tự xin bộ hồ sơ để kiểm (Q7, D2, D7, D9, D10, D12, D15).

Người dùng chọn 07/12/2026: người kiểm nhận 1 bộ đã nhập xong (mọi PDF văn bản đã nộp), không phải bộ do chính mình nhập
(BR-04), theo thứ tự Năm → Hộp → Hồ sơ; chốt Check nhập xong các bộ đang giữ mới xin bộ mới (Check nhập bắt buộc ở mọi
dự án, D15).
"""

from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from server.models import DossierAssignment, ProjectAssignmentHistory, ProjectMember, SubmissionReviewAssignment
from server.routers.project_access import get_project_reviewer_member
from server.routers.projects import api_request_review_dossier, api_review_request_status
from server.services.project_workspace_service import sync_project_assets_to_documents
from tests.test_dossier_entry_qc import (  # noqa: F401
    BOX4,
    D07,
    D08,
    _actor,
    _add_pdf,
    _code,
    _finalize,
    _submit,
    _user,
    w,
)


@pytest.fixture()
def r(db, w):
    """Như w nhưng chưa bộ nào có người kiểm (XH7: người kiểm tự xin)."""
    db.query(DossierAssignment).filter_by(role="reviewer").delete()
    db.commit()
    return w


def _status(db, w, user):
    return api_review_request_status(w["project"].id, current_user=_actor(user), db=db)["data"]


def _request(db, w, user):
    return api_request_review_dossier(w["project"].id, current_user=_actor(user), db=db)


def _reviewer_row(db, folder_key):
    return db.query(DossierAssignment).filter_by(folder_key=folder_key, role="reviewer", ended_at=None).one_or_none()


def test_reviewer_receives_first_fully_submitted_dossier(db, r):
    sub_a = _submit(db, r, "a", total=10, errors=0, status="pending_review")
    _submit(db, r, "b", total=10, errors=0, status="completed")
    _submit(db, r, "c", total=10, errors=0, status="draft")  # bộ 08 chưa nộp xong
    status = _status(db, r, r["kiem"])
    assert (status["can_request"], status["available_count"], status["blocked_reason"]) == (True, 1, None)

    data = _request(db, r, r["kiem"])
    assert (data["status"], data["folder_key"], data["label"], data["user_id"]) == (
        "ok", D07, "2020 / Hộp 3 / Hồ sơ 0007", r["kiem"].id)
    row = _reviewer_row(db, D07)
    assert row.user_id == r["kiem"].id and row.assigned_by_user_id == r["kiem"].id
    assert row.due_at - row.assigned_at == timedelta(days=row.deadline_days)
    history = db.query(ProjectAssignmentHistory).filter_by(folder_key=D07, assignment_role="reviewer").one()
    assert (history.reason, history.to_user_id, history.changed_by_user_id) == (
        "self_request", r["kiem"].id, r["kiem"].id)
    # Phiếu chờ duyệt của bộ về người kiểm mới.
    assert db.get(SubmissionReviewAssignment, sub_a.id).reviewer_user_id == r["kiem"].id
    assert _reviewer_row(db, D08) is None, "chỉ nhận 1 bộ"


def test_must_finalize_held_dossiers_before_requesting_again(db, r):
    for name in ("a", "b", "c", "d"):
        _submit(db, r, name, total=10, errors=0)
    assert _request(db, r, r["kiem"])["folder_key"] == D07
    status = _status(db, r, r["kiem"])
    assert status["can_request"] is False
    assert status["blocked_reason"] == ("Chốt Check nhập liệu xong 1 bộ hồ sơ đang kiểm rồi mới xin bộ mới: "
                                        "2020 / Hộp 3 / Hồ sơ 0007.")
    assert [item["folder_key"] for item in status["pending"]] == [D07]
    assert _code(lambda: _request(db, r, r["kiem"])) == (409, status["blocked_reason"])
    # Chốt xong (D2): xin tiếp, theo thứ tự Năm → Hộp → Hồ sơ.
    _finalize(db, r, D07, r["kiem"])
    assert _request(db, r, r["kiem"])["folder_key"] == D08
    _finalize(db, r, D08, r["kiem"])
    assert _request(db, r, r["kiem"])["folder_key"] == BOX4
    # Bộ không đạt đã chốt cũng là "kiểm xong".
    assert _finalize(db, r, BOX4, r["kiem"], box="box4")["state"] == "passed"
    status = _status(db, r, r["kiem"])
    assert (status["blocked_reason"], status["available_count"]) == (
        "Chưa có bộ hồ sơ nào nhập xong đang chờ người kiểm tra.", 0)


def test_failed_result_counts_as_checked(db, r):
    _submit(db, r, "a", total=10, errors=5)
    _submit(db, r, "b", total=10, errors=5)
    _submit(db, r, "c", total=10, errors=0)
    _request(db, r, r["kiem"])
    assert _finalize(db, r, D07, r["kiem"])["state"] == "failed"
    assert _request(db, r, r["kiem"])["folder_key"] == D08


def test_br04_and_taken_or_finalized_dossiers_are_skipped(db, r):
    for name in ("a", "b", "c", "d"):
        _submit(db, r, name, total=10, errors=0)
    # kiem2 có bản nhập trong bộ 07 (BR-04): nhận bộ 08.
    _submit(db, r, "b", total=10, errors=0, by=r["kiem2"])
    assert _request(db, r, r["kiem2"])["folder_key"] == D08
    # Bộ 07: kiem đang giữ vai nhập (BR-04), bộ 08 đã có người kiểm: kiem nhận hộp 4.
    db.add(DossierAssignment(project_id=r["project"].id, case_id=r["box3"].id, folder_key=D07, role="input",
                             user_id=r["kiem"].id, assigned_by_user_id=r["admin"].id))
    db.commit()
    assert _request(db, r, r["kiem"])["folder_key"] == BOX4
    # kiem3: bộ 07 đã chốt (Admin chốt, không có người kiểm) thì không nhận lại.
    kiem3 = _user(db, "kiem3-xh7")
    db.add(ProjectMember(project_id=r["project"].id, user_id=kiem3.id, member_role="reviewer"))
    db.commit()
    assert _status(db, r, kiem3)["available_count"] == 1
    _finalize(db, r, D07, r["admin"])
    status = _status(db, r, kiem3)
    assert (status["can_request"], status["available_count"]) == (False, 0)


def test_cover_only_dossier_is_never_handed_out(db, r):
    _add_pdf(db, r["project"], r["box3"], "2020/003/0009/bia.pdf")
    sync_project_assets_to_documents(db, project_id=r["project"].id)
    db.commit()
    status = _status(db, r, r["kiem"])
    assert (status["available_count"], status["can_request"]) == (0, False), "bộ chỉ có bìa không phải bộ nhập xong"


def test_who_may_request(db, r):
    _submit(db, r, "c", total=10, errors=0)
    # Người nhập (không thuộc nhóm kiểm tra): chặn ngay ở quyền dự án.
    with pytest.raises(HTTPException) as denied:
        get_project_reviewer_member(r["project"].id, current_user=_actor(r["nhap"]), db=db)
    assert denied.value.status_code == 403
    # Thành viên kiểm tra đã ngừng hoạt động.
    db.query(ProjectMember).filter_by(project_id=r["project"].id, user_id=r["kiem2"].id).one().is_active = False
    db.commit()
    assert _status(db, r, r["kiem2"])["blocked_reason"] == "Bạn không thuộc nhóm kiểm tra của dự án."
    # Tài khoản bị khóa.
    r["kiem"].is_locked = True
    db.commit()
    assert _status(db, r, r["kiem"])["blocked_reason"] == "Tài khoản của bạn đang bị khóa hoặc đã hết hạn."
    r["kiem"].is_locked = False
    # CTV không làm người kiểm tra (D10).
    r["kiem"].account_type, r["kiem"].expires_on = "ctv", date(2099, 1, 1)
    db.commit()
    assert _status(db, r, r["kiem"])["blocked_reason"].startswith("CTV không được làm người kiểm tra")
    assert _code(lambda: _request(db, r, r["kiem"]))[0] == 409
    r["kiem"].account_type = "staff"
    db.commit()
    assert _status(db, r, r["kiem"])["can_request"] is True


def test_handover_locked_project_hands_out_nothing(db, r):
    _submit(db, r, "c", total=10, errors=0)
    r["project"].handover_locked_at = datetime(2026, 12, 1)
    db.commit()
    assert _status(db, r, r["kiem"])["blocked_reason"] == "Dự án đã khóa bàn giao, không nhận thêm hồ sơ."
    assert _code(lambda: _request(db, r, r["kiem"])) == (423, "project_handed_over")
    assert _reviewer_row(db, D08) is None
