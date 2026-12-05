"""V1: cây "Hồ sơ cần kiểm tra" và "Hồ sơ đã nhập" có tên dự án (thư mục "project/<id>/..." của hai dự án không lẫn)."""
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.database import Base
from server.models import (
    AssignedDocument,
    AssignedDocumentFolder,
    AssignedDocumentReviewAssignment,
    Project,
    Submission,
    SubmissionReviewAssignment,
    Template,
    User,
)
from server.routers import submissions
from server.services.project_workspace_service import project_id_of_folder, project_names_for_folders
from server.utils.folder_utils import folder_path_key


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'folder-names.sqlite3').as_posix()}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def as_user(user):
    return {"id": user.id, "username": user.username, "full_name": user.full_name,
            "role": user.role, "session_id": f"s-{user.username}"}


def seed(db):
    admin = User(username="v1-admin", full_name="Quản trị", password="hash", role="admin")
    author = User(username="nva", full_name="Nhân viên A", password="hash", role="user")
    reviewer = User(username="nvb", full_name="Nhân viên B", password="hash", role="user")
    template = Template(name="Mẫu V1", filename="v1.xlsx", is_active=True)
    db.add_all([admin, author, reviewer, template])
    db.flush()
    projects = []
    for name, root in (("DEMO – Phần lõi", "DEMO_LOI"), ("Số hóa phông 2021", "PHONG")):
        project = Project(name=name, root_folder_name=root, template_id=template.id,
                          template_name_snapshot=template.name, template_filename_snapshot="s/v1.xlsx",
                          case_level=2, report_mode="pdf", status="ready", created_by_user_id=admin.id)
        db.add(project)
        db.flush()
        projects.append(project)
    rows = []
    # Cùng đường dẫn hộp "2020/001" ở cả hai dự án.
    for project in projects:
        folder = f"project/{project.id}/2020/001"
        document = AssignedDocument(original_filename="01.pdf", uuid_filename=f"uuid-{project.id}.pdf",
                                    assigned_to_user_id=author.id, template_id=template.id, status="pending")
        db.add(document)
        db.flush()
        db.add(AssignedDocumentFolder(document_id=document.id, folder_group=folder))
        db.add(AssignedDocumentReviewAssignment(document_id=document.id, reviewer_user_id=reviewer.id))
        submission = Submission(template_id=template.id, created_by_user_id=author.id,
                                assigned_document_id=document.id, folder_path=folder,
                                folder_path_key=folder_path_key(folder),
                                data_json=json.dumps({"col_0": project.name}), status="pending_review")
        db.add(submission)
        db.flush()
        db.add(SubmissionReviewAssignment(submission_id=submission.id, reviewer_user_id=reviewer.id))
        rows.append((project, folder))
    legacy = Submission(template_id=template.id, created_by_user_id=author.id, folder_path="2019/1",
                        folder_path_key=folder_path_key("2019/1"), data_json="{}", status="draft")
    db.add(legacy)
    db.commit()
    return admin, author, reviewer, template, rows


def test_project_id_of_folder_reads_only_project_folders():
    assert project_id_of_folder("project/3/2021/001") == 3
    assert project_id_of_folder("project/12") == 12
    assert project_id_of_folder("2020/001") is None
    assert project_id_of_folder("project/abc/1") is None
    assert project_id_of_folder(None) is None


def test_review_folders_carry_project_names_for_reviewer_and_admin(db):
    admin, _author, reviewer, template, rows = seed(db)
    expected = {folder: project.name for project, folder in rows}

    for user in (reviewer, admin):
        folders = submissions.api_get_review_folders(template_id=template.id, current_user=as_user(user), db=db)
        assert {item["folder_path"]: item["project_name"] for item in folders["data"]} == expected

    assert project_names_for_folders(db, ["2019/1", "project/999/1"]) == {}


def test_entered_submissions_carry_project_id_and_name(db):
    _admin, author, _reviewer, template, rows = seed(db)

    listed = submissions.api_get_submissions(template_id=template.id, mine=True, page=1, page_size=20,
                                             current_user=as_user(author), db=db)
    by_folder = {item["folder_path"]: (item["project_id"], item["project_name"]) for item in listed["data"]}
    assert by_folder == {
        rows[0][1]: (rows[0][0].id, "DEMO – Phần lõi"),
        rows[1][1]: (rows[1][0].id, "Số hóa phông 2021"),
        "2019/1": (None, None),
    }
