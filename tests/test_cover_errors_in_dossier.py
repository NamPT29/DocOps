"""XC3 (người dùng chốt 08/12/2026): "file bìa sai chỉ tính trong bìa thôi và sửa thì phải sửa hẳn".

Bộ hồ sơ có file bìa: ô bìa chỉ tính (cả tử và mẫu tỷ lệ lỗi) ở file bìa; file văn bản không tính ô bìa. Người kiểm sửa
bìa ở file bìa thì ô bìa chép sang bản nhập mới nhất của mọi PDF khác trong bộ. Bộ không có file bìa giữ như cũ.
Khác biệt vô hình (dấu cách, cách gõ dấu) vẫn tính lỗi như cũ (người dùng chọn).
"""

import json
from decimal import Decimal

import pytest

from server.models import (
    DossierAssignment,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectPolicy,
    ProjectReportUnit,
    ProjectStage,
    Submission,
    SubmissionQualityAssessment,
    SubmissionReviewAssignment,
    Template,
    User,
)
from server.routers import submissions
from server.services.project_workspace_service import sync_project_assets_to_documents

SCHEMA = [
    {"category": "Bìa", "fields": [{"name": "col_0", "label": "Tiêu đề hồ sơ", "col_index": 0}]},
    {"category": "Văn bản", "fields": [
        {"name": "col_1", "label": "Số", "col_index": 1},
        {"name": "col_2", "label": "Trích yếu", "col_index": 2},
        {"name": "col_3", "label": "Người ký", "col_index": 3},
    ]},
]
CONFIG = {"cover_cols": [1], "cover_folder_level": 1}


def _user(db, username, role="user"):
    user = User(username=username, password="hash", role=role, full_name=f"Tên {username}")
    db.add(user)
    db.flush()
    return user


def _actor(user):
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role,
            "session_id": "s"}


@pytest.fixture()
def w(db):
    admin, nhap, kiem = _user(db, "admin-xc3", "admin"), _user(db, "nhap-xc3"), _user(db, "kiem-xc3")
    template = Template(name="Mẫu XC3", filename="xc3.xlsx", config_json=json.dumps(CONFIG))
    db.add(template)
    db.flush()
    project = Project(
        name="Dự án XC3", root_folder_name="xc3", template_id=template.id, template_name_snapshot=template.name,
        template_filename_snapshot=template.filename, case_level=2, report_mode="pdf", created_by_user_id=admin.id,
        form_schema_json_snapshot=json.dumps(SCHEMA), template_config_json_snapshot=json.dumps(CONFIG),
    )
    db.add(project)
    db.flush()
    db.add(ProjectPolicy(project_id=project.id, error_threshold_percent=Decimal("5")))
    for position, key in enumerate(("data_entry", "entry_qc")):
        db.add(ProjectStage(project_id=project.id, stage_key=key, position=position, is_enabled=True))
    box = ProjectCase(project_id=project.id, case_key="2020/003", display_name="2020 / Hộp 3")
    db.add(box)
    db.flush()
    assets = {}
    for name, path in (("bia", "2020/003/0007/BIA.pdf"), ("a", "2020/003/0007/a.pdf"),
                       ("b", "2020/003/0007/b.pdf"), ("c", "2020/003/0008/c.pdf")):
        report = ProjectReportUnit(project_id=project.id, case_id=box.id, report_key=path.casefold(),
                                   display_name=path.rsplit("/", 1)[-1])
        db.add(report)
        db.flush()
        asset = ProjectDocumentAsset(
            project_id=project.id, case_id=box.id, report_unit_id=report.id, relative_path=path,
            normalized_relative_path=path.casefold(), original_filename=path.rsplit("/", 1)[-1],
            storage_filename=f"s-{name}", content_sha256=f"{abs(hash(path)):064d}"[:64], byte_size=10,
            status="active")
        db.add(asset)
        db.flush()
        assets[name] = asset
    for folder_key in ("2020/003/0007", "2020/003/0008"):
        db.add(DossierAssignment(project_id=project.id, case_id=box.id, folder_key=folder_key, role="input",
                                 user_id=nhap.id, assigned_by_user_id=admin.id))
        db.add(DossierAssignment(project_id=project.id, case_id=box.id, folder_key=folder_key, role="reviewer",
                                 user_id=kiem.id, assigned_by_user_id=admin.id))
    sync_project_assets_to_documents(db, project_id=project.id)
    db.commit()
    return {"nhap": nhap, "kiem": kiem, "template": template, "assets": assets}


