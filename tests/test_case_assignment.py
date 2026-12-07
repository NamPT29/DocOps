"""Người nộp (submitted_by_user_id) và hàng chờ kiểm tra. Giao / thu hồi theo bộ hồ sơ: tests/test_dossier_assignment.py."""

from datetime import datetime

import pytest
from sqlalchemy import select

from server.models import (
    AssignedDocument,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectMember,
    ProjectReportUnit,
    Submission,
    SubmissionReviewAssignment,
    Template,
    User,
)
from server.utils.folder_utils import folder_path_key
from server.services.review_workflow_service import ReviewWorkflowService
from server.repositories.review_repository import ReviewRepository
from server.repositories.submission_view_repository import SubmissionViewRepository
from server.routers.submissions import api_get_next_review_submission, api_update_submission, SubmitRequest


@pytest.fixture()
def database(db):
    return db


def create_user(db, username, role="user", account_type="staff", is_locked=False, expires_on=None):
    user = User(
        username=username,
        password="hash",
        role=role,
        account_type=account_type,
        is_locked=is_locked,
        expires_on=expires_on,
    )
    db.add(user)
    db.flush()
    return user


def seed_test_project(db, *, name="Test Project", case_count=3):
    admin = create_user(db, f"admin-{name.lower().replace(' ', '-')}", role="admin")
    input1 = create_user(db, f"input1-{name.lower().replace(' ', '-')}")
    input2 = create_user(db, f"input2-{name.lower().replace(' ', '-')}")
    reviewer = create_user(db, f"rev-{name.lower().replace(' ', '-')}")
    template = Template(name=f"Template {name}", filename="template.xlsm")
    db.add(template)
    db.flush()

    project = Project(
        name=name,
        root_folder_name=f"root-{name.lower().replace(' ', '-')}",
        template_id=template.id,
        template_name_snapshot=template.name,
        template_filename_snapshot=template.filename,
        case_level=1,
        report_mode="pdf",
        created_by_user_id=admin.id,
    )
    db.add(project)
    db.flush()

    db.add_all([
        ProjectMember(project_id=project.id, user_id=input1.id, member_role="input"),
        ProjectMember(project_id=project.id, user_id=input2.id, member_role="input"),
        ProjectMember(project_id=project.id, user_id=reviewer.id, member_role="reviewer"),
    ])

    cases = []
    for i in range(1, case_count + 1):
        case = ProjectCase(
            project_id=project.id,
            case_key=f"box-{i:03d}",
            display_name=f"Hộp {i:03d}",
        )
        db.add(case)
        db.flush()

        report = ProjectReportUnit(
            project_id=project.id,
            case_id=case.id,
            report_key=f"box-{i:03d}/doc1.pdf",
            display_name="doc1.pdf",
        )
        db.add(report)
        db.flush()

        doc = AssignedDocument(
            original_filename="doc1.pdf",
            uuid_filename=f"doc-{project.id}-{case.id}.pdf",
            assigned_to_user_id=None,
            template_id=template.id,
            status="pending",
        )
        db.add(doc)
        db.flush()

        asset = ProjectDocumentAsset(
            project_id=project.id,
            case_id=case.id,
            report_unit_id=report.id,
            assigned_document_id=doc.id,
            relative_path=f"box-{i:03d}/doc1.pdf",
            normalized_relative_path=f"box-{i:03d}/doc1.pdf",
            original_filename="doc1.pdf",
            storage_filename=doc.uuid_filename,
            content_sha256="0" * 64,
            byte_size=1024,
            status="active",
        )
        db.add(asset)
        cases.append(case)

    db.flush()
    return admin, input1, input2, reviewer, project, cases, template


