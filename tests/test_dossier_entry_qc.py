"""XH5: Check nhập liệu theo bộ hồ sơ (Q8, D2, D3). XH6: bộ không đạt trả về người nhập, xác nhận (D4).

Người dùng chọn 07/12/2026: chốt được khi mọi PDF văn bản (không tính bìa) của bộ đã duyệt; cổng Chuẩn hóa của hộp
đổi ngay sang "mọi bộ của hộp đã qua Check nhập"; bỏ "Admin duyệt kèm lý do" (D4). Người chốt: người kiểm tra đang giữ
bộ hoặc Admin; không ai chốt bộ có bản nhập của chính mình (BR-04).
"""

import json
from datetime import datetime
from decimal import Decimal

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from server.main import app
from server.models import (
    DossierAssignment,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectMember,
    ProjectPolicy,
    ProjectReportUnit,
    ProjectStage,
    Submission,
    SubmissionQualityAssessment,
    Template,
    User,
)
from server.models_entry_qc import CaseEntryQcResult, DossierEntryQcResult
from server.routers.projects import api_input_request_status, api_list_project_dossiers, api_request_input_dossier
from server.routers.workflow import (
    DossierEntryQcRequest,
    api_acknowledge_dossier_entry_qc,
    api_finalize_dossier_entry_qc,
    api_get_dossier_entry_qc,
    api_workflow_my_work,
)
from server.services import entry_qc_service, workflow_service
from server.services.dossier_assignment_service import list_action_needed_dossiers, open_dossier_work
from server.services.project_workspace_service import sync_project_assets_to_documents

D07, D08, BOX4 = "2020/003/0007", "2020/003/0008", "2020/004"


def _user(db, username, role="user"):
    user = User(username=username, password="hash", role=role, full_name=f"Tên {username}")
    db.add(user)
    db.flush()
    return user


def _actor(user):
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role,
            "session_id": "s"}


def _add_pdf(db, project, case_row, relative_path):
    report = ProjectReportUnit(project_id=project.id, case_id=case_row.id, report_key=relative_path.casefold(),
                               display_name=relative_path.rsplit("/", 1)[-1])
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
def w(db):
    admin = _user(db, "admin-xh5", role="admin")
    nhap, kiem, kiem2 = _user(db, "nhap-xh5"), _user(db, "kiem-xh5"), _user(db, "kiem2-xh5")
    template = Template(name="Mẫu XH5", filename="xh5.xlsx")
    db.add(template)
    db.flush()
    project = Project(
        name="Dự án XH5", root_folder_name="xh5", template_id=template.id,
        template_name_snapshot=template.name, template_filename_snapshot=template.filename,
        case_level=2, report_mode="pdf", created_by_user_id=admin.id,
        form_schema_json_snapshot=json.dumps([]), template_config_json_snapshot=json.dumps({}),
    )
    db.add(project)
    db.flush()
    db.add(ProjectPolicy(project_id=project.id, error_threshold_percent=Decimal("5")))
    for position, key in enumerate(("data_entry", "entry_qc", "normalization", "handover")):
        db.add(ProjectStage(project_id=project.id, stage_key=key, position=position, is_enabled=True))
    db.add_all([
        ProjectMember(project_id=project.id, user_id=nhap.id, member_role="input"),
        ProjectMember(project_id=project.id, user_id=kiem.id, member_role="reviewer"),
        ProjectMember(project_id=project.id, user_id=kiem2.id, member_role="reviewer"),
    ])
    box3 = ProjectCase(project_id=project.id, case_key="2020/003", display_name="2020 / Hộp 3")
    box4 = ProjectCase(project_id=project.id, case_key="2020/004", display_name="2020 / Hộp 4")
    db.add_all([box3, box4])
    db.flush()
    assets = {
        "a": _add_pdf(db, project, box3, "2020/003/0007/a.pdf"),
        "b": _add_pdf(db, project, box3, "2020/003/0007/b.pdf"),
        "bia": _add_pdf(db, project, box3, "2020/003/0007/bia.pdf"),
        "c": _add_pdf(db, project, box3, "2020/003/0008/c.pdf"),
        "d": _add_pdf(db, project, box4, "2020/004/d.pdf"),
    }
    for case_row, folder_key in ((box3, D07), (box3, D08), (box4, BOX4)):
        db.add(DossierAssignment(project_id=project.id, case_id=case_row.id, folder_key=folder_key, role="reviewer",
                                 user_id=kiem.id, assigned_by_user_id=admin.id))
    sync_project_assets_to_documents(db, project_id=project.id)
    db.commit()
    return {"admin": admin, "nhap": nhap, "kiem": kiem, "kiem2": kiem2, "project": project,
            "box3": box3, "box4": box4, "assets": assets}


