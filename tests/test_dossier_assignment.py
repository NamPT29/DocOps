"""XH2: quyền nhập / kiểm của mỗi PDF theo bộ hồ sơ chứa PDF (dossier_assignments).

Cầu nối tạm tới XH3 (người dùng chọn 07/12/2026): giao / thu hồi / tự chia theo hộp ghi người đó vào mọi bộ của hộp.
Hộp giao trước XH2 (chỉ có cột của hộp, chưa có dòng theo bộ) không được mang sang (D8).
"""

import json

import pytest

from server.models import (
    AssignedDocument,
    AssignedDocumentReviewAssignment,
    DossierAssignment,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectMember,
    ProjectReportUnit,
    Submission,
    Template,
    User,
)
from server.repositories.project_workspace_repository import ProjectWorkspaceRepository
from server.repositories.submission_repository import SubmissionRepository
from server.services.dossier_assignment_service import dossier_folder_key
from server.services.project_assignment_service import (
    assign_case_input,
    assign_unassigned_project_cases,
    revoke_case_input,
)
from server.services.project_workspace_service import sync_project_assets_to_documents


@pytest.mark.parametrize(("relative_path", "case_key", "expected"), [
    ("2020/003/0007/a.pdf", "2020/003", "2020/003/0007"),
    ("2020/003/0007/phu-luc/b.pdf", "2020/003", "2020/003/0007"),
    ("2020\\003\\0008\\c.pdf", "2020/003", "2020/003/0008"),
    ("2020/003/HS-09/c.pdf", "2020/003", "2020/003/hs-09"),
    ("2020/004/d.pdf", "2020/004", "2020/004"),
    ("2021/003/0007/a.pdf", "2020/003", "2020/003"),
])
def test_dossier_folder_key(relative_path, case_key, expected):
    assert dossier_folder_key(relative_path, case_key) == expected


def _user(db, username):
    user = User(username=username, password="hash", role="user")
    db.add(user)
    db.flush()
    return user


def _add_pdf(db, project, case_row, relative_path):
    report = ProjectReportUnit(
        project_id=project.id, case_id=case_row.id,
        report_key=relative_path.casefold(), display_name=relative_path.rsplit("/", 1)[-1],
    )
    db.add(report)
    db.flush()
    asset = ProjectDocumentAsset(
        project_id=project.id, case_id=case_row.id, report_unit_id=report.id,
        relative_path=relative_path, normalized_relative_path=relative_path.casefold(),
        original_filename=relative_path.rsplit("/", 1)[-1], storage_filename=f"s-{relative_path.replace('/', '-')}",
        content_sha256=f"{abs(hash(relative_path)):064d}"[:64], byte_size=10, status="active",
    )
    db.add(asset)
    db.flush()
    return asset


@pytest.fixture()
def seeded(db):
    admin = User(username="admin-xh2", password="hash", role="admin")
    db.add(admin)
    db.flush()
    input1, input2, reviewer = _user(db, "nhap-1"), _user(db, "nhap-2"), _user(db, "kiem-1")
    template = Template(name="Mẫu XH2", filename="xh2.xlsx")
    db.add(template)
    db.flush()
    project = Project(
        name="Dự án XH2", root_folder_name="xh2", template_id=template.id,
        template_name_snapshot=template.name, template_filename_snapshot=template.filename,
        case_level=2, report_mode="pdf", created_by_user_id=admin.id,
        form_schema_json_snapshot=json.dumps([]), template_config_json_snapshot=json.dumps({}),
    )
    db.add(project)
    db.flush()
    db.add_all([
        ProjectMember(project_id=project.id, user_id=input1.id, member_role="input"),
        ProjectMember(project_id=project.id, user_id=input2.id, member_role="input"),
        ProjectMember(project_id=project.id, user_id=reviewer.id, member_role="reviewer"),
    ])
    box3 = ProjectCase(project_id=project.id, case_key="2020/003", display_name="2020 / Hộp 3")
    box4 = ProjectCase(project_id=project.id, case_key="2020/004", display_name="2020 / Hộp 4")
    db.add_all([box3, box4])
    db.flush()
    assets = {
        "a": _add_pdf(db, project, box3, "2020/003/0007/a.pdf"),
        "b": _add_pdf(db, project, box3, "2020/003/0007/b.pdf"),
        "c": _add_pdf(db, project, box3, "2020/003/0008/c.pdf"),
        "d": _add_pdf(db, project, box4, "2020/004/d.pdf"),
    }
    sync_project_assets_to_documents(db, project_id=project.id)
    db.commit()
    return {
        "admin": admin, "input1": input1, "input2": input2, "reviewer": reviewer,
        "project": project, "box3": box3, "box4": box4, "assets": assets,
    }


def _document(db, asset):
    return db.get(AssignedDocument, asset.assigned_document_id)


def _owners(db, seeded):
    return {name: _document(db, asset).assigned_to_user_id for name, asset in seeded["assets"].items()}