def test_submitted_by_user_id_and_null_safe_review_queue(database):
    admin, input1, input2, reviewer, project, cases, template = seed_test_project(database, name="P7", case_count=1)
    case = cases[0]

    # Create submission in draft by input1
    asset = database.scalars(
        select(ProjectDocumentAsset).where(ProjectDocumentAsset.case_id == case.id)
    ).first()
    sub = Submission(
        template_id=template.id,
        assigned_document_id=asset.assigned_document_id,
        data_json="{}",
        status="draft",
        created_by_user_id=input1.id,
        submitted_by_user_id=None,
        folder_path="box-001",
        folder_path_key=folder_path_key("box-001"),
    )
    database.add(sub)
    database.commit()
    assert sub.submitted_by_user_id is None

    # Condition 4: A submission with submitted_by_user_id IS NULL still shows in reviewer queue!
    sub.status = "pending_review"
    database.add(SubmissionReviewAssignment(submission_id=sub.id, reviewer_user_id=reviewer.id))
    database.commit()

    repo = ReviewRepository(database)
    # reviewer should see sub in submitted counts even when submitted_by_user_id is NULL
    counts = repo.reviewer_submitted_counts(reviewer_id=reviewer.id, template_id=None)
    assert len(counts) == 1
    assert counts[0][1] == 1

    # Submit via API transition draft -> pending_review records submitted_by_user_id
    sub.status = "draft"
    case.assigned_input_user_id = input2.id
    doc = database.scalars(
        select(AssignedDocument).where(AssignedDocument.id == asset.assigned_document_id)
    ).one()
    doc.assigned_to_user_id = input2.id
    database.commit()

    # User input2 submits it
    presence = SubmissionViewRepository(database).claim(sub.id, input2.id)
    database.commit()
    api_update_submission(
        sub_id=sub.id,
        req=SubmitRequest(
            data={},
            status="pending_review",
        ),
        lease_token=presence.lease_token,
        current_user={"id": input2.id, "role": "user", "username": input2.username},
        db=database,
    )
    database.refresh(sub)
    assert sub.status == "pending_review"
    assert sub.submitted_by_user_id == input2.id

    # input2 cannot review it (R6: submitted_by_user_id == reviewer_id)
    assert not ReviewWorkflowService.can_review_submission(sub, {"id": input2.id, "role": "user"}, database)

    # input1 cannot review it (R6: created_by_user_id == reviewer_id)
    assert not ReviewWorkflowService.can_review_submission(sub, {"id": input1.id, "role": "user"}, database)

    # reviewer CAN review it
    assert ReviewWorkflowService.can_review_submission(sub, {"id": reviewer.id, "role": "user"}, database)

    # Re-saving while pending_review does not overwrite submitted_by_user_id
    SubmissionViewRepository(database).release(sub.id, input2.id)
    admin_presence = SubmissionViewRepository(database).claim(sub.id, admin.id)
    database.commit()
    api_update_submission(
        sub_id=sub.id,
        req=SubmitRequest(
            data={"note": "updated"},
            status="pending_review",
        ),
        lease_token=admin_presence.lease_token,
        current_user={"id": admin.id, "role": "admin", "username": admin.username},
        db=database,
    )
    database.refresh(sub)
    assert sub.submitted_by_user_id == input2.id


def test_next_submission_skips_submitted_by_user_id(database):
    admin = create_user(database, "admin-next-sub", role="admin")
    user1 = create_user(database, "user1-next-sub")
    user2 = create_user(database, "user2-next-sub")

    sub_curr = Submission(
        id=9100,
        data_json="{}",
        status="pending_review",
        created_by_user_id=user1.id,
        submitted_by_user_id=user1.id,
        created_at=datetime(2026, 10, 4, 12, 0, 0),
    )
    sub_next_self = Submission(
        id=9099,
        data_json="{}",
        status="pending_review",
        created_by_user_id=user1.id,
        submitted_by_user_id=user2.id,
        created_at=datetime(2026, 10, 4, 11, 0, 0),
    )
    sub_next_valid = Submission(
        id=9098,
        data_json="{}",
        status="pending_review",
        created_by_user_id=user1.id,
        submitted_by_user_id=user1.id,
        created_at=datetime(2026, 10, 4, 10, 0, 0),
    )
    database.add_all([sub_curr, sub_next_self, sub_next_valid])
    database.flush()

    database.add_all([
        SubmissionReviewAssignment(submission_id=sub_curr.id, reviewer_user_id=user2.id),
        SubmissionReviewAssignment(submission_id=sub_next_self.id, reviewer_user_id=user2.id),
        SubmissionReviewAssignment(submission_id=sub_next_valid.id, reviewer_user_id=user2.id),
    ])
    database.commit()

    res = api_get_next_review_submission(
        current_id=sub_curr.id,
        folder_path=None,
        current_user={"id": user2.id, "role": "user", "username": user2.username},
        db=database,
    )
    assert res["status"] == "ok"
    assert res["data"] is not None
    assert res["data"]["id"] == sub_next_valid.id