def _submit(db, w, name, *, total, errors, status="completed", by=None, error_report=False):
    by = by or w["nhap"]
    submission = Submission(assigned_document_id=w["assets"][name].assigned_document_id,
                            created_by_user_id=by.id, status=status, data_json="{}")
    db.add(submission)
    db.flush()
    db.add(SubmissionQualityAssessment(submission_id=submission.id, input_user_id=by.id, visible_field_count=total,
                                       changed_field_count=errors, is_error_report=error_report,
                                       baseline_data_json="{}"))
    db.commit()
    return submission


def _get(db, w, folder_key, user, box="box3"):
    return api_get_dossier_entry_qc(w["project"].id, w[box].id, folder_key, current_user=_actor(user), db=db)["data"]


def _finalize(db, w, folder_key, user, box="box3"):
    request = DossierEntryQcRequest(case_id=w[box].id, folder_key=folder_key)
    return api_finalize_dossier_entry_qc(w["project"].id, request, current_user=_actor(user), db=db)["data"]


def _error(call):
    with pytest.raises(HTTPException) as caught:
        call()
    return caught.value


def _code(call):
    error = _error(call)
    return error.status_code, (error.detail.get("code") if isinstance(error.detail, dict) else error.detail)


def test_rate_and_pass_are_computed_per_dossier(db, w):
    # Bộ 07: a 3/50, b 1/50 (bìa không tính) -> 4/100 = 4% < 5% đạt. Bộ 08 cùng hộp: 9/100 -> không đạt.
    _submit(db, w, "a", total=50, errors=3, error_report=True)
    _submit(db, w, "b", total=50, errors=1)
    _submit(db, w, "c", total=100, errors=9)
    live = _get(db, w, D07, w["kiem"])["live"]
    assert (live["error_fields"], live["total_fields"], live["rate_percent"]) == (4, 100, 4.0)
    assert (live["reports_assessed"], live["reports_total"], live["error_reports"]) == (2, 2, 1)
    assert live["would_pass"] is True
    assert _get(db, w, D08, w["kiem"])["live"]["rate_percent"] == 9.0

    data = _finalize(db, w, D07, w["kiem"])
    assert (data["passed"], data["rate_percent"], data["threshold_percent"], data["state"]) == (True, 4.0, 5.0, "passed")
    assert data["created_by_name"] == "Tên kiem-xh5"
    failed = _finalize(db, w, D08, w["kiem"])
    assert (failed["passed"], failed["state"]) == (False, "failed")

    rows = {row.folder_key: row for row in db.query(DossierEntryQcResult).all()}
    assert set(rows) == {D07, D08}
    assert rows[D07].round == 1 and rows[D07].case_id == w["box3"].id and rows[D07].project_id == w["project"].id
    assert (rows[D07].error_fields, rows[D07].total_fields, rows[D07].reports_total) == (4, 100, 2)
    assert rows[D07].created_by_user_id == w["kiem"].id
    assert db.query(CaseEntryQcResult).count() == 0, "không ghi kết quả theo hộp nữa"


def test_threshold_boundary_and_saved_threshold(db, w):
    _submit(db, w, "c", total=100, errors=5)
    _submit(db, w, "d", total=10000, errors=499)
    assert _finalize(db, w, D08, w["kiem"])["passed"] is False, "5% với ngưỡng 5%: không đạt (phải dưới ngưỡng)"
    assert _finalize(db, w, BOX4, w["kiem"], box="box4")["passed"] is True, "4,99% đạt"
    policy = db.query(ProjectPolicy).filter_by(project_id=w["project"].id).one()
    policy.error_threshold_percent = Decimal("50")
    db.commit()
    data = _get(db, w, D08, w["kiem"])
    assert data["result"]["threshold_percent"] == 5.0, "kết quả giữ ngưỡng đã dùng lúc chốt"
    assert data["live"]["threshold_percent"] == 50.0


