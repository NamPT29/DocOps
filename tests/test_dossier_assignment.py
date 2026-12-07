"""XH2–XH4: giao việc theo bộ hồ sơ (dossier_assignments).

XH2: quyền nhập / kiểm của mỗi PDF theo bộ chứa PDF. Hộp giao trước XH2 (chỉ có cột của hộp) không mang sang (D8).
XH3 (người dùng chọn 07/12/2026): Admin giao / thu hồi / chuyển giao từng bộ cho CẢ người nhập lẫn người kiểm
(BR-04 theo bộ); không tự chia (D6); hạn riêng từng bộ áp cho cả người kiểm (trước XH5 "kiểm xong" = bộ đã có kết
quả trong dossier_entry_qc_results).
XH4: người nhập tự xin 1 bộ (Q2–Q6): nộp xong mọi bộ đang giữ trong dự án mới xin tiếp; bộ theo Năm → Hộp → Hồ sơ.
"""

import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from server.models import (
    AssignedDocument,
    AssignedDocumentReviewAssignment,
    DossierAssignment,
    Project,
    ProjectCase,
    ProjectAssignmentHistory,
    ProjectDocumentAsset,
    ProjectMember,
    ProjectPolicy,
    ProjectReportUnit,
    Submission,
    SubmissionReviewAssignment,
    SubmissionReviewHistory,
    Template,
    User,
)
from server.database import get_utc_now
from server.models_entry_qc import DossierEntryQcResult
from server.repositories.project_workspace_repository import ProjectWorkspaceRepository
from server.repositories.submission_repository import SubmissionRepository
from server.routers.projects import (
    DossierAssignRequest,
    DossierRevokeRequest,
    api_assign_dossier,
    api_input_request_status,
    api_list_action_needed_dossiers,
    api_list_project_dossiers,
    api_request_input_dossier,
    api_revoke_dossier,
)
from server.services.dossier_assignment_service import (
    assign_dossier,
    input_request_status,
    list_action_needed_dossiers,
    project_dossiers,
    request_input_dossier,
    revoke_dossier,
)
from server.services.project_admin_service import update_project_members
from server.services.project_workspace_service import sync_project_assets_to_documents
from server.utils.dossier_utils import dossier_folder_key, natural_key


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


D7 = "2020/003/0007"
D8 = "2020/003/0008"


def _admin_user(seeded):
    admin = seeded["admin"]
    return {"id": admin.id, "username": admin.username, "full_name": admin.username, "role": "admin",
            "session_id": "test-session"}


def _assign(db, seeded, folder_key, role, user, box="box3"):
    return assign_dossier(db, project_id=seeded["project"].id, case_id=seeded[box].id, folder_key=folder_key,
                          role=role, user_id=user.id, actor_user_id=seeded["admin"].id)


def _revoke(db, seeded, folder_key, role, new_user=None, reason="overdue", note=None, box="box3"):
    return revoke_dossier(db, project_id=seeded["project"].id, case_id=seeded[box].id, folder_key=folder_key,
                          role=role, reason_code=reason, note=note,
                          new_user_id=new_user.id if new_user else None, actor_user_id=seeded["admin"].id)


def _http_error(call):
    with pytest.raises(HTTPException) as caught:
        call()
    return caught.value.status_code, caught.value.detail


def _submission(db, seeded, name, *, status, created_by):
    submission = Submission(
        assigned_document_id=seeded["assets"][name].assigned_document_id,
        template_id=seeded["project"].template_id, created_by_user_id=created_by.id, data_json="{}", status=status,
    )
    db.add(submission)
    db.flush()
    return submission


def _submission_reviewers(db, submissions):
    rows = {row.submission_id: row.reviewer_user_id for row in db.query(SubmissionReviewAssignment).all()}
    return [rows.get(submission.id) for submission in submissions]


