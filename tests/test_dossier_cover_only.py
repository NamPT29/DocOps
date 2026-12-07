"""XH6c: bộ chỉ có file bìa là lỗi dữ liệu (D12); trang nhập tách "Bộ hồ sơ đang giữ" / "Lịch sử" (D13).

Người dùng chọn 07/12/2026: "2. lỗi dữ liệu, 3. các bộ đã nhập lên thêm vào phần lịch sử". Bộ có PDF nhưng không có
PDF văn bản nào không được giao, không được xin, không chốt được; hiện cho Admin ở "Hồ sơ cần xử lý" và tab "Hồ sơ chờ
giao"; cổng của hộp liệt kê bộ này như bộ chưa xong.
"""

from datetime import datetime

from server.models import DossierAssignment
from server.routers.workflow import DossierEntryQcRequest, api_acknowledge_dossier_entry_qc
from server.services import entry_qc_service
from server.services.dossier_assignment_service import (
    COVER_ONLY_CODE,
    COVER_ONLY_MESSAGE,
    assign_dossier,
    input_request_status,
    list_action_needed_dossiers,
    list_project_dossiers,
    request_input_dossier,
    revoke_dossier,
)
from server.services.project_workspace_service import sync_project_assets_to_documents
from tests.test_dossier_entry_qc import (  # noqa: F401
    D07,
    D08,
    _actor,
    _add_pdf,
    _code,
    _finalize,
    _get,
    _submit,
    w,
)

D09 = "2020/003/0009"


def _cover_dossier(db, w):
    asset = _add_pdf(db, w["project"], w["box3"], f"{D09}/BIA.pdf")
    sync_project_assets_to_documents(db, project_id=w["project"].id)
    db.commit()
    return asset


def _assign(db, w, folder_key, role, user):
    return assign_dossier(db, project_id=w["project"].id, case_id=w["box3"].id, folder_key=folder_key, role=role,
                          user_id=user.id, actor_user_id=w["admin"].id)


def test_admin_list_marks_cover_only_dossier(db, w):
    _cover_dossier(db, w)
    items = {item["folder_key"]: item for item in list_project_dossiers(db, project_id=w["project"].id)["dossiers"]}
    assert (items[D09]["cover_only"], items[D09]["data_error"], items[D09]["pdf_count"]) == (
        True, COVER_ONLY_MESSAGE, 1)
    # Bộ 07 có bìa kèm PDF văn bản: không phải lỗi.
    assert (items[D07]["cover_only"], items[D07]["data_error"]) == (False, None)
    assert "tải bổ sung hoặc xóa bìa" in COVER_ONLY_MESSAGE


def test_cover_only_dossier_cannot_be_assigned_or_transferred(db, w):
    _cover_dossier(db, w)
    assert _code(lambda: _assign(db, w, D09, "input", w["nhap"])) == (409, COVER_ONLY_CODE)
    assert _code(lambda: _assign(db, w, D09, "reviewer", w["kiem2"])) == (409, COVER_ONLY_CODE)
    db.rollback()
    assert db.query(DossierAssignment).filter_by(folder_key=D09).count() == 0
    # Bộ thường vẫn giao được.
    assert _assign(db, w, D08, "input", w["nhap"])["status"] == "ok"

    # Bộ đã giao trước khi thành bộ chỉ có bìa: thu hồi được, không chuyển giao được.
    db.add(DossierAssignment(project_id=w["project"].id, case_id=w["box3"].id, folder_key=D09, role="input",
                             user_id=w["nhap"].id, assigned_by_user_id=w["admin"].id))
    db.commit()
    revoke = dict(db=db, project_id=w["project"].id, case_id=w["box3"].id, folder_key=D09, role="input",
                  reason_code="overdue", note=None, actor_user_id=w["admin"].id)
    other = w["kiem2"]
    assert _code(lambda: revoke_dossier(**revoke, new_user_id=other.id)) == (409, COVER_ONLY_CODE)
    db.rollback()
    assert revoke_dossier(**revoke, new_user_id=None)["assigned_user_id"] is None
    assert db.query(DossierAssignment).filter_by(folder_key=D09, ended_at=None).count() == 0


def test_cover_only_dossier_is_never_handed_out_on_request(db, w):
    _cover_dossier(db, w)
    # Bộ 07, 08 đã có người nhập khác; hộp 4 cũng vậy: chỉ còn bộ chỉ có bìa, không xin được.
    for folder_key, box in ((D07, "box3"), (D08, "box3"), ("2020/004", "box4")):
        db.add(DossierAssignment(project_id=w["project"].id, case_id=w[box].id, folder_key=folder_key, role="input",
                                 user_id=w["admin"].id, assigned_by_user_id=w["admin"].id))
    db.commit()
    status = input_request_status(db, project_id=w["project"].id, user_id=w["nhap"].id)
    assert (status["available_count"], status["blocked_reason"]) == (0, "Dự án hết bộ hồ sơ chờ nhập.")
    assert _code(lambda: request_input_dossier(db, project_id=w["project"].id, user_id=w["nhap"].id))[0] == 409


def test_cover_only_dossier_cannot_be_finalized(db, w):
    _cover_dossier(db, w)
    data = _get(db, w, D09, w["admin"])
    assert (data["can_finalize"], data["blocked_code"], data["blocked_reason"]) == (
        False, COVER_ONLY_CODE, COVER_ONLY_MESSAGE)
    assert _code(lambda: _finalize(db, w, D09, w["admin"])) == (409, COVER_ONLY_CODE)