def _entered(db, w, name, **values):
    """Bản nhập chờ duyệt, ô bìa người nhập gõ sai giống nhau ở mọi file (như chép bìa của thư mục)."""
    data = {"col_0": "Tập lưu sai", "col_1": "12", "col_2": "Trích yếu", "col_3": "Người ký", **values}
    submission = Submission(assigned_document_id=w["assets"][name].assigned_document_id,
                            template_id=w["template"].id, created_by_user_id=w["nhap"].id,
                            status="pending_review", data_json=json.dumps(data, ensure_ascii=False))
    db.add(submission)
    db.flush()
    db.add(SubmissionReviewAssignment(submission_id=submission.id, reviewer_user_id=w["kiem"].id))
    db.commit()
    return submission


def _review(db, w, submission, **changes):
    lease = submissions.api_claim_submission_view(submission.id, current_user=_actor(w["kiem"]), db=db)["lease_token"]
    data = {**json.loads(submission.data_json), **changes}
    submissions.api_confirm_submission_review(submission.id, submissions.ReviewContentRequest(data=data), lease,
                                              _actor(w["kiem"]), db)
    submissions.api_release_submission_view(submission.id, current_user=_actor(w["kiem"]), db=db)
    db.refresh(submission)
    return db.get(SubmissionQualityAssessment, submission.id)


def test_cover_fields_count_only_in_the_cover_file(db, w):
    bia, a, b = _entered(db, w, "bia"), _entered(db, w, "a"), _entered(db, w, "b")
    assessment = _review(db, w, bia, col_0="Tập lưu đúng")
    assert (assessment.visible_field_count, assessment.changed_field_count) == (1, 1), "file bìa chỉ tính ô bìa"

    # Sửa bìa ở file bìa thì chép sang mọi file của bộ (kể cả file chưa kiểm), không chép sang bộ khác.
    c = _entered(db, w, "c")
    for other in (a, b):
        db.refresh(other)
        assert json.loads(other.data_json)["col_0"] == "Tập lưu đúng"
        assert other.status == "pending_review", "chỉ chép ô bìa, không đổi trạng thái"
    db.refresh(c)
    assert json.loads(c.data_json)["col_0"] == "Tập lưu sai"

    # Văn bản không tính ô bìa: kiểm file a (bìa đã chép đúng) chỉ còn lỗi ô văn bản.
    assessment = _review(db, w, a, col_1="13")
    assert (assessment.visible_field_count, assessment.changed_field_count) == (3, 1)
    assert json.loads(a.data_json)["col_0"] == "Tập lưu đúng"
    assessment = _review(db, w, b)
    assert (assessment.visible_field_count, assessment.changed_field_count) == (3, 0), (
        "bìa người nhập gõ sai ở file b không bị tính lần nữa")


def test_dossier_without_cover_file_keeps_cover_fields_in_each_text_file(db, w):
    c = _entered(db, w, "c")
    assessment = _review(db, w, c, col_0="Tập lưu đúng")
    assert (assessment.visible_field_count, assessment.changed_field_count) == (4, 1)


def test_text_file_cover_edit_is_not_copied_to_the_dossier(db, w):
    bia, a = _entered(db, w, "bia"), _entered(db, w, "a")
    _review(db, w, a, col_0="Sửa ở văn bản")
    db.refresh(bia)
    assert json.loads(bia.data_json)["col_0"] == "Tập lưu sai", "chỉ file bìa là nguồn của ô bìa"


def test_invisible_differences_still_count_as_errors(db, w):
    bia = _entered(db, w, "bia", col_0="Tập lưu")
    assessment = _review(db, w, bia, col_0="Tập lưu ")
    assert assessment.changed_field_count == 1, "người dùng chọn: dấu cách thừa vẫn tính lỗi"


def test_input_correction_on_cover_file_is_copied_to_the_dossier(db, w):
    bia, a = _entered(db, w, "bia"), _entered(db, w, "a")
    _review(db, w, bia, col_0="Người kiểm sửa")
    lease = submissions.api_claim_submission_view(bia.id, current_user=_actor(w["nhap"]), db=db)["lease_token"]
    submissions.api_confirm_input_correction(bia.id, submissions.ReviewContentRequest(data={"col_0": "Người nhập giữ"}),
                                             lease, _actor(w["nhap"]), db)
    db.refresh(a)
    assert json.loads(a.data_json)["col_0"] == "Người nhập giữ"
