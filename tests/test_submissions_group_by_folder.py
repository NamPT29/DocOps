"""SN5: "Hồ sơ đã nhập" chia trang theo thư mục hồ sơ, kèm tổng số thật của từng thư mục."""

import json
from datetime import datetime

from server.models import Submission, User
from server.routers import submissions
from server.services.submission_service import submission_group_key


def _user(db, username):
    user = User(username=username, password="x", role="user", full_name=username)
    db.add(user)
    db.commit()
    return user


def _as(user):
    return {
        "id": user.id, "username": user.username, "full_name": user.full_name,
        "role": user.role, "session_id": "s1",
    }


def _submission(db, author, path, minute, status="draft"):
    submission = Submission(
        data_json=json.dumps({"col_1": "x", "_pdf_relative_path": path}),
        created_by_user_id=author.id,
        status=status,
        folder_path="2020/001",
        created_at=datetime(2026, 12, 8, 9, minute, 0),
    )
    db.add(submission)
    db.commit()
    return submission


def _seed(db):
    user = _user(db, "nv1")
    other = _user(db, "nv2")
    rows = {
        "a1": _submission(db, user, "2020/001/A/01.pdf", 1),
        "b1": _submission(db, user, "2020/001/B/01.pdf", 2),
        "a2": _submission(db, user, "2020/001/A/02.pdf", 3, status="pending_review"),
        "b2": _submission(db, user, "2020/001/B/02.pdf", 4),
        "a3": _submission(db, user, "2020/001/A/03.pdf", 5),
        "c1": _submission(db, user, "2020/001/C/01.pdf", 6),
    }
    _submission(db, other, "2020/001/A/09.pdf", 7)
    return user, rows


def _page(db, user, page, page_size, **kwargs):
    return submissions.api_get_submissions(
        current_user=_as(user), db=db, mine=True, page=page, page_size=page_size, **kwargs,
    )


def test_pages_hold_whole_folders_newest_first(db):
    user, rows = _seed(db)
    # Mới nhất trước: C (phút 6), A (phút 5), B (phút 4). page_size=4: [C, A] rồi [B].
    first = _page(db, user, 1, 4, group_by_folder=True)
    assert [item["id"] for item in first["data"]] == [
        rows["c1"].id, rows["a3"].id, rows["a2"].id, rows["a1"].id,
    ]
    assert first["pagination"] == {"page": 1, "page_size": 4, "total": 6, "total_pages": 2, "from": 1, "to": 4}
    second = _page(db, user, 2, 4, group_by_folder=True)
    assert [item["id"] for item in second["data"]] == [rows["b2"].id, rows["b1"].id]
    assert second["pagination"]["from"] == 5 and second["pagination"]["to"] == 6
    assert set(second["folder_totals"]) == {"2020/001/B"}


def test_folder_larger_than_page_takes_its_own_page(db):
    user, rows = _seed(db)
    pages = [_page(db, user, page, 2, group_by_folder=True) for page in (1, 2, 3)]
    assert [[item["id"] for item in page["data"]] for page in pages] == [
        [rows["c1"].id],
        [rows["a3"].id, rows["a2"].id, rows["a1"].id],
        [rows["b2"].id, rows["b1"].id],
    ]
    assert {page["pagination"]["total_pages"] for page in pages} == {3}


def test_folder_totals_count_the_whole_folder(db):
    user, rows = _seed(db)
    payload = _page(db, user, 1, 4, group_by_folder=True)
    totals = payload["folder_totals"]
    assert set(totals) == {"2020/001/A", "2020/001/C"}
    assert totals["2020/001/A"] == {
        "submissions": 3, "documents": 0, "drafts": 2,
        "draft_ids": [rows["a3"].id, rows["a1"].id],
    }
    assert totals["2020/001/C"]["submissions"] == 1


def test_without_group_by_folder_paging_is_unchanged(db):
    user, rows = _seed(db)
    payload = _page(db, user, 1, 4)
    assert [item["id"] for item in payload["data"]] == [
        rows["c1"].id, rows["a3"].id, rows["b2"].id, rows["a2"].id,
    ]
    assert "folder_totals" not in payload


def test_group_key_matches_the_page_grouping():
    assert submission_group_key(3, "2020\\001/01/0000001.pdf") == "3::2020/001/01"
    assert submission_group_key(None, "/2020/001/01/a.pdf/") == "2020/001/01"
    assert submission_group_key(None, "a.pdf") == ""
    assert submission_group_key(None, None) == ""


def test_document_path_groups_and_counts_distinct_files(db):
    """Đường dẫn của văn bản thắng đường dẫn ghi trong dữ liệu; hai bản nhập của một tệp đếm là một tệp."""
    from server.models import AssignedDocument, AssignedDocumentPath

    user = _user(db, "nv1")
    documents = []
    for number in (1, 2):
        document = AssignedDocument(original_filename=f"0{number}.pdf", uuid_filename=f"u-{number}.pdf")
        db.add(document)
        db.flush()
        db.add(AssignedDocumentPath(document_id=document.id, relative_path=f"2020/001/D/0{number}.pdf",
                                    upload_id=f"up-{number}"))
        documents.append(document)
    db.commit()
    ids = []
    for minute, document in ((1, documents[0]), (2, documents[0]), (3, documents[1])):
        submission = _submission(db, user, "khac/duong/dan.pdf", minute)
        submission.assigned_document_id = document.id
        db.commit()
        ids.append(submission.id)

    payload = _page(db, user, 1, 100, group_by_folder=True)
    assert payload["folder_totals"] == {
        "2020/001/D": {"submissions": 3, "documents": 2, "drafts": 3, "draft_ids": list(reversed(ids))},
    }
