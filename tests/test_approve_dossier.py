"""SN7: "Duyệt toàn bộ hồ sơ" trên trang kiểm tra (người dùng 08/12/2026, chọn "đánh dấu đã kiểm và chốt luôn").

Mọi file chờ kiểm duyệt (bản mới nhất) của bộ chứa bản nhập được đánh dấu đã kiểm, giữ nguyên dữ liệu người nhập
(sang chờ người nhập xác nhận như XC1), rồi chốt Check nhập của bộ. Chốt không được thì không file nào đổi.
"""

import json

import pytest
from fastapi import HTTPException

from server.models import Submission, SubmissionQualityAssessment, SubmissionReviewAssignment, SubmissionReviewHistory
from server.models_entry_qc import DossierEntryQcResult
from server.repositories.submission_view_repository import SubmissionViewRepository
from server.routers.submissions import api_approve_dossier_of_submission
from tests.test_dossier_entry_qc import D07, _actor, w  # noqa: F401  (fixture w)


def _pending(db, w, name, *, data=None, by=None, status="pending_review"):
    by = by or w["nhap"]
    submission = Submission(
        assigned_document_id=w["assets"][name].assigned_document_id,
        created_by_user_id=by.id, submitted_by_user_id=by.id, status=status,
        folder_path=f"project/{w['project'].id}/2020/003",
        data_json=json.dumps(data or {"col_0": f"giá trị {name}", "col_1": "x", "_wrong_fields": ["col_1"]},
                             ensure_ascii=False),
    )
    db.add(submission)
    db.commit()
    return submission


def _approve(db, user, submission):
    return api_approve_dossier_of_submission(submission.id, current_user=_actor(user), db=db)["data"]


def _refused(call):
    with pytest.raises(HTTPException) as refused:
        call()
    return refused.value


def test_approves_every_pending_file_of_the_dossier_and_finalizes(db, w):
    subs = {name: _pending(db, w, name) for name in ("a", "b", "bia")}
    other_dossier = _pending(db, w, "c")

    data = _approve(db, w["kiem"], subs["b"])

    assert data["approved_files"] == 3
    for name, submission in subs.items():
        db.refresh(submission)
        assert submission.status == "pending_input_confirmation", name
        assert submission.is_checked is True
        stored = json.loads(submission.data_json)
        assert stored == {"col_0": f"giá trị {name}", "col_1": "x"}, "giữ nguyên dữ liệu, bỏ dấu ô sai cũ"
    db.refresh(other_dossier)
    assert other_dossier.status == "pending_review", "bộ khác không bị đụng tới"
    result = db.query(DossierEntryQcResult).one()
    assert (result.case_id, result.folder_key, result.created_by_user_id) == (w["box3"].id, D07, w["kiem"].id)
    assert result.passed is True and result.error_fields == 0
    assessments = db.query(SubmissionQualityAssessment).filter(
        SubmissionQualityAssessment.submission_id.in_([s.id for s in subs.values()])).all()
    assert len(assessments) == 3 and {a.reviewer_user_id for a in assessments} == {w["kiem"].id}
    assert db.query(SubmissionReviewHistory).filter_by(event_type="review_confirmed").count() == 3
    reviewers = {row.submission_id: row.reviewer_user_id for row in db.query(SubmissionReviewAssignment).all()}
    assert {reviewers.get(s.id) for s in subs.values()} == {w["kiem"].id}, "mỗi bản ghi người kiểm đã duyệt"


def test_already_reviewed_files_stay_as_they_are(db, w):
    done = _pending(db, w, "a", status="pending_input_confirmation")
    pending = _pending(db, w, "b")
    data = _approve(db, w["kiem"], pending)
    assert data["approved_files"] == 1
    db.refresh(done)
    assert done.status == "pending_input_confirmation"


def test_nothing_changes_when_the_dossier_cannot_be_finalized(db, w):
    pending = _pending(db, w, "a")
    _pending(db, w, "b", status="draft")  # một file chưa nộp: chốt không được
    error = _refused(lambda: _approve(db, w["kiem"], pending))
    assert error.status_code == 409 and error.detail["code"] == "entry_qc_not_done"
    db.refresh(pending)
    assert pending.status == "pending_review" and not pending.is_checked
    assert db.query(DossierEntryQcResult).count() == 0
    assert db.query(SubmissionReviewHistory).count() == 0


def test_only_the_dossier_reviewer_or_admin(db, w):
    pending = _pending(db, w, "a")
    _pending(db, w, "b")
    error = _refused(lambda: _approve(db, w["kiem2"], pending))
    assert error.status_code == 403
    db.refresh(pending)
    assert pending.status == "pending_review"


def test_refused_while_someone_else_has_a_file_open(db, w):
    pending = _pending(db, w, "a")
    other = _pending(db, w, "b")
    SubmissionViewRepository(db).claim(other.id, w["kiem2"].id)
    db.commit()
    error = _refused(lambda: _approve(db, w["kiem"], pending))
    assert error.status_code == 409 and error.detail["code"] == "submission_in_use"
    assert w["kiem2"].username in error.detail["message"]
    db.refresh(pending)
    assert pending.status == "pending_review"


def test_already_finalized_dossier_is_refused(db, w):
    pending = _pending(db, w, "a")
    _pending(db, w, "b")
    _approve(db, w["kiem"], pending)
    error = _refused(lambda: _approve(db, w["kiem"], pending))
    assert error.status_code == 409 and error.detail["code"] == "already_finalized"


def test_submission_outside_a_project_dossier_is_404(db, w):
    loose = Submission(created_by_user_id=w["nhap"].id, status="pending_review", data_json="{}")
    db.add(loose)
    db.commit()
    error = _refused(lambda: _approve(db, w["kiem"], loose))
    assert error.status_code == 404