def test_finalize_requires_every_text_pdf_approved(db, w):
    sub_a = _submit(db, w, "a", total=10, errors=0)
    sub_b = _submit(db, w, "b", total=10, errors=0, status="pending_review")
    data = _get(db, w, D07, w["kiem"])
    assert (data["documents_approved"], data["documents_total"], data["review_done"]) == (1, 2, False)
    assert data["can_finalize"] is False and data["blocked_code"] == "entry_qc_not_done"
    assert "1/2" in data["blocked_reason"]
    assert _code(lambda: _finalize(db, w, D07, w["kiem"])) == (409, "entry_qc_not_done")
    # Bản mới nhất là bản quyết định: bản cũ đã duyệt, bản mới bị trả lại -> chưa xong.
    sub_b.status = "completed"
    db.add(Submission(assigned_document_id=sub_a.assigned_document_id, created_by_user_id=w["nhap"].id,
                      status="rejected", data_json="{}"))
    db.commit()
    assert _code(lambda: _finalize(db, w, D07, w["kiem"])) == (409, "entry_qc_not_done")
    db.query(Submission).filter_by(status="rejected").delete()
    db.commit()
    # Bìa không nhập vẫn chốt được.
    data = _get(db, w, D07, w["kiem"])
    assert (data["documents_approved"], data["documents_total"], data["can_finalize"]) == (2, 2, True)
    assert _finalize(db, w, D07, w["kiem"])["state"] == "passed"
    assert _code(lambda: _finalize(db, w, D07, w["kiem"])) == (409, "already_finalized")
    assert db.query(DossierEntryQcResult).count() == 1


def test_finalize_without_fields_is_refused(db, w):
    db.add(Submission(assigned_document_id=w["assets"]["c"].assigned_document_id,
                      created_by_user_id=w["nhap"].id, status="completed", data_json="{}"))
    db.commit()
    assert _get(db, w, D08, w["kiem"])["live"] is None
    assert _code(lambda: _finalize(db, w, D08, w["kiem"])) == (409, "no_fields")


def test_only_the_holding_reviewer_or_admin_may_check(db, w):
    _submit(db, w, "c", total=10, errors=0)
    # Người kiểm khác của dự án (không giữ bộ), người nhập: 403.
    for user in (w["kiem2"], w["nhap"]):
        assert _error(lambda: _get(db, w, D08, user)).status_code == 403
        assert _error(lambda: _finalize(db, w, D08, user)).status_code == 403
    assert db.query(DossierEntryQcResult).count() == 0
    # Bộ không có / hộp của dự án khác: 404.
    assert _error(lambda: _get(db, w, "2020/003/0099", w["admin"])).status_code == 404
    other = Project(name="Khác", root_folder_name="khac", template_id=w["project"].template_id,
                    template_name_snapshot="T", template_filename_snapshot="t", case_level=2, report_mode="pdf",
                    created_by_user_id=w["admin"].id)
    db.add(other)
    db.commit()
    error = _error(lambda: api_get_dossier_entry_qc(other.id, w["box3"].id, D08,
                                                    current_user=_actor(w["admin"]), db=db))
    assert error.status_code == 404
    # Admin chốt được dù không giữ bộ.
    assert _finalize(db, w, D08, w["admin"])["created_by_name"] == "Tên admin-xh5"


def test_self_review_is_blocked_even_for_admin(db, w):
    _submit(db, w, "c", total=10, errors=0, by=w["kiem"])
    data = _get(db, w, D08, w["kiem"])
    assert (data["can_finalize"], data["blocked_code"]) == (False, "self_review")
    assert _code(lambda: _finalize(db, w, D08, w["kiem"])) == (409, "self_review")
    _submit(db, w, "d", total=10, errors=0, by=w["admin"])
    assert _code(lambda: _finalize(db, w, BOX4, w["admin"], box="box4")) == (409, "self_review")
    assert db.query(DossierEntryQcResult).count() == 0


def test_finalize_is_refused_on_handover_locked_project(db, w):
    _submit(db, w, "c", total=10, errors=0)
    w["project"].handover_locked_at = datetime(2026, 12, 1)
    db.commit()
    assert _error(lambda: _finalize(db, w, D08, w["kiem"])).status_code == 423
    assert db.query(DossierEntryQcResult).count() == 0


def test_request_model_rejects_empty_folder_key():
    with pytest.raises(ValidationError):
        DossierEntryQcRequest(case_id=1, folder_key="")


def _gate(db, w, box="box3"):
    return entry_qc_service.check_entry_qc_gate(db, w["project"].id, w[box].id)