def test_list_project_dossiers_shows_every_dossier_and_eligible_users(db, seeded):
    project = seeded["project"]
    locked = _user(db, "nhap-khoa")
    locked.is_locked = True
    ctv = _user(db, "kiem-ctv")
    ctv.account_type = "ctv"
    ctv.expires_on = date.today() + timedelta(days=30)
    db.add_all([
        ProjectMember(project_id=project.id, user_id=locked.id, member_role="input"),
        ProjectMember(project_id=project.id, user_id=ctv.id, member_role="reviewer"),
    ])
    db.commit()
    _assign(db, seeded, D7, "input", seeded["input1"])

    data = api_list_project_dossiers(project.id, current_user=_admin_user(seeded), db=db)["data"]
    assert [(item["folder_key"], item["label"], item["pdf_count"]) for item in data["dossiers"]] == [
        (D7, "2020 / Hộp 3 / Hồ sơ 0007", 2),
        (D8, "2020 / Hộp 3 / Hồ sơ 0008", 1),
        ("2020/004", "2020 / Hộp 4", 1),
    ]
    first = data["dossiers"][0]
    assert first["input"]["user_id"] == seeded["input1"].id and first["reviewer"] is None
    assert "document_ids" not in first and "all_document_ids" not in first
    # Người bị khóa không được chọn; CTV không được làm người kiểm tra (D10).
    assert [user["username"] for user in data["eligible_users"]["input"]] == ["nhap-1", "nhap-2"]
    assert [user["username"] for user in data["eligible_users"]["reviewer"]] == ["kiem-1"]


def test_assign_input_and_reviewer_per_dossier(db, seeded):
    project, box3 = seeded["project"], seeded["box3"]
    input1, reviewer = seeded["input1"], seeded["reviewer"]
    db.add(ProjectPolicy(project_id=project.id, box_deadline_days=5))  # "Hạn giao" của dự án
    db.commit()

    result = api_assign_dossier(
        project.id,
        DossierAssignRequest(case_id=box3.id, folder_key=D7, role="input", user_id=input1.id),
        current_user=_admin_user(seeded), db=db,
    )
    assert (result["label"], result["role"], result["user_id"]) == ("2020 / Hộp 3 / Hồ sơ 0007", "input", input1.id)
    _assign(db, seeded, D7, "reviewer", reviewer)

    # Chỉ bộ 0007 được giao; bộ 0008 cùng hộp vẫn "chưa giao".
    assert _owners(db, seeded) == {"a": input1.id, "b": input1.id, "c": None, "d": None}
    assert _reviewers(db, seeded) == {"a": reviewer.id, "b": reviewer.id, "c": None, "d": None}
    row = db.query(DossierAssignment).filter_by(folder_key=D7, role="input").one()
    assert row.assigned_by_user_id == seeded["admin"].id
    assert row.deadline_days == 5
    assert row.due_at - row.assigned_at == timedelta(days=5)
    reviewer_row = db.query(DossierAssignment).filter_by(folder_key=D7, role="reviewer").one()
    assert reviewer_row.due_at - reviewer_row.assigned_at == timedelta(days=5)  # hạn áp cho cả người kiểm
    history = db.query(ProjectAssignmentHistory).order_by(ProjectAssignmentHistory.id).all()
    assert [(item.folder_key, item.assignment_role, item.from_user_id, item.to_user_id, item.reason)
            for item in history] == [
        (D7, "input", None, input1.id, "manual_assignment"),
        (D7, "reviewer", None, reviewer.id, "manual_assignment"),
    ]

    # Bộ đã có người ở vai trò đó: phải thu hồi / chuyển giao, không giao chồng.
    assert _http_error(lambda: _assign(db, seeded, D7, "input", seeded["input2"])) == (
        409, "Bộ hồ sơ đã có người nhập",
    )