def _reviewers(db, seeded):
    result = {}
    for name, asset in seeded["assets"].items():
        row = db.query(AssignedDocumentReviewAssignment).filter_by(document_id=asset.assigned_document_id).first()
        result[name] = row.reviewer_user_id if row else None
    return result


def _active(db, case_row, role="input"):
    rows = db.query(DossierAssignment).filter_by(case_id=case_row.id, role=role, ended_at=None).all()
    return {row.folder_key: row.user_id for row in rows}


def test_sync_assigns_each_pdf_by_its_dossier(db, seeded):
    project, box3 = seeded["project"], seeded["box3"]
    input1, input2, reviewer = seeded["input1"], seeded["input2"], seeded["reviewer"]
    db.add_all([
        DossierAssignment(project_id=project.id, case_id=box3.id, folder_key="2020/003/0007", role="input",
                          user_id=input1.id),
        DossierAssignment(project_id=project.id, case_id=box3.id, folder_key="2020/003/0008", role="input",
                          user_id=input2.id),
        DossierAssignment(project_id=project.id, case_id=box3.id, folder_key="2020/003/0007", role="reviewer",
                          user_id=reviewer.id),
    ])
    db.flush()
    sync_project_assets_to_documents(db, project_id=project.id)
    db.commit()

    assert _owners(db, seeded) == {"a": input1.id, "b": input1.id, "c": input2.id, "d": None}
    assert _reviewers(db, seeded) == {"a": reviewer.id, "b": reviewer.id, "c": None, "d": None}

    # Không gian nhập: mỗi người chỉ thấy PDF của bộ mình giữ, dù cùng một hộp.
    workspace = ProjectWorkspaceRepository(db)
    assert {row[0].original_filename for row in workspace.list_input_workspace_assets(project.id, input1.id)} == {
        "a.pdf", "b.pdf",
    }
    assert {row[0].original_filename for row in workspace.list_input_workspace_assets(project.id, input2.id)} == {
        "c.pdf",
    }

    # Quyền sửa bản nhập và danh sách "Hồ sơ đã nhập" theo người giữ bộ, không theo người tạo.
    submission = Submission(
        assigned_document_id=seeded["assets"]["c"].assigned_document_id, template_id=project.template_id,
        created_by_user_id=input1.id, data_json="{}", status="draft",
    )
    db.add(submission)
    db.commit()
    repository = SubmissionRepository(db)
    assert repository.active_input_user_id(submission) == input2.id
    assert repository.active_input_user_ids([submission]) == {submission.id: input2.id}
    paginate = dict(status=None, template_id=None, start_date=None, end_date=None, folder_path=None,
                    page=1, page_size=20)
    assert [row.id for row in repository.paginate_for_input_user(user_id=input2.id, **paginate)[0]] == [
        submission.id,
    ]
    assert repository.paginate_for_input_user(user_id=input1.id, **paginate)[1] == 0


def test_box_column_alone_no_longer_grants_work(db, seeded):
    """D8: hộp chỉ có người ở cột của hộp (giao trước XH2), chưa có dòng theo bộ, thì các bộ là "chưa giao"."""
    box3, input1, reviewer = seeded["box3"], seeded["input1"], seeded["reviewer"]
    box3.assigned_input_user_id = input1.id
    box3.assigned_reviewer_user_id = reviewer.id
    db.flush()
    sync_project_assets_to_documents(db, project_id=seeded["project"].id)
    db.commit()

    assert set(_owners(db, seeded).values()) == {None}
    assert set(_reviewers(db, seeded).values()) == {None}
    assert db.query(DossierAssignment).count() == 0
    assert ProjectWorkspaceRepository(db).list_input_workspace_assets(seeded["project"].id, input1.id) == []


def test_assign_and_revoke_box_applies_to_every_dossier(db, seeded):
    project, box3 = seeded["project"], seeded["box3"]
    admin, input1, input2 = seeded["admin"], seeded["input1"], seeded["input2"]

    result = assign_case_input(db, project_id=project.id, case_id=box3.id, user_id=input1.id,
                               actor_user_id=admin.id)
    assert _active(db, box3) == {"2020/003/0007": input1.id, "2020/003/0008": input1.id}
    rows = db.query(DossierAssignment).filter_by(case_id=box3.id).all()
    assert {(row.assigned_by_user_id, row.deadline_days) for row in rows} == {(admin.id, result["deadline_days"])}
    assert all(row.due_at is not None for row in rows)
    assert _owners(db, seeded) == {"a": input1.id, "b": input1.id, "c": input1.id, "d": None}

    revoke_case_input(db, project_id=project.id, case_id=box3.id, reason_code="overdue", note=None,
                      new_user_id=input2.id, actor_user_id=admin.id)
    assert _active(db, box3) == {"2020/003/0007": input2.id, "2020/003/0008": input2.id}
    ended = db.query(DossierAssignment).filter(
        DossierAssignment.case_id == box3.id, DossierAssignment.ended_at.is_not(None),
    ).all()
    assert {(row.folder_key, row.user_id, row.ended_by_user_id, row.end_reason) for row in ended} == {
        ("2020/003/0007", input1.id, admin.id, "Quá hạn"),
        ("2020/003/0008", input1.id, admin.id, "Quá hạn"),
    }
    assert _owners(db, seeded) == {"a": input2.id, "b": input2.id, "c": input2.id, "d": None}

    revoke_case_input(db, project_id=project.id, case_id=box3.id, reason_code="other", note="nghỉ phép",
                      new_user_id=None, actor_user_id=admin.id)
    assert _active(db, box3) == {}
    assert set(_owners(db, seeded).values()) == {None}


