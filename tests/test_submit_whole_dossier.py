"""R-API1: người nhập chỉ nộp duyệt cả hồ sơ, máy chủ chặn nộp lẻ (TG15 trước đây chỉ chặn ở giao diện)."""
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.database import Base
from server.models import (
    AssignedDocument,
    AssignedDocumentFolder,
    AssignedDocumentPath,
    Submission,
    Template,
    User,
)
from server.routers import submissions
from server.services.submission_service import dossier_dir_key

FOLDER = "project/1/2020/003"


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'dossier.sqlite3').as_posix()}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def world(db):
    nva = User(username="nva", password="x", role="user")
    nvb = User(username="nvb", password="x", role="user")
    admin = User(username="boss", password="x", role="admin")
    template = Template(name="HS", filename="hs.xlsx", config_json=json.dumps({}))
    db.add_all([nva, nvb, admin, template])
    db.commit()
    return {"nva": nva, "nvb": nvb, "admin": admin, "template": template, "db": db}


def user_dict(user):
    return {"id": user.id, "username": user.username, "full_name": user.username, "role": user.role, "session_id": "s"}


def entry(world, owner, relative_path, status="draft", folder=FOLDER):
    db = world["db"]
    name = relative_path.rsplit("/", 1)[-1]
    document = AssignedDocument(
        original_filename=name, uuid_filename=f"{relative_path.replace('/', '_')}-{owner.id}.pdf",
        template_id=world["template"].id, assigned_to_user_id=owner.id, status="completed",
    )
    db.add(document)
    db.flush()
    db.add(AssignedDocumentPath(document_id=document.id, relative_path=relative_path, upload_id=f"u-{document.id}"))
    db.add(AssignedDocumentFolder(document_id=document.id, folder_group=folder))
    data = {"_pdf_relative_path": relative_path, "_pdf_filename": name}
    sub = Submission(
        template_id=world["template"].id, created_by_user_id=owner.id, status=status,
        assigned_document_id=document.id, data_json=json.dumps(data),
    )
    db.add(sub)
    db.commit()
    return sub


def bulk_submit(world, user, subs):
    return submissions.api_bulk_submission_action(
        submissions.BulkSubmissionActionRequest(
            submission_ids=[sub.id for sub in subs], action="submit_for_review",
        ),
        current_user=user_dict(user),
        db=world["db"],
    )


def statuses(world, subs):
    for sub in subs:
        world["db"].refresh(sub)
    return [sub.status for sub in subs]


def test_dossier_key_ignores_case_separator_and_file_name():
    assert dossier_dir_key("2020\\003\\0001\\1.pdf") == dossier_dir_key("2020/003/0001/2.PDF")
    assert dossier_dir_key("2020/003/A1/1.pdf") == dossier_dir_key("2020/003/a1/1.pdf")
    assert dossier_dir_key("2020/003/0001/1.pdf") != dossier_dir_key("2020/003/0002/1.pdf")
    assert dossier_dir_key("1.pdf") == ""


def test_partial_dossier_is_refused_and_nothing_is_submitted(world):
    nva = world["nva"]
    first = entry(world, nva, "2020/003/0001/1.pdf")
    second = entry(world, nva, "2020/003/0001/2.pdf")
    other_dossier = entry(world, nva, "2020/003/0002/1.pdf")

    with pytest.raises(HTTPException) as error:
        bulk_submit(world, nva, [first, other_dossier])

    assert error.value.status_code == 409
    detail = error.value.detail
    assert detail["code"] == "submit_whole_dossier"
    assert detail["items"] == [{"submission_id": second.id, "file": "2020/003/0001/2.pdf"}]
    assert "• 2020/003/0001/2.pdf" in detail["message"]
    assert statuses(world, [first, second, other_dossier]) == ["draft", "draft", "draft"]


def test_whole_dossier_is_submitted(world):
    nva = world["nva"]
    first = entry(world, nva, "2020/003/0001/1.pdf")
    second = entry(world, nva, "2020/003/0001/2.pdf")
    # Bản đã nộp và bản của dossier khác không bắt phải chọn.
    entry(world, nva, "2020/003/0001/3.pdf", status="pending_review")
    other_dossier = entry(world, nva, "2020/003/0002/1.pdf")

    result = bulk_submit(world, nva, [first, second])

    assert result["processed_count"] == 2
    assert statuses(world, [first, second, other_dossier]) == ["pending_review", "pending_review", "draft"]


def test_other_peoples_drafts_do_not_block(world):
    nva, nvb = world["nva"], world["nvb"]
    mine = entry(world, nva, "2020/003/0001/1.pdf")
    theirs = entry(world, nvb, "2020/003/0001/2.pdf")

    assert bulk_submit(world, nva, [mine])["processed_count"] == 1
    assert statuses(world, [mine, theirs]) == ["pending_review", "draft"]


def test_same_dossier_name_in_another_box_does_not_block(world):
    nva = world["nva"]
    here = entry(world, nva, "2020/003/0001/1.pdf")
    other_box = entry(world, nva, "2020/004/0001/1.pdf", folder="project/1/2020/004")

    assert bulk_submit(world, nva, [here])["processed_count"] == 1
    assert statuses(world, [here, other_box]) == ["pending_review", "draft"]


def test_admin_may_still_submit_a_single_record(world):
    # Trang admin giữ ô chọn từng bản (TG15): Admin nộp lẻ được, kể cả bản nháp của chính mình.
    admin = world["admin"]
    first = entry(world, admin, "2020/003/0001/1.pdf")
    second = entry(world, admin, "2020/003/0001/2.pdf")

    assert bulk_submit(world, admin, [first])["processed_count"] == 1
    assert statuses(world, [first, second]) == ["pending_review", "draft"]


def test_single_record_update_cannot_submit_part_of_a_dossier(world):
    nva = world["nva"]
    sub = entry(world, nva, "2020/003/0001/1.pdf")
    sibling = entry(world, nva, "2020/003/0001/2.pdf")
    request = submissions.SubmitRequest(
        template_id=world["template"].id, data={"_pdf_relative_path": "2020/003/0001/1.pdf"},
        status="pending_review",
    )
    with pytest.raises(HTTPException) as error:
        submissions.api_update_submission(
            sub.id, request, lease_token=None, current_user=user_dict(nva), db=world["db"],
        )
    assert error.value.status_code == 409
    assert error.value.detail["code"] == "submit_whole_dossier"
    assert error.value.detail["items"] == [{"submission_id": sibling.id, "file": "2020/003/0001/2.pdf"}]
    assert statuses(world, [sub, sibling]) == ["draft", "draft"]