def test_assign_rejects_invalid_targets(db, seeded):
    project = seeded["project"]
    input1, input2, reviewer = seeded["input1"], seeded["input2"], seeded["reviewer"]
    outsider = _user(db, "ngoai-du-an")
    db.commit()

    assert _http_error(lambda: _assign(db, seeded, D7, "checker", input1))[0] == 400
    assert _http_error(lambda: _assign(db, seeded, "2020/003/0099", "input", input1))[0] == 404
    assert _http_error(lambda: _assign(db, seeded, D7, "input", outsider)) == (
        409, "Người dùng không thuộc nhóm nhập liệu của dự án",
    )
    assert _http_error(lambda: _assign(db, seeded, D7, "reviewer", input1)) == (
        409, "Người dùng không thuộc nhóm kiểm tra của dự án",
    )
    input2.is_locked = True
    db.commit()
    assert _http_error(lambda: _assign(db, seeded, D7, "input", input2)) == (409, "Tài khoản người nhận đang bị khóa")

    # CTV không được làm người kiểm tra (D10) dù có trong nhóm kiểm tra.
    ctv = _user(db, "kiem-ctv")
    ctv.account_type = "ctv"
    ctv.expires_on = date.today() + timedelta(days=30)
    db.add(ProjectMember(project_id=project.id, user_id=ctv.id, member_role="reviewer"))
    db.commit()
    assert _http_error(lambda: _assign(db, seeded, D7, "reviewer", ctv))[0] == 409

    # BR-04 theo bộ: một người vừa nhập vừa kiểm cùng bộ thì bị chặn, ở cả hai chiều; bộ khác thì được.
    db.add(ProjectMember(project_id=project.id, user_id=input1.id, member_role="reviewer"))
    db.commit()
    _assign(db, seeded, D7, "input", input1)
    br04 = "Không được giao người nhập trùng với người kiểm tra của bộ hồ sơ (BR-04)"
    assert _http_error(lambda: _assign(db, seeded, D7, "reviewer", input1)) == (409, br04)
    _assign(db, seeded, D8, "reviewer", input1)
    assert _http_error(lambda: _assign(db, seeded, D8, "input", input1)) == (409, br04)
    _assign(db, seeded, D7, "reviewer", reviewer)
    assert _http_error(lambda: _revoke(db, seeded, D7, "reviewer", new_user=input1)) == (409, br04)

    # D9: dự án đã khóa bàn giao thì không giao / thu hồi được.
    project.handover_locked_at = get_utc_now()
    db.commit()
    assert _http_error(lambda: _assign(db, seeded, D8, "input", input2))[0] == 423
    assert _http_error(lambda: _revoke(db, seeded, D7, "input"))[0] == 423


def test_transfer_and_revoke_per_role(db, seeded):
    project, box3 = seeded["project"], seeded["box3"]
    admin, input1, input2, reviewer = seeded["admin"], seeded["input1"], seeded["input2"], seeded["reviewer"]
    _assign(db, seeded, D7, "input", input1)
    _assign(db, seeded, D8, "input", input1)
    _assign(db, seeded, D7, "reviewer", reviewer)

    result = api_revoke_dossier(
        project.id,
        DossierRevokeRequest(case_id=box3.id, folder_key=D7, role="input", reason="overdue", new_user_id=input2.id),
        current_user=_admin_user(seeded), db=db,
    )
    assert (result["assigned_user_id"], result["user_id"]) == (input2.id, input2.id)
    # Chỉ bộ 0007 đổi người nhập; bộ 0008 và người kiểm bộ 0007 giữ nguyên.
    assert _active(db, box3) == {D7: input2.id, D8: input1.id}
    assert _active(db, box3, "reviewer") == {D7: reviewer.id}
    assert _owners(db, seeded) == {"a": input2.id, "b": input2.id, "c": input1.id, "d": None}
    ended = db.query(DossierAssignment).filter(DossierAssignment.ended_at.is_not(None)).one()
    assert (ended.folder_key, ended.role, ended.user_id, ended.ended_by_user_id, ended.end_reason) == (
        D7, "input", input1.id, admin.id, "Quá hạn",
    )
    new_row = db.query(DossierAssignment).filter_by(folder_key=D7, role="input", ended_at=None).one()
    assert new_row.assigned_at == ended.ended_at
    assert new_row.due_at - new_row.assigned_at == timedelta(days=new_row.deadline_days)  # hạn tính lại từ lúc chuyển

    _revoke(db, seeded, D7, "reviewer", reason="other", note="nghỉ phép")
    assert _active(db, box3, "reviewer") == {}
    assert _reviewers(db, seeded) == {"a": None, "b": None, "c": None, "d": None}
    assert _active(db, box3) == {D7: input2.id, D8: input1.id}
    last = db.query(ProjectAssignmentHistory).order_by(ProjectAssignmentHistory.id.desc()).first()
    assert (last.folder_key, last.assignment_role, last.from_user_id, last.to_user_id, last.reason) == (
        D7, "reviewer", reviewer.id, None, "Khác: nghỉ phép",
    )

    assert _http_error(lambda: _revoke(db, seeded, D7, "reviewer")) == (409, "Bộ hồ sơ chưa giao người kiểm tra")
    assert _http_error(lambda: _revoke(db, seeded, D7, "input", new_user=input2))[0] == 409
    assert _http_error(lambda: _revoke(db, seeded, D7, "input", reason="khong-co"))[0] == 400
    assert _http_error(lambda: _revoke(db, seeded, D7, "input", reason="other", note="  "))[0] == 400