def _result(w, folder_key, *, passed, acknowledged=False, box="box3"):
    return DossierEntryQcResult(
        project_id=w["project"].id, case_id=w[box].id, folder_key=folder_key, round=1, reports_total=1,
        reports_assessed=1, error_reports=0, total_fields=100, error_fields=1 if passed else 9,
        rate_percent=Decimal("1" if passed else "9"), threshold_percent=Decimal("5"), passed=passed,
        created_by_user_id=w["kiem"].id,
        acknowledged_at=datetime(2026, 12, 7) if acknowledged else None,
        acknowledged_by_user_id=w["nhap"].id if acknowledged else None,
    )


def test_box_gate_needs_every_dossier_cleared(db, w):
    gate = _gate(db, w)
    assert gate["code"] == "entry_qc_not_finalized" and "2/2" in gate["message"]
    # Kết quả theo hộp cũ không tính cho bộ hồ sơ (D8).
    db.add(CaseEntryQcResult(project_id=w["project"].id, case_id=w["box3"].id, round=1, passed=True,
                             threshold_percent=Decimal("5")))
    db.add(_result(w, D07, passed=True))
    db.commit()
    gate = _gate(db, w)
    assert gate["blocked"] and gate["code"] == "entry_qc_not_finalized"
    assert "1/2" in gate["message"] and "Hồ sơ 0008" in gate["message"]
    db.add(_result(w, D08, passed=False))
    db.commit()
    gate = _gate(db, w)
    assert gate["code"] == "entry_qc_failed" and "9.0%" in gate["message"] and "5.0%" in gate["message"]
    assert "xác nhận" in gate["message"]
    row = db.query(DossierEntryQcResult).filter_by(folder_key=D08).one()
    row.acknowledged_at, row.acknowledged_by_user_id = datetime(2026, 12, 7), w["nhap"].id
    db.commit()
    assert _gate(db, w) == {"blocked": False, "code": None, "message": None}
    # Hộp 4 riêng: chưa chốt.
    assert _gate(db, w, "box4")["code"] == "entry_qc_not_finalized"


def test_normalization_transition_uses_dossier_gate(db, w):
    """XH8 (D5): Chuẩn hóa theo cả dự án: cổng Check nhập theo bộ của mọi hộp (chi tiết: tests/test_project_stages.py)."""
    actor = _actor(w["admin"])
    error = _error(lambda: workflow_service.transition_project_stage(
        db, project_id=w["project"].id, stage_key="normalization", action="start", actor=actor))
    assert error.status_code == 409 and error.detail["code"] == "entry_qc_not_finalized"
    for key, box in ((D07, "box3"), (D08, "box3"), (BOX4, "box4")):
        db.add(_result(w, key, passed=True, box=box))
    db.commit()
    result = workflow_service.transition_project_stage(
        db, project_id=w["project"].id, stage_key="normalization", action="start", actor=actor)
    assert result["statuses"]["normalization"] == "in_progress"


def test_resolve_route_is_gone():
    # app.routes không liệt kê route của router con (FastAPI bọc lại), nên đọc bảng đường dẫn OpenAPI.
    paths = app.openapi()["paths"]
    assert not [path for path in paths if "entry-qc/resolve" in path or "entry-qc/round1" in path
                or path.startswith("/api/projects/{project_id}/workflow/cases/{case_id}/entry-qc")]
    assert not hasattr(entry_qc_service, "resolve_round1")
    assert "/api/projects/{project_id}/workflow/dossiers/entry-qc" in paths
    assert "/api/projects/{project_id}/workflow/dossiers/entry-qc/finalize" in paths


def test_my_work_lists_held_unfinalized_dossiers(db, w):
    _submit(db, w, "a", total=10, errors=0)
    _submit(db, w, "b", total=10, errors=0)
    _submit(db, w, "c", total=10, errors=0, status="pending_review")
    items = api_workflow_my_work(w["project"].id, current_user=_actor(w["kiem"]), db=db)["data"]
    assert [(item["folder_key"], item["gate_code"], item["documents_approved"], item["documents_total"])
            for item in items] == [
        (D07, "entry_qc_ready", 2, 2), (D08, "entry_qc_waiting_review", 0, 1), (BOX4, "entry_qc_waiting_review", 0, 1)]
    assert items[0]["display_name"] == "2020 / Hộp 3 / Hồ sơ 0007" and items[0]["stage_key"] == "entry_qc"
    _finalize(db, w, D07, w["kiem"])
    items = api_workflow_my_work(w["project"].id, current_user=_actor(w["kiem"]), db=db)["data"]
    assert [item["folder_key"] for item in items] == [D08, BOX4], "bộ đã chốt không còn là việc"
    # Người kiểm khác của dự án không giữ bộ nào: không có việc.
    assert api_workflow_my_work(w["project"].id, current_user=_actor(w["kiem2"]), db=db)["data"] == []
    # XH7a: Check nhập bắt buộc ở mọi dự án: dòng cấu hình cũ tắt bước này (dữ liệu trước XH7a) vẫn coi như bật.
    db.query(ProjectStage).filter_by(project_id=w["project"].id, stage_key="entry_qc").one().is_enabled = False
    db.commit()
    assert [item["folder_key"] for item in api_workflow_my_work(
        w["project"].id, current_user=_actor(w["kiem"]), db=db)["data"]] == [D08, BOX4]