def test_box_gate_lists_cover_only_dossier_as_data_error(db, w):
    _cover_dossier(db, w)
    _submit(db, w, "a", total=50, errors=0)
    _submit(db, w, "b", total=50, errors=0)
    _submit(db, w, "c", total=50, errors=0)
    _finalize(db, w, D07, w["kiem"])
    _finalize(db, w, D08, w["kiem"])
    gate = entry_qc_service.check_entry_qc_gate(db, w["project"].id, w["box3"].id)
    assert gate["blocked"] and gate["code"] == "entry_qc_not_finalized"
    assert "1/3" in gate["message"] and "Hồ sơ 0009" in gate["message"]
    assert "Trong đó 1 bộ chỉ có file bìa" in gate["message"] and "lỗi dữ liệu" in gate["message"]
    # Tải bổ sung PDF văn bản: hết lỗi dữ liệu, bộ thành bộ thường chưa chốt.
    _add_pdf(db, w["project"], w["box3"], f"{D09}/01.pdf")
    sync_project_assets_to_documents(db, project_id=w["project"].id)
    db.commit()
    gate = entry_qc_service.check_entry_qc_gate(db, w["project"].id, w["box3"].id)
    assert gate["blocked"] and "chỉ có file bìa" not in gate["message"]


def test_action_needed_lists_cover_only_dossiers_for_admin(db, w):
    _cover_dossier(db, w)
    for scope in (w["project"].id, None):
        items = list_action_needed_dossiers(db, project_id=scope)
        assert [(i["folder_key"], i["issues"], i["role"], i["role_label"], i["message"]) for i in items] == [
            (D09, ["cover_only"], None, "Lỗi dữ liệu", COVER_ONLY_MESSAGE)], "không có phân công nào quá hạn"
        assert items[0]["project_name"] == "Dự án XH5" and items[0]["label"] == "2020 / Hộp 3 / Hồ sơ 0009"
    # Quá hạn vẫn hiện, bộ chỉ có bìa lên đầu.
    for row in db.query(DossierAssignment).filter_by(role="reviewer").all():
        row.due_at = datetime(2020, 1, 1)
    db.commit()
    keys = [(item["folder_key"], item["issues"]) for item in list_action_needed_dossiers(db, project_id=None)]
    assert keys[0] == (D09, ["cover_only"]) and (D07, ["overdue"]) in keys
    # Dự án đã khóa bàn giao: không sửa được nữa, không hiện lỗi dữ liệu.
    w["project"].handover_locked_at = datetime(2026, 12, 1)
    db.commit()
    assert all(item["issues"] != ["cover_only"] for item in list_action_needed_dossiers(db, project_id=None))


def _held(db, w):
    status = input_request_status(db, project_id=w["project"].id, user_id=w["nhap"].id)
    return {item["folder_key"]: item["section"] for item in status["held"]}, status


def test_held_dossiers_split_into_active_and_history(db, w):
    for folder_key, box in ((D07, "box3"), (D08, "box3"), ("2020/004", "box4")):
        db.add(DossierAssignment(project_id=w["project"].id, case_id=w[box].id, folder_key=folder_key, role="input",
                                 user_id=w["nhap"].id, assigned_by_user_id=w["admin"].id))
    db.commit()
    sections, _ = _held(db, w)
    assert sections == {D07: "active", D08: "active", "2020/004": "active"}, "chưa nộp xong: đang giữ"

    _submit(db, w, "a", total=50, errors=0)
    sub_b = _submit(db, w, "b", total=50, errors=0, status="pending_review")
    _submit(db, w, "c", total=10, errors=5)
    sections, status = _held(db, w)
    assert sections[D07] == "history", "nộp xong, chờ kiểm: lịch sử"
    assert sections[D08] == "history" and sections["2020/004"] == "active"
    assert "Nộp duyệt xong 1 bộ" in status["blocked_reason"], "điều kiện xin không đổi"

    # Người kiểm trả lại một PDF: bộ quay về đang giữ.
    sub_b.status = "rejected"
    db.commit()
    assert _held(db, w)[0][D07] == "active"
    sub_b.status = "completed"
    db.commit()

    _finalize(db, w, D07, w["kiem"])   # đạt
    _finalize(db, w, D08, w["kiem"])   # 50% không đạt: chờ xác nhận -> đang giữ
    sections, _ = _held(db, w)
    assert (sections[D07], sections[D08]) == ("history", "active")
    api_acknowledge_dossier_entry_qc(w["project"].id, DossierEntryQcRequest(case_id=w["box3"].id, folder_key=D08),
                                     current_user=_actor(w["nhap"]), db=db)
    assert _held(db, w)[0][D08] == "history", "không đạt đã xác nhận: lịch sử"


def test_cover_only_held_dossier_goes_to_history_flagged(db, w):
    _cover_dossier(db, w)
    db.add(DossierAssignment(project_id=w["project"].id, case_id=w["box3"].id, folder_key=D09, role="input",
                             user_id=w["nhap"].id, assigned_by_user_id=w["admin"].id))
    db.commit()
    item = input_request_status(db, project_id=w["project"].id, user_id=w["nhap"].id)["held"][0]
    assert (item["folder_key"], item["cover_only"], item["section"]) == (D09, True, "history")