def test_reviewer_transfer_moves_unreviewed_submissions_of_the_dossier(db, seeded):
    input1, reviewer = seeded["input1"], seeded["reviewer"]
    second_reviewer = _user(db, "kiem-2")
    db.add(ProjectMember(project_id=seeded["project"].id, user_id=second_reviewer.id, member_role="reviewer"))
    db.commit()
    _assign(db, seeded, D7, "input", input1)
    _assign(db, seeded, D8, "input", input1)
    _assign(db, seeded, D7, "reviewer", reviewer)
    _assign(db, seeded, D8, "reviewer", reviewer)
    pending = _submission(db, seeded, "a", status="pending_review", created_by=input1)
    confirmed = _submission(db, seeded, "b", status="pending_review", created_by=input1)
    completed = _submission(db, seeded, "b", status="completed", created_by=input1)
    other_dossier = _submission(db, seeded, "c", status="pending_review", created_by=input1)
    submissions = [pending, confirmed, completed, other_dossier]
    db.add_all([SubmissionReviewAssignment(submission_id=item.id, reviewer_user_id=reviewer.id)
                for item in submissions])
    db.add(SubmissionReviewHistory(submission_id=confirmed.id, event_type="review_confirmed",
                                   input_user_id=input1.id, reviewer_user_id=reviewer.id,
                                   baseline_data_json="{}", reviewer_data_json="{}"))
    db.commit()

    _revoke(db, seeded, D7, "reviewer", new_user=second_reviewer)
    # Phiếu chưa kiểm của bộ 0007 đi theo người kiểm mới; phiếu đã kiểm / đã duyệt và bộ khác giữ nguyên.
    assert _submission_reviewers(db, submissions) == [second_reviewer.id, reviewer.id, reviewer.id, reviewer.id]

    _revoke(db, seeded, D7, "reviewer")
    assert _submission_reviewers(db, submissions) == [None, reviewer.id, reviewer.id, reviewer.id]

    _assign(db, seeded, D7, "reviewer", reviewer)
    assert _submission_reviewers(db, submissions) == [reviewer.id, reviewer.id, reviewer.id, reviewer.id]


def test_member_removal_releases_their_dossiers(db, seeded):
    project, box3 = seeded["project"], seeded["box3"]
    admin, input1, input2, reviewer = seeded["admin"], seeded["input1"], seeded["input2"], seeded["reviewer"]
    _assign(db, seeded, D7, "input", input1)
    _assign(db, seeded, D8, "input", input2)
    _assign(db, seeded, D7, "reviewer", reviewer)
    pending = _submission(db, seeded, "a", status="pending_review", created_by=input1)
    db.add(SubmissionReviewAssignment(submission_id=pending.id, reviewer_user_id=reviewer.id))
    db.commit()

    result = update_project_members(db, project_id=project.id, input_user_ids=[input2.id], reviewer_user_ids=[],
                                    changed_by_user_id=admin.id)

    assert (result["input_dossiers_released"], result["reviewer_dossiers_released"]) == (1, 1)
    # Không tự chia lại (D6): bộ của người bị gỡ về "chưa giao", người còn lại giữ nguyên bộ của mình.
    assert _active(db, box3) == {D8: input2.id}
    assert _active(db, box3, "reviewer") == {}
    assert _owners(db, seeded) == {"a": None, "b": None, "c": input2.id, "d": None}
    assert _submission_reviewers(db, [pending]) == [None]
    released = db.query(DossierAssignment).filter(DossierAssignment.ended_at.is_not(None)).all()
    assert {(row.folder_key, row.role, row.end_reason) for row in released} == {
        (D7, "input", "member_removed"), (D7, "reviewer", "member_removed"),
    }