def test_admin_dossier_list_and_action_needed_show_result(db, w):
    _submit(db, w, "c", total=100, errors=9)
    _finalize(db, w, D08, w["kiem"])
    dossiers = {item["folder_key"]: item for item in
                api_list_project_dossiers(w["project"].id, current_user=_actor(w["admin"]), db=db)["data"]["dossiers"]}
    assert dossiers[D07]["entry_qc"] is None
    assert (dossiers[D08]["entry_qc"]["state"], dossiers[D08]["entry_qc"]["rate_percent"]) == ("failed", 9.0)
    # Người kiểm quá hạn: bộ đã chốt (D2 "kiểm xong") không còn trong Hồ sơ cần xử lý.
    for row in db.query(DossierAssignment).filter_by(role="reviewer").all():
        row.due_at = datetime(2020, 1, 1)
    db.commit()
    overdue = {item["folder_key"] for item in list_action_needed_dossiers(db, project_id=w["project"].id)}
    assert overdue == {D07, BOX4}


# --- XH6 (D4): bộ không đạt trả về người nhập; người đang giữ vai nhập xác nhận đã xem ---------------------------


def _hold_input(db, w, folder_key, user=None, box="box3"):
    db.add(DossierAssignment(project_id=w["project"].id, case_id=w[box].id, folder_key=folder_key, role="input",
                             user_id=(user or w["nhap"]).id, assigned_by_user_id=w["admin"].id))
    db.commit()


def _ack(db, w, folder_key, user, box="box3"):
    request = DossierEntryQcRequest(case_id=w[box].id, folder_key=folder_key)
    return api_acknowledge_dossier_entry_qc(w["project"].id, request, current_user=_actor(user), db=db)["data"]


def _input_status(db, w, user=None):
    return api_input_request_status(w["project"].id, current_user=_actor(user or w["nhap"]), db=db)["data"]


def test_failed_dossier_is_returned_to_input_holder_with_error_files(db, w):
    _hold_input(db, w, D07)
    _submit(db, w, "a", total=50, errors=0)
    _submit(db, w, "b", total=50, errors=5)
    _finalize(db, w, D07, w["kiem"])  # 5/100 = 5%: không đạt
    held = {item["folder_key"]: item for item in _input_status(db, w)["held"]}
    item = held[D07]
    assert (item["entry_qc"]["state"], item["entry_qc"]["rate_percent"]) == ("failed", 5.0)
    assert [(f["name"], f["changed_field_count"], f["relative_path"]) for f in item["error_files"]] == [
        ("b.pdf", 5, "2020/003/0007/b.pdf")], "chỉ file có ô người kiểm đã sửa (bản nhập mới nhất)"
    status = _input_status(db, w)
    assert status["can_request"] is False
    assert "xác nhận 1 bộ hồ sơ đã có kết quả Check nhập" in status["blocked_reason"] and "Hồ sơ 0007" in status["blocked_reason"]
    assert status["held"][0]["folder_key"] == D07, "bộ chờ xác nhận lên đầu"
    assert _code(lambda: api_request_input_dossier(w["project"].id, current_user=_actor(w["nhap"]), db=db)) == (
        409, status["blocked_reason"])
    assert entry_qc_service.check_entry_qc_gate(db, w["project"].id, w["box3"].id)["blocked"]

    data = _ack(db, w, D07, w["nhap"])
    assert (data["state"], data["acknowledged_by_name"]) == ("acknowledged", "Tên nhap-xh5")
    row = db.query(DossierEntryQcResult).filter_by(folder_key=D07).one()
    assert row.acknowledged_by_user_id == w["nhap"].id and row.acknowledged_at is not None
    assert row.passed is False and float(row.rate_percent) == 5.0, "kết quả không đạt vẫn lưu để thống kê"
    status = _input_status(db, w)
    assert status["can_request"] is True and status["blocked_reason"] is None
    assert status["held"][0]["entry_qc"]["state"] == "acknowledged"
    assert status["held"][0]["error_files"], "đã xác nhận vẫn xem lại được file lỗi"
    assert _code(lambda: _ack(db, w, D07, w["nhap"])) == (409, "already_acknowledged")
    # Bộ 0007 đã qua; hộp 3 còn bộ 0008 chưa chốt.
    gate = entry_qc_service.check_entry_qc_gate(db, w["project"].id, w["box3"].id)
    assert gate["code"] == "entry_qc_not_finalized" and "1/2" in gate["message"]


