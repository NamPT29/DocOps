"""SN6: nộp duyệt/xóa hàng loạt tối đa 300 bản nhập một lần (một bộ hồ sơ có thể hơn 100 bản)."""

import pytest
from fastapi import HTTPException

from server.models import User
from server.routers import submissions


def _user(db):
    user = User(username="nv1", password="x", role="user", full_name="nv1")
    db.add(user)
    db.commit()
    return {"id": user.id, "username": user.username, "full_name": user.full_name,
            "role": user.role, "session_id": "s1"}


def _bulk(db, user, count):
    request = submissions.BulkSubmissionActionRequest(
        submission_ids=list(range(1, count + 1)), action="submit_for_review",
    )
    return submissions.api_bulk_submission_action(request, current_user=user, db=db)


def test_more_than_300_is_refused(db):
    user = _user(db)
    with pytest.raises(HTTPException) as refused:
        _bulk(db, user, 301)
    assert refused.value.status_code == 400
    assert refused.value.detail == "Mỗi lần chỉ xử lý tối đa 300 hồ sơ"


@pytest.mark.parametrize("count", [101, 300])
def test_up_to_300_passes_the_size_limit(db, count):
    user = _user(db)
    # Mã bản nhập không có thật: qua được giới hạn số lượng, bị từ chối ở bước tìm bản nhập.
    try:
        _bulk(db, user, count)
    except HTTPException as error:
        assert "tối đa" not in str(error.detail)