def _make_overdue(db, folder_key, role):
    row = db.query(DossierAssignment).filter_by(folder_key=folder_key, role=role, ended_at=None).one()
    row.due_at = get_utc_now() - timedelta(hours=5)
    db.commit()


def test_action_needed_lists_overdue_unfinished_dossiers_of_both_roles(db, seeded):
    project, box3 = seeded["project"], seeded["box3"]
    input1, input2, reviewer = seeded["input1"], seeded["input2"], seeded["reviewer"]
    _assign(db, seeded, D7, "input", input1)
    _assign(db, seeded, D8, "input", input2)
    _assign(db, seeded, D7, "reviewer", reviewer)
    _assign(db, seeded, D8, "reviewer", reviewer)
    assert list_action_needed_dossiers(db) == []  # chưa quá hạn

    for folder_key in (D7, D8):
        _make_overdue(db, folder_key, "input")
        _make_overdue(db, folder_key, "reviewer")
    # Bộ 0007: mọi PDF đã nộp (Chờ duyệt / Đã duyệt) -> người nhập xong. Bộ 0008: mới lưu nháp -> chưa xong.
    _submission(db, seeded, "a", status="pending_review", created_by=input1)
    _submission(db, seeded, "b", status="completed", created_by=input1)
    _submission(db, seeded, "c", status="draft", created_by=input2)
    # Bộ 0008 đã có kết quả Check nhập -> người kiểm xong; bộ 0007 chưa có -> người kiểm quá hạn.
    db.add(DossierEntryQcResult(project_id=project.id, case_id=box3.id, folder_key=D8,
                                threshold_percent=Decimal("5.00"), passed=True))
    db.commit()

    items = api_list_action_needed_dossiers(project_id=project.id, current_user=_admin_user(seeded), db=db)["data"]
    assert [(item["folder_key"], item["role"], item["assignee_user_id"], item["issues"]) for item in items] == [
        (D7, "reviewer", reviewer.id, ["overdue"]),
        (D8, "input", input2.id, ["overdue"]),
    ]
    assert items[0]["label"] == "2020 / Hộp 3 / Hồ sơ 0007" and items[0]["role_label"] == "người kiểm tra"
    assert all(item["is_overdue"] and item["overdue_hours"] >= 4 for item in items)

    # Người giữ bị khóa: cần xử lý dù chưa quá hạn.
    _assign(db, seeded, "2020/004", "input", input1, box="box4")
    input1.is_locked = True
    db.commit()
    locked = [item for item in list_action_needed_dossiers(db) if item["folder_key"] == "2020/004"]
    assert [(item["issues"], item["assignee_locked"], item["is_overdue"]) for item in locked] == [
        (["user_locked"], True, False),
    ]


# --- XH4: người nhập tự xin bộ hồ sơ ------------------------------------------------------------------------------


def _as_user(user):
    return {"id": user.id, "username": user.username, "full_name": user.username, "role": user.role,
            "session_id": "test-session"}


def _request(db, seeded, user):
    return request_input_dossier(db, project_id=seeded["project"].id, user_id=user.id)


def _status(db, seeded, user):
    return input_request_status(db, project_id=seeded["project"].id, user_id=user.id)


def _submit_all(db, seeded, names, user, status="pending_review"):
    for name in names:
        _submission(db, seeded, name, status=status, created_by=user)
    db.commit()