def test_passed_dossier_needs_no_acknowledgement(db, w):
    _hold_input(db, w, D08)
    _submit(db, w, "c", total=100, errors=1)
    assert _code(lambda: _ack(db, w, D08, w["nhap"])) == (409, "not_finalized")
    _finalize(db, w, D08, w["kiem"])
    item = _input_status(db, w)["held"][0]
    assert (item["entry_qc"]["state"], item["error_files"]) == ("passed", [])
    assert _input_status(db, w)["can_request"] is True
    assert _code(lambda: _ack(db, w, D08, w["nhap"])) == (409, "not_failed")


def test_only_the_current_input_holder_may_acknowledge(db, w):
    other = _user(db, "nhap2-xh5")
    db.add(ProjectMember(project_id=w["project"].id, user_id=other.id, member_role="input"))
    _hold_input(db, w, D08)
    _submit(db, w, "c", total=100, errors=9)
    _finalize(db, w, D08, w["kiem"])
    # Người kiểm, Admin (D4: không duyệt thay), người nhập khác không giữ bộ: 403.
    for user in (w["kiem"], w["admin"], other):
        assert _error(lambda: _ack(db, w, D08, user)).status_code == 403
    assert db.query(DossierEntryQcResult).filter_by(folder_key=D08).one().acknowledged_at is None
    # Chuyển giao vai nhập (XH3): người mới xác nhận được, người cũ thì không.
    row = db.query(DossierAssignment).filter_by(folder_key=D08, role="input").one()
    row.ended_at = datetime(2026, 12, 7)
    db.flush()
    _hold_input(db, w, D08, user=other)
    assert _error(lambda: _ack(db, w, D08, w["nhap"])).status_code == 403
    assert _ack(db, w, D08, other)["acknowledged_by_name"] == "Tên nhap2-xh5"
    assert _error(lambda: _ack(db, w, "2020/003/0099", other)).status_code == 404


def test_acknowledge_is_refused_on_handover_locked_project(db, w):
    _hold_input(db, w, D08)
    _submit(db, w, "c", total=100, errors=9)
    _finalize(db, w, D08, w["kiem"])
    w["project"].handover_locked_at = datetime(2026, 12, 1)
    db.commit()
    assert _error(lambda: _ack(db, w, D08, w["nhap"])).status_code == 423
    assert db.query(DossierEntryQcResult).filter_by(folder_key=D08).one().acknowledged_at is None


def test_dossier_waiting_for_acknowledgement_is_listed_first(db, w):
    _hold_input(db, w, D07)
    _hold_input(db, w, D08)
    _submit(db, w, "a", total=50, errors=0)
    _submit(db, w, "b", total=50, errors=0)
    _submit(db, w, "c", total=10, errors=5)
    _finalize(db, w, D07, w["kiem"])
    _finalize(db, w, D08, w["kiem"])
    held = _input_status(db, w)["held"]
    assert [(item["folder_key"], item["entry_qc"]["state"]) for item in held] == [
        (D08, "failed"), (D07, "passed")], "bộ không đạt chờ xác nhận lên trước bộ đứng trước theo thứ tự"


# --- XC1 (08/12/2026): kiểm xong file chờ người nhập xác nhận; chốt rồi người nhập xác nhận cả bộ một lần -----------

WAIT = "pending_input_confirmation"


def _review_history(db, w, submission, baseline, reviewed):
    from server.models import SubmissionReviewHistory

    db.add(SubmissionReviewHistory(
        submission_id=submission.id, event_type="review_confirmed", input_user_id=w["nhap"].id,
        reviewer_user_id=w["kiem"].id, baseline_data_json=json.dumps(baseline),
        reviewer_data_json=json.dumps(reviewed), visible_field_count=len(reviewed), changed_field_count=1))
    submission.data_json = json.dumps(reviewed)
    db.commit()


