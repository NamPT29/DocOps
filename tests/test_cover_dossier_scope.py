"""Bìa theo thư mục hồ sơ (TG5): dự án theo hộp, mỗi hồ sơ trong hộp có bìa riêng.

Tài liệu dự án có folder_group = "project/<id>/<mã hộp>" cho mọi PDF trong hộp, nên trước đây bìa
dùng chung cho cả hộp. Nay cấp 1 = thư mục hồ sơ chứa PDF, cấp 2 = hộp.
"""
import json
from itertools import count

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.database import Base
from server.models import AssignedDocument, AssignedDocumentPath, Submission, Template, User
from server.routers import submissions
from server.services.submission_service import SubmissionService, document_cover_folder

BOX = "project/2/hc1/1997/001"
_ids = count(1)


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'cover_dossier.sqlite3').as_posix()}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def world(db):
    owner = User(username="hc1", password="x", role="user")
    template = Template(
        name="HS", filename="hs.xlsx",
        config_json=json.dumps({"cover_cols": [1, 2], "cover_folder_level": 1}),
    )
    db.add_all([owner, template])
    db.commit()
    return owner, template


def user_dict(user):
    return {"id": user.id, "username": user.username, "full_name": user.username, "role": user.role, "session_id": "s"}


def add(db, template, user, relative_path, folder=BOX, **cols):
    """Một hồ sơ nhập của PDF `relative_path`; folder_path ở cấp hộp như tài liệu dự án thật."""
    number = next(_ids)
    document = AssignedDocument(original_filename=f"{number}.pdf", uuid_filename=f"u{number}.pdf", template_id=template.id)
    db.add(document)
    db.flush()
    if relative_path is not None:
        db.add(AssignedDocumentPath(document_id=document.id, relative_path=relative_path, upload_id=f"up-{number}"))
    sub = Submission(
        template_id=template.id,
        created_by_user_id=user.id,
        assigned_document_id=document.id,
        folder_path=folder,
        data_json=json.dumps(cols, ensure_ascii=False),
    )
    db.add(sub)
    db.commit()
    return sub


def data(db, sub):
    db.refresh(sub)
    return json.loads(sub.data_json)


@pytest.mark.parametrize(
    "folder, relative_path, expected",
    [
        (BOX, "hc1/1997/001/0001/a.pdf", f"{BOX}/0001"),
        (BOX, "HC1\\1997\\001\\HS 02\\b.pdf", f"{BOX}/HS 02"),
        (BOX, "hc1/1997/001/a.pdf", BOX),  # PDF ngay trong hộp
        (BOX, "khac/1997/001/0001/a.pdf", BOX),  # đường dẫn không khớp hộp
        (BOX, None, BOX),
        ("p/2/cv", "p/2/cv/x/a.pdf", "p/2/cv"),  # không phải tài liệu dự án
        ("", "a/b.pdf", ""),
    ],
)
def test_document_cover_folder(folder, relative_path, expected):
    assert document_cover_folder(folder, relative_path) == expected


def test_sync_updates_only_the_same_dossier_in_the_box(db, world):
    owner, template = world
    same = add(db, template, owner, "hc1/1997/001/0001/van_ban_1.pdf", col_0="Cũ", col_4="giữ nguyên")
    other_dossier = add(db, template, owner, "hc1/1997/001/0002/van_ban_1.pdf", col_0="Bìa hồ sơ 2")
    saved = add(db, template, owner, "hc1/1997/001/0001/van_ban_2.pdf", col_0="Mới", col_1="1997")

    SubmissionService.sync_cover_data(saved, template.id, {"col_0": "Mới", "col_1": "1997"}, db)
    db.commit()

    assert data(db, same) == {"col_0": "Mới", "col_1": "1997", "col_4": "giữ nguyên"}
    assert data(db, other_dossier) == {"col_0": "Bìa hồ sơ 2"}, "hồ sơ khác cùng hộp không được đổi bìa"


def test_level_two_shares_the_cover_across_the_whole_box(db, world):
    owner, template = world
    template.config_json = json.dumps({"cover_cols": [1], "cover_folder_level": 2})
    db.commit()
    other_dossier = add(db, template, owner, "hc1/1997/001/0002/a.pdf", col_0="Cũ")
    other_box = add(db, template, owner, "hc1/1997/002/0001/a.pdf", folder="project/2/hc1/1997/002", col_0="Hộp 2")
    saved = add(db, template, owner, "hc1/1997/001/0001/a.pdf", col_0="Bìa chung hộp 1")

    SubmissionService.sync_cover_data(saved, template.id, {"col_0": "Bìa chung hộp 1"}, db)
    db.commit()

    assert data(db, other_dossier)["col_0"] == "Bìa chung hộp 1"
    assert data(db, other_box)["col_0"] == "Hộp 2"


def test_cover_data_reads_the_latest_record_of_the_requested_dossier(db, world):
    owner, template = world
    add(db, template, owner, "hc1/1997/001/0001/a.pdf", col_0="Bìa hồ sơ 1", col_1="1997")
    # Mới hơn nhưng thuộc hồ sơ khác cùng hộp: không được lấy cho hồ sơ 1.
    add(db, template, owner, "hc1/1997/001/0002/a.pdf", col_0="Bìa hồ sơ 2", col_1="1998")

    def cover(folder):
        return submissions.api_get_cover_data(
            template_id=template.id, folder_path=folder, current_user=user_dict(owner), db=db
        )

    assert cover(f"{BOX}/0001")["data"] == {"col_0": "Bìa hồ sơ 1", "col_1": "1997"}
    assert cover(f"{BOX}/0002")["data"] == {"col_0": "Bìa hồ sơ 2", "col_1": "1998"}
    assert cover(f"{BOX}/0003") == {"status": "ok", "found": False, "data": {}}
    # Bản JS cũ còn trong bộ nhớ đệm gửi thư mục hộp: vẫn trả bìa mới nhất trong hộp như trước.
    assert cover(BOX)["data"]["col_0"] == "Bìa hồ sơ 2"