def test_natural_order_of_boxes_and_dossiers():
    assert sorted(["2020/10", "2020/9", "2019/100", "2020/009a"], key=natural_key) == [
        "2019/100", "2020/9", "2020/009a", "2020/10",
    ]

    class Row:
        def __init__(self, **values):
            self.__dict__.update(values)

    boxes = {key: Row(id=index, case_key=key, display_name=key) for index, key in enumerate(["2020/10", "2020/9"])}
    rows = [
        (Row(relative_path="2020/10/1/a.pdf", assigned_document_id=1, original_filename="a.pdf"), boxes["2020/10"]),
        (Row(relative_path="2020/9/12/a.pdf", assigned_document_id=2, original_filename="a.pdf"), boxes["2020/9"]),
        (Row(relative_path="2020/9/2/a.pdf", assigned_document_id=3, original_filename="a.pdf"), boxes["2020/9"]),
    ]
    assert [key for _case, key in project_dossiers(rows)] == ["2020/9/2", "2020/9/12", "2020/10/1"]


def test_request_input_gives_one_whole_dossier_in_order_then_waits_for_submission(db, seeded):
    project, box3 = seeded["project"], seeded["box3"]
    input1 = seeded["input1"]
    db.add(ProjectPolicy(project_id=project.id, box_deadline_days=4))
    db.commit()

    status = api_input_request_status(project.id, current_user=_as_user(input1), db=db)["data"]
    assert (status["held"], status["can_request"], status["blocked_reason"], status["available_count"]) == (
        [], True, None, 3,
    )

    result = api_request_input_dossier(project.id, current_user=_as_user(input1), db=db)
    assert (result["case_id"], result["folder_key"], result["label"], result["pdf_count"]) == (
        box3.id, D7, "2020 / Hộp 3 / Hồ sơ 0007", 2,
    )
    row = db.query(DossierAssignment).filter_by(ended_at=None).one()
    assert (row.folder_key, row.role, row.user_id, row.assigned_by_user_id, row.deadline_days) == (
        D7, "input", input1.id, input1.id, 4,
    )
    assert row.due_at - row.assigned_at == timedelta(days=4)
    history = db.query(ProjectAssignmentHistory).one()
    assert (history.folder_key, history.assignment_role, history.to_user_id, history.reason) == (
        D7, "input", input1.id, "self_request",
    )
    # Nhận nguyên bộ: mọi PDF của bộ 0007 về người xin, bộ 0008 cùng hộp chưa giao.
    assert _owners(db, seeded) == {"a": input1.id, "b": input1.id, "c": None, "d": None}

    # Q3: còn PDF chưa nộp (chưa nhập / nháp / bị trả lại) thì chưa xin được bộ mới.
    status = _status(db, seeded, input1)
    assert [(item["folder_key"], item["document_count"], item["submitted_count"], item["done"])
            for item in status["held"]] == [(D7, 2, 0, False)]
    assert status["can_request"] is False
    assert status["blocked_reason"] == (
        "Nộp duyệt xong 1 bộ hồ sơ đang giữ rồi mới xin bộ mới: 2020 / Hộp 3 / Hồ sơ 0007."
    )
    assert _http_error(lambda: _request(db, seeded, input1)) == (409, status["blocked_reason"])
    _submit_all(db, seeded, ["a"], input1)
    _submit_all(db, seeded, ["b"], input1, status="draft")
    assert _http_error(lambda: _request(db, seeded, input1))[0] == 409
    _submit_all(db, seeded, ["b"], input1, status="rejected")
    assert _http_error(lambda: _request(db, seeded, input1))[0] == 409

    # Mọi PDF văn bản có bản mới nhất Chờ duyệt / Đã duyệt: xin tiếp được, nhận bộ kế tiếp; bộ cũ vẫn ghi là đang giữ.
    _submit_all(db, seeded, ["b"], input1, status="completed")
    assert _status(db, seeded, input1)["can_request"] is True
    assert _request(db, seeded, input1)["folder_key"] == D8
    held = _status(db, seeded, input1)["held"]
    assert [(item["folder_key"], item["done"]) for item in held] == [(D8, False), (D7, True)]


