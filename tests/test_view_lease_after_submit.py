"""TG15: người nhập mở bản đã nộp duyệt không chặn người kiểm; người kiểm lấy lại khóa người nhập còn giữ."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.database import Base
from server.models import (
    AssignedDocument,
    AssignedDocumentReviewAssignment,
    Submission,
    SubmissionReviewAssignment,
    SubmissionViewPresence,
    User,
)
from server.routers import submissions


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'lease.sqlite3').as_posix()}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def user_dict(user):
    return {"id": user.id, "username": user.username, "full_name": user.username, "role": user.role, "session_id": "s"}


@pytest.fixture()
def world(db):
    author = User(username="hc1", password="x", role="user")
    reviewer = User(username="hc2", password="x", role="user")
    db.add_all([author, reviewer])
    db.flush()
    document = AssignedDocument(original_filename="0000281.pdf", uuid_filename="u-281.pdf",
                                assigned_to_user_id=author.id, status="completed")
    db.add(document)
    db.flush()
    db.add(AssignedDocumentReviewAssignment(document_id=document.id, reviewer_user_id=reviewer.id))
    submission = Submission(data_json="{}", created_by_user_id=author.id, submitted_by_user_id=author.id,
                            assigned_document_id=document.id, status="draft")
    db.add(submission)
    db.commit()
    return author, reviewer, submission


def claim(db, submission, user):
    return submissions.api_claim_submission_view(submission.id, current_user=user_dict(user), db=db)


def test_author_viewing_a_submitted_record_does_not_block_the_reviewer(db, world):
    author, reviewer, submission = world
    submission.status = "pending_review"
    db.commit()

    viewed = claim(db, submission, author)
    assert viewed["viewer_is_current_user"] is True
    assert viewed["lease_token"] == "", "người nhập chỉ xem, không nhận khóa chỉnh sửa"
    assert db.get(SubmissionViewPresence, submission.id) is None

    checked = claim(db, submission, reviewer)
    assert checked["viewer_is_current_user"] is True
    assert checked["lease_token"]
    # Người nhập mở lại trong lúc người kiểm đang kiểm: vẫn xem được, không cướp khóa của người kiểm.
    again = claim(db, submission, author)
    assert again["lease_token"] == ""
    assert db.get(SubmissionViewPresence, submission.id).viewer_user_id == reviewer.id


def test_reviewer_takes_over_a_lease_the_author_kept_from_before_submitting(db, world):
    author, reviewer, submission = world
    # Người nhập mở bản nháp (giữ khóa), rồi bản được nộp duyệt trong lúc khóa còn hiệu lực.
    assert claim(db, submission, author)["lease_token"]
    submission.status = "pending_review"
    db.commit()

    checked = claim(db, submission, reviewer)
    assert checked["viewer_is_current_user"] is True
    assert db.get(SubmissionViewPresence, submission.id).viewer_user_id == reviewer.id


def test_draft_and_input_confirmation_still_lock_for_the_author(db, world):
    author, reviewer, submission = world
    # Bản nháp: người nhập đang sửa thì giữ khóa (người kiểm chưa được mở bản nháp).
    assert claim(db, submission, author)["lease_token"]
    # Chờ người nhập xác nhận: người nhập sửa ô đỏ nên vẫn cần khóa; người kiểm không cướp được.
    submission.status = "pending_input_confirmation"
    # Người kiểm đã được phân bản này (đã kiểm vòng trước) nên có quyền xem; vẫn không được lấy khóa.
    db.add(SubmissionReviewAssignment(submission_id=submission.id, reviewer_user_id=reviewer.id))
    db.commit()
    assert claim(db, submission, author)["lease_token"]
    with pytest.raises(HTTPException):
        claim(db, submission, reviewer)
    assert db.get(SubmissionViewPresence, submission.id).viewer_user_id == author.id