def test_reviewer_finalizes_when_files_wait_for_input_confirmation(db, w):
    _hold_input(db, w, D07)
    _submit(db, w, "a", total=50, errors=0, status=WAIT)
    _submit(db, w, "b", total=50, errors=1, status="pending_review")
    item = _input_status(db, w)["held"][0]
    assert (item["submitted_count"], item["done"]) == (2, True), "file chờ xác nhận là đã nộp"
    assert _input_status(db, w)["can_request"] is True, "nộp xong, chưa chốt: người nhập vẫn xin được bộ mới"
    data = _get(db, w, D07, w["kiem"])
    assert (data["documents_approved"], data["documents_total"], data["blocked_code"]) == (1, 2, "entry_qc_not_done")
    assert data["blocked_reason"] == "Bộ hồ sơ chưa kiểm xong: đã kiểm 1/2 PDF văn bản."
    reviewer_items = entry_qc_service.list_reviewer_dossiers(db, project_id=w["project"].id, user_id=w["kiem"].id)
    assert {i["folder_key"]: i["documents_approved"] for i in reviewer_items}[D07] == 1
    db.query(Submission).filter_by(status="pending_review").update({"status": WAIT})
    db.commit()
    data = _get(db, w, D07, w["kiem"])
    assert (data["documents_approved"], data["can_finalize"], data["review_done"]) == (2, True, True)
    reviewer_items = entry_qc_service.list_reviewer_dossiers(db, project_id=w["project"].id, user_id=w["kiem"].id)
    assert {i["folder_key"]: i["gate_code"] for i in reviewer_items}[D07] == "entry_qc_ready"
    result = _finalize(db, w, D07, w["kiem"])
    assert (result["passed"], result["state"]) == (True, "passed_unconfirmed")
    # Chốt xong người kiểm xin được bộ mới: bộ đã chốt không còn trong việc của người kiểm.
    reviewer_items = entry_qc_service.list_reviewer_dossiers(db, project_id=w["project"].id, user_id=w["kiem"].id)
    assert D07 not in {i["folder_key"] for i in reviewer_items}


def test_passed_dossier_with_waiting_files_needs_whole_dossier_confirmation(db, w):
    _hold_input(db, w, D07)
    sync_project_assets_to_documents(db, project_id=w["project"].id)
    sub_a = _submit(db, w, "a", total=50, errors=1, status=WAIT)
    _review_history(db, w, sub_a, {"so": "1"}, {"so": "12"})
    sub_b = _submit(db, w, "b", total=50, errors=0, status=WAIT)
    sub_bia = _submit(db, w, "bia", total=5, errors=0, status=WAIT)
    _finalize(db, w, D07, w["kiem"])  # 1/105 < 5%: đạt
    item = {i["folder_key"]: i for i in _input_status(db, w)["held"]}[D07]
    assert (item["entry_qc"]["state"], item["section"]) == ("passed_unconfirmed", "active")
    assert [f["name"] for f in item["error_files"]] == ["a.pdf"], "bộ đạt cũng cho xem file người kiểm đã sửa"
    status = _input_status(db, w)
    assert status["can_request"] is False and "Hồ sơ 0007" in status["blocked_reason"]
    gate = entry_qc_service.check_entry_qc_gate(db, w["project"].id, w["box3"].id)
    assert gate["blocked"] is True
    assert _get(db, w, D07, w["kiem"])["state"] == "passed_unconfirmed"
    open_work = {(r["folder_key"], r["role"]) for r in open_dossier_work(db, project_id=w["project"].id)}
    assert (D07, "input") in open_work, "thống kê: người nhập còn việc xác nhận bộ"
    dossiers = api_list_project_dossiers(w["project"].id, current_user=_actor(w["admin"]), db=db)["data"]["dossiers"]
    assert {d["folder_key"]: d["entry_qc"] and d["entry_qc"]["state"] for d in dossiers}[D07] == "passed_unconfirmed"

    data = _ack(db, w, D07, w["nhap"])  # bộ đã chốt bị khóa sửa (D11), xác nhận cả bộ vẫn chạy
    assert (data["state"], data["confirmed_files"], data["acknowledged_by_name"]) == ("passed", 3, "Tên nhap-xh5")
    for submission in (sub_a, sub_b, sub_bia):
        db.refresh(submission)
        assert (submission.status, submission.is_checked) == ("completed", True)
    assert json.loads(sub_a.data_json)["so"] == "12", "giữ giá trị người kiểm đã sửa"
    from server.models import SubmissionReviewHistory
    events = db.query(SubmissionReviewHistory).filter_by(submission_id=sub_a.id, event_type="input_confirmed").all()
    assert [(e.confirmed_by_user_id, e.changed_field_count) for e in events] == [(w["nhap"].id, 0)]
    item = {i["folder_key"]: i for i in _input_status(db, w)["held"]}[D07]
    assert (item["entry_qc"]["state"], item["section"]) == ("passed", "history")
    assert _input_status(db, w)["can_request"] is True
    open_work = {(r["folder_key"], r["role"]) for r in open_dossier_work(db, project_id=w["project"].id)}
    assert (D07, "input") not in open_work
    assert _code(lambda: _ack(db, w, D07, w["nhap"])) == (409, "not_failed")