def test_request_input_skips_taken_finished_and_own_review_dossiers(db, seeded):
    project = seeded["project"]
    input1, input2 = seeded["input1"], seeded["input2"]
    db.add(ProjectMember(project_id=project.id, user_id=input1.id, member_role="reviewer"))
    db.commit()
    _assign(db, seeded, D7, "input", input2)            # bộ 0007 đã có người nhập
    _assign(db, seeded, D8, "reviewer", input1)         # bộ 0008: input1 là người kiểm (BR-04)
    _submission(db, seeded, "d", status="pending_review", created_by=input2)  # bộ hộp 4 đã nộp xong (chờ kiểm)
    db.commit()

    assert _status(db, seeded, input1)["available_count"] == 0
    assert _http_error(lambda: _request(db, seeded, input1)) == (409, "Dự án hết bộ hồ sơ chờ nhập.")

    # Người khác xin được bộ 0008 (nhập dở, có nháp của người cũ: nhận luôn các bản nháp, D8).
    _submission(db, seeded, "c", status="draft", created_by=input1)
    db.commit()
    assert _request(db, seeded, _member(db, seeded, "nhap-3"))["folder_key"] == D8
    assert _document(db, seeded["assets"]["c"]).assigned_to_user_id == _user_id(db, "nhap-3")


def _member(db, seeded, username):
    user = _user(db, username)
    db.add(ProjectMember(project_id=seeded["project"].id, user_id=user.id, member_role="input"))
    db.commit()
    return user


def _user_id(db, username):
    return db.query(User).filter_by(username=username).one().id


def test_request_input_blocked_cases(db, seeded):
    project, input1 = seeded["project"], seeded["input1"]

    # Chỉ thành viên nhóm nhập liệu (Admin không thuộc nhóm cũng không tự xin).
    status = _status(db, seeded, seeded["reviewer"])
    assert (status["can_request"], status["blocked_reason"]) == (False, "Bạn không thuộc nhóm nhập liệu của dự án.")
    assert _http_error(lambda: _request(db, seeded, seeded["admin"]))[0] == 409

    # D10: CTV còn hạn xin được việc nhập; CTV hết hạn thì không.
    ctv = _member(db, seeded, "ctv-nhap")
    ctv.account_type = "ctv"
    ctv.expires_on = date.today() - timedelta(days=1)
    db.commit()
    assert _http_error(lambda: _request(db, seeded, ctv)) == (409, "Tài khoản của bạn đang bị khóa hoặc đã hết hạn.")
    ctv.expires_on = date.today() + timedelta(days=10)
    db.commit()
    assert _request(db, seeded, ctv)["folder_key"] == D7

    # Q6: bộ chưa nộp xong ở dự án khác không chặn việc xin ở dự án này.
    other = Project(
        name="Dự án khác", root_folder_name="khac", template_id=project.template_id,
        template_name_snapshot="t", template_filename_snapshot="t.xlsx", case_level=2, report_mode="pdf",
        created_by_user_id=seeded["admin"].id,
    )
    db.add(other)
    db.flush()
    other_box = ProjectCase(project_id=other.id, case_key="2020/001", display_name="Hộp 1")
    db.add(other_box)
    db.flush()
    db.add(ProjectMember(project_id=other.id, user_id=input1.id, member_role="input"))
    _add_pdf(db, other, other_box, "2020/001/0001/x.pdf")
    db.add(DossierAssignment(project_id=other.id, case_id=other_box.id, folder_key="2020/001/0001", role="input",
                             user_id=input1.id))
    db.commit()
    assert _request(db, seeded, input1)["folder_key"] == D8

    # Q5: Admin vẫn giao tay thêm cho người đang giữ bộ chưa nộp xong.
    _assign(db, seeded, "2020/004", "input", input1, box="box4")
    assert set(_active(db, seeded["box4"]).values()) == {input1.id}

    # D9: dự án đã khóa bàn giao thì không xin được.
    project.handover_locked_at = get_utc_now()
    db.commit()
    assert _status(db, seeded, input2 := seeded["input2"])["blocked_reason"] == (
        "Dự án đã khóa bàn giao, không nhận thêm hồ sơ."
    )
    assert _http_error(lambda: _request(db, seeded, input2))[0] == 423
