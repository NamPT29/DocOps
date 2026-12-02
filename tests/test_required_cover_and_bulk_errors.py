"""TG13: bản nhập của tệp bìa chỉ bắt buộc trường bìa; nộp cả hồ sơ báo đủ tên tệp còn thiếu trường."""
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.database import Base
from server.models import Submission, Template, User
from server.routers import submissions
from server.services.submission_service import SubmissionService, is_cover_pdf, submission_file_label

# col 1–4 là bìa (col 3 đang ẩn), col 5–7 là phần văn bản và bắt buộc.
CONFIG = {"cover_cols": [1, 2, 3, 4], "hidden_cols": [3], "required_cols": [5, 6, 7]}


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'required.sqlite3').as_posix()}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def world(db):
    author = User(username="hc1", password="x", role="user")
    template = Template(name="HS", filename="hs.xlsx", config_json=json.dumps(CONFIG))
    db.add_all([author, template])
    db.commit()
    return author, template


def user_dict(user):
    return {"id": user.id, "username": user.username, "full_name": user.username, "role": user.role, "session_id": "s"}


def draft(db, template, user, relative_path, **cols):
    data = {"_pdf_relative_path": relative_path, "_pdf_filename": relative_path.rsplit("/", 1)[-1], **cols}
    sub = Submission(
        template_id=template.id, created_by_user_id=user.id, status="draft",
        data_json=json.dumps(data, ensure_ascii=False),
    )
    db.add(sub)
    db.commit()
    return sub


@pytest.mark.parametrize(
    "name, expected",
    [
        ("BIA.pdf", True), ("bia.PDF", True), ("Bìa.pdf", True), ("BIA_01.pdf", True), ("Bia 02.pdf", True),
        ("0000281.pdf", False), ("biagio.pdf", False), ("hop_bia.pdf", False), ("", False),
    ],
)
def test_cover_pdf_is_recognized_by_file_name(name, expected):
    assert is_cover_pdf({"_pdf_filename": name}) is expected


def test_cover_name_falls_back_to_relative_path():
    assert is_cover_pdf({"_pdf_relative_path": "001\\0001\\BIA.pdf"}) is True
    assert submission_file_label({"_pdf_relative_path": "001\\0001\\BIA.pdf"}) == "001/0001/BIA.pdf"
    assert submission_file_label({}, 9) == "Hồ sơ 9"


def test_cover_record_requires_only_visible_cover_fields(db, world):
    _author, template = world
    missing = SubmissionService.missing_required_fields
    cover = {"_pdf_filename": "BIA.pdf"}
    # Bìa: chỉ các trường bìa đang hiện (col 1, 2, 4), không đòi phần văn bản, bỏ qua col 3 đang ẩn.
    assert missing(template.id, cover, db) == ["col_0", "col_1", "col_3"]
    assert missing(template.id, {**cover, "col_0": "Tập lưu", "col_1": "1997", "col_3": "421"}, db) == []
    # Văn bản: các trường bắt buộc như cũ.
    assert missing(template.id, {"_pdf_filename": "0000281.pdf"}, db) == ["col_4", "col_5", "col_6"]


def test_bulk_submit_lists_every_incomplete_file_and_submits_nothing(db, world):
    author, template = world
    complete = draft(db, template, author, "001/0001/0000281.pdf", col_4="a", col_5="b", col_6="c")
    # BIA tạo trước (id nhỏ hơn) để kiểm thông báo xếp theo tên tệp, không theo thứ tự nhập.
    missing_cover = draft(db, template, author, "001/0001/BIA.pdf", col_0="Tập lưu")
    missing_doc = draft(db, template, author, "001/0001/0000283.pdf", col_4="a")
    ok_cover = draft(db, template, author, "001/0002/BIA.pdf", col_0="x", col_1="y", col_3="z")

    with pytest.raises(HTTPException) as error:
        submissions.api_bulk_submission_action(
            submissions.BulkSubmissionActionRequest(
                submission_ids=[complete.id, missing_doc.id, missing_cover.id, ok_cover.id],
                action="submit_for_review",
            ),
            current_user=user_dict(author),
            db=db,
        )

    assert error.value.status_code == 400
    detail = error.value.detail
    assert detail["code"] == "missing_required_fields"
    assert [(item["file"], item["missing"]) for item in detail["items"]] == [
        ("001/0001/0000283.pdf", ["col_5", "col_6"]),
        ("001/0001/BIA.pdf", ["col_1", "col_3"]),
    ]
    assert detail["items"][0]["submission_id"] == missing_doc.id
    assert detail["message"].startswith("Chưa nộp duyệt bản nào vì 2 bản còn thiếu trường bắt buộc:")
    assert "• 001/0001/0000283.pdf: col_5, col_6" in detail["message"]
    assert "• 001/0001/BIA.pdf: col_1, col_3" in detail["message"]
    for sub in (complete, missing_doc, missing_cover, ok_cover):
        db.refresh(sub)
        assert sub.status == "draft", "thiếu một bản thì không nộp bản nào"