def test_failed_dossier_confirmation_completes_waiting_files(db, w):
    _hold_input(db, w, D08)
    sync_project_assets_to_documents(db, project_id=w["project"].id)
    sub_c = _submit(db, w, "c", total=100, errors=9, status=WAIT)
    _finalize(db, w, D08, w["kiem"])
    assert _get(db, w, D08, w["kiem"])["state"] == "failed"
    data = _ack(db, w, D08, w["nhap"])
    assert (data["state"], data["confirmed_files"]) == ("acknowledged", 1)
    db.refresh(sub_c)
    assert sub_c.status == "completed"


def test_project_gate_waits_for_passed_dossier_confirmation(db, w):
    for folder_key, box in ((D07, "box3"), (D08, "box3"), (BOX4, "box4")):
        _hold_input(db, w, folder_key, box=box)
    sync_project_assets_to_documents(db, project_id=w["project"].id)
    _submit(db, w, "a", total=50, errors=0, status=WAIT)
    _submit(db, w, "b", total=50, errors=0)
    _submit(db, w, "c", total=100, errors=0)
    _submit(db, w, "d", total=100, errors=0)
    for folder_key, box in ((D07, "box3"), (D08, "box3"), (BOX4, "box4")):
        _finalize(db, w, folder_key, w["kiem"], box=box)
    gate = entry_qc_service.check_project_entry_qc_gate(db, w["project"].id)
    assert (gate["blocked"], gate["code"]) == (True, "entry_qc_unconfirmed")
    assert "Hồ sơ 0007" in gate["message"] and "Hồ sơ 0008" not in gate["message"], "bộ đạt cũ đã hoàn thành coi như qua"
    _ack(db, w, D07, w["nhap"])
    assert entry_qc_service.check_project_entry_qc_gate(db, w["project"].id)["blocked"] is False


def test_reviewer_list_keeps_reviewed_files_until_dossier_is_finalized(db, w):
    """D18 (XC2): "Hồ sơ cần kiểm tra" của người kiểm giữ file đã kiểm của bộ chưa chốt; chốt bộ thì file ẩn đi."""
    from server.models import SubmissionReviewAssignment
    from server.routers.submissions import api_get_review_folder_submissions
    from server.utils.folder_utils import folder_path_key

    _hold_input(db, w, D07)
    _hold_input(db, w, D08)
    sync_project_assets_to_documents(db, project_id=w["project"].id)
    folder = f"project/{w['project'].id}/2020/003"
    old_a = _submit(db, w, "a", total=10, errors=0, status="completed")  # bản cũ của cùng PDF a
    rows = {"a_old": old_a}
    for name, status in (("a", WAIT), ("b", "pending_review"), ("c", "completed")):
        rows[name] = _submit(db, w, name, total=10, errors=0, status=status)
    for submission in rows.values():
        submission.folder_path = folder
        submission.folder_path_key = folder_path_key(folder)
        db.add(SubmissionReviewAssignment(submission_id=submission.id, reviewer_user_id=w["kiem"].id))
    db.commit()

    def listed():
        data = api_get_review_folder_submissions(folder, current_user=_actor(w["kiem"]), db=db)
        return {item["id"]: item["status"] for item in data["data"]}, data["pagination"]["total"]

    items, total = listed()
    assert items == {rows["b"].id: "pending_review", rows["a"].id: WAIT, rows["c"].id: "completed"}, (
        "bản chờ duyệt, cùng bản mới nhất đã kiểm của bộ chưa chốt; bản cũ hơn của cùng PDF không hiện")
    assert total == 3
    rows["b"].status = WAIT
    db.commit()
    _finalize(db, w, D07, w["kiem"])
    items, total = listed()
    assert items == {rows["c"].id: "completed"} and total == 1, "bộ 0007 đã chốt: file đã kiểm ẩn, bộ 0008 còn"