def test_new_dossier_of_assigned_box_follows_box_user(db, seeded):
    project, box3, box4 = seeded["project"], seeded["box3"], seeded["box4"]
    assign_case_input(db, project_id=project.id, case_id=box3.id, user_id=seeded["input1"].id,
                      actor_user_id=seeded["admin"].id)
    # Hộp 4 giao trước XH2: chỉ có cột của hộp.
    box4.assigned_input_user_id = seeded["input2"].id
    new_asset = _add_pdf(db, project, box3, "2020/003/0009/e.pdf")
    _add_pdf(db, project, box4, "2020/004/f.pdf")
    sync_project_assets_to_documents(db, project_id=project.id)
    db.commit()

    assert _active(db, box3) == {
        "2020/003/0007": seeded["input1"].id,
        "2020/003/0008": seeded["input1"].id,
        "2020/003/0009": seeded["input1"].id,
    }
    assert _document(db, new_asset).assigned_to_user_id == seeded["input1"].id
    assert _active(db, box4) == {}
    assert _document(db, seeded["assets"]["d"]).assigned_to_user_id is None


def test_auto_split_assigns_every_dossier_for_input_and_reviewer(db, seeded):
    project, box3, box4 = seeded["project"], seeded["box3"], seeded["box4"]
    result = assign_unassigned_project_cases(db, project_id=project.id, changed_by_user_id=seeded["admin"].id)
    sync_project_assets_to_documents(db, project_id=project.id)
    db.commit()
    assert result == {"input_assigned": 2, "reviewer_assigned": 2}

    for box, keys in ((box3, {"2020/003/0007", "2020/003/0008"}), (box4, {"2020/004"})):
        assert _active(db, box) == {key: box.assigned_input_user_id for key in keys}
        assert _active(db, box, "reviewer") == {key: seeded["reviewer"].id for key in keys}
    owners = _owners(db, seeded)
    assert owners["a"] == owners["c"] == box3.assigned_input_user_id
    assert set(_reviewers(db, seeded).values()) == {seeded["reviewer"].id}


@pytest.mark.parametrize("how", ["assign", "transfer"])
def test_regiving_an_old_box_restores_its_reviewer_on_every_dossier(db, seeded, how):
    """Hộp giao trước XH2 (chỉ có cột của hộp): Admin giao / chuyển giao lại thì bộ có cả người kiểm của hộp,
    nếu không người nhập nộp duyệt sẽ bị chặn vì PDF chưa có người kiểm."""
    project, box3, admin = seeded["project"], seeded["box3"], seeded["admin"]
    box3.assigned_reviewer_user_id = seeded["reviewer"].id
    if how == "transfer":
        box3.assigned_input_user_id = seeded["input2"].id
    db.commit()

    if how == "assign":
        assign_case_input(db, project_id=project.id, case_id=box3.id, user_id=seeded["input1"].id,
                          actor_user_id=admin.id)
    else:
        revoke_case_input(db, project_id=project.id, case_id=box3.id, reason_code="overdue", note=None,
                          new_user_id=seeded["input1"].id, actor_user_id=admin.id)

    keys = {"2020/003/0007", "2020/003/0008"}
    assert _active(db, box3) == {key: seeded["input1"].id for key in keys}
    assert _active(db, box3, "reviewer") == {key: seeded["reviewer"].id for key in keys}
    assert _reviewers(db, seeded) == {
        "a": seeded["reviewer"].id, "b": seeded["reviewer"].id, "c": seeded["reviewer"].id, "d": None,
    }


def test_revoking_a_box_keeps_its_reviewer(db, seeded):
    project, box3, admin = seeded["project"], seeded["box3"], seeded["admin"]
    box3.assigned_reviewer_user_id = seeded["reviewer"].id
    db.commit()
    assign_case_input(db, project_id=project.id, case_id=box3.id, user_id=seeded["input1"].id,
                      actor_user_id=admin.id)
    revoke_case_input(db, project_id=project.id, case_id=box3.id, reason_code="overdue", note=None,
                      new_user_id=None, actor_user_id=admin.id)
    assert _active(db, box3) == {}
    assert set(_active(db, box3, "reviewer").values()) == {seeded["reviewer"].id}
