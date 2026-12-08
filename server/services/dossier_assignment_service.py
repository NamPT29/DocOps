"""Giao việc theo bộ hồ sơ (kế hoạch docs/plans/2026-12-07-giao-viec-theo-bo-ho-so.md).

Ai nhập / ai kiểm một PDF lấy theo ``dossier_assignments`` của bộ hồ sơ chứa PDF (XH2); đồng bộ văn bản
(``sync_project_assets_to_documents``) ghi kết quả vào văn bản của PDF. Từ XH3 Admin giao / thu hồi / chuyển giao
từng bộ, cho cả người nhập lẫn người kiểm (người dùng chọn 07/12/2026); không còn tự chia (D6). Mỗi bộ có hạn riêng
tính từ lúc nhận, cùng số ngày "Hạn giao" của dự án, áp cho cả người kiểm (người dùng chọn 07/12/2026).
"""

from datetime import timedelta, timezone

from fastapi import HTTPException

from server.database import get_utc_now
from server.models import DossierAssignment
from server.repositories.dossier_assignment_repository import DossierAssignmentRepository
from server.services import account_policy_service as account_policy
from server.services.handover_lock_service import ensure_project_editable
from server.services.normalization_plan_service import is_cover_file
from server.services.project_policy_service import get_effective_policy
from server.utils.dossier_utils import dossier_folder_key, dossier_label, natural_key

ROLES = ("input", "reviewer")
ROLE_LABELS = {"input": "người nhập", "reviewer": "người kiểm tra"}
INPUT_DONE_STATUSES = {"pending_review", "pending_input_confirmation", "completed"}  # XC1: chờ xác nhận cũng là đã nộp
# XH6c (D12): bộ có PDF nhưng không có PDF văn bản nào (chỉ file bìa) là lỗi dữ liệu.
COVER_ONLY_CODE = "dossier_cover_only"
COVER_ONLY_MESSAGE = "Bộ hồ sơ chỉ có file bìa, chưa có PDF văn bản: tải bổ sung hoặc xóa bìa."

VALID_REASONS = {
    "overdue": "Quá hạn",
    "ctv_expired": "CTV hết hạn",
    "user_locked": "Tài khoản bị khóa",
    "member_unavailable": "CTV nghỉ / bận / hết hạn",
    "rejected_too_much": "Trả lại nhiều lần / vượt ngưỡng",
    "other": "Khác",
}


def _iso(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def _user_dict(user):
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name or user.username,
        "role": user.role,
        "account_type": user.account_type,
    }


def active_dossier_users(db, *, project_id) -> dict[tuple[int, str, str], int]:
    """{(case_id, folder_key, vai trò): user_id} của các phân công đang hiệu lực trong dự án."""
    return {
        (row.case_id, row.folder_key, row.role): row.user_id
        for row in DossierAssignmentRepository(db).active_for_project(project_id)
    }


def project_dossiers(asset_rows) -> dict[tuple[int, str], dict]:
    """Gom PDF đang dùng của dự án thành bộ hồ sơ, theo thứ tự Năm → Hộp → Hồ sơ (khóa hộp, khóa bộ)."""
    dossiers = {}
    for asset, case_row in asset_rows:
        folder_key = dossier_folder_key(asset.relative_path, case_row.case_key)
        item = dossiers.setdefault((case_row.id, folder_key), {
            "case_id": case_row.id,
            "case_key": case_row.case_key,
            "case_name": case_row.display_name,
            "folder_key": folder_key,
            "label": dossier_label(case_row.display_name, case_row.case_key, folder_key),
            "pdf_count": 0,
            "text_pdf_count": 0,
            "document_ids": [],
            "all_document_ids": [],
        })
        item["pdf_count"] += 1
        if not is_cover_file(asset.original_filename or ""):
            item["text_pdf_count"] += 1
        if asset.assigned_document_id is not None:
            item["all_document_ids"].append(asset.assigned_document_id)
        if asset.assigned_document_id is not None and not is_cover_file(asset.original_filename or ""):
            item["document_ids"].append(asset.assigned_document_id)
    return dict(sorted(
        dossiers.items(),
        key=lambda pair: (natural_key(pair[1]["case_key"]), natural_key(pair[0][1]), pair[0][0]),
    ))


def is_cover_only(dossier) -> bool:
    """D12: bộ chỉ có file bìa (lỗi dữ liệu): không giao, không xin, không chốt được."""
    return dossier["text_pdf_count"] == 0


def cover_only_error() -> HTTPException:
    return HTTPException(status_code=409, detail={"code": COVER_ONLY_CODE, "message": COVER_ONLY_MESSAGE})


def input_done(dossier, latest_statuses) -> bool:
    """Q3: nộp xong = mọi PDF văn bản (không tính bìa) có bản nhập mới nhất Chờ duyệt, Chờ xác nhận hoặc Đã duyệt."""
    return all(latest_statuses.get(document_id) in INPUT_DONE_STATUSES for document_id in dossier["document_ids"])


def _assignment_dict(row, user):
    return {
        "assignment_id": row.id,
        "user_id": row.user_id,
        "username": user.username if user else None,
        "full_name": (user.full_name or user.username) if user else None,
        "assigned_at": _iso(row.assigned_at),
        "due_at": _iso(row.due_at),
        "deadline_days": row.deadline_days,
    }


def _eligible(user, role) -> bool:
    if account_policy.is_locked(user) or account_policy.is_expired(user):
        return False
    return not (role == "reviewer" and account_policy.ctv_user_ids([user]))


def list_project_dossiers(db, *, project_id) -> dict:
    """Tab "Hồ sơ chờ giao": mọi bộ hồ sơ có PDF, người nhập / người kiểm đang giữ và người có thể nhận."""
    repository = DossierAssignmentRepository(db)
    project = repository.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    from server.repositories.entry_qc_repository import EntryQcRepository  # tránh vòng import
    from server.services.entry_qc_service import awaiting_by_dossier, result_dict

    dossiers = project_dossiers(repository.active_assets(project_id))
    awaiting = awaiting_by_dossier(repository, dossiers.values())
    rows = repository.active_for_project(project_id)
    users = repository.users_by_ids(row.user_id for row in rows)
    by_key = {(row.case_id, row.folder_key, row.role): row for row in rows}
    qc_results = EntryQcRepository(db).dossier_results(project_id)
    items = []
    for (case_id, folder_key), dossier in dossiers.items():
        item = {key: value for key, value in dossier.items() if key not in ("document_ids", "all_document_ids")}
        # XH6c (D12): bộ chỉ có bìa hiện lỗi dữ liệu, không có ô giao.
        item["cover_only"] = is_cover_only(dossier)
        item["data_error"] = COVER_ONLY_MESSAGE if item["cover_only"] else None
        for role in ROLES:
            row = by_key.get((case_id, folder_key, role))
            item[role] = _assignment_dict(row, users.get(row.user_id)) if row else None
        # XH5: kết quả Check nhập của bộ (None = chưa chốt).
        item["entry_qc"] = result_dict(qc_results.get((case_id, folder_key)), awaiting=awaiting[(case_id, folder_key)])
        items.append(item)
    eligible = {
        role: [_user_dict(user) for user in repository.active_members(project_id, role) if _eligible(user, role)]
        for role in ROLES
    }
    return {
        "project_id": project.id,
        "project_name": project.name,
        "handover_locked": project.handover_locked_at is not None,
        "dossiers": items,
        "eligible_users": eligible,
    }


def _lock_project(repository, db, project_id):
    project = repository.lock_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    ensure_project_editable(db, project_id)  # D9: dự án đã khóa bàn giao thì không giao được.
    return project


def _find_dossier(repository, project_id, case_id, folder_key):
    dossier = project_dossiers(repository.active_assets(project_id)).get((case_id, folder_key))
    if dossier is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ hồ sơ (hoặc bộ chưa có PDF)")
    return dossier


def _check_role(role):
    if role not in ROLES:
        raise HTTPException(status_code=400, detail="Vai trò phải là người nhập hoặc người kiểm tra")


def _check_assignee(repository, *, project_id, case_id, folder_key, role, user_id):
    user = repository.users_by_ids([user_id]).get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng")
    if user_id not in {member.id for member in repository.active_members(project_id, role)}:
        group = "nhập liệu" if role == "input" else "kiểm tra"
        raise HTTPException(status_code=409, detail=f"Người dùng không thuộc nhóm {group} của dự án")
    if account_policy.is_locked(user):
        raise HTTPException(status_code=409, detail="Tài khoản người nhận đang bị khóa")
    if account_policy.is_expired(user):
        raise HTTPException(status_code=409, detail="Tài khoản CTV của người nhận đã hết hạn")
    if role == "reviewer" and account_policy.ctv_user_ids([user]):
        raise HTTPException(status_code=409, detail=account_policy.CTV_REVIEWER_ERROR)
    other = repository.active_row(case_id, folder_key, "reviewer" if role == "input" else "input")
    if other is not None and other.user_id == user_id:
        raise HTTPException(
            status_code=409,
            detail="Không được giao người nhập trùng với người kiểm tra của bộ hồ sơ (BR-04)",
        )
    return user


def _new_assignment(db, repository, *, project_id, case_id, folder_key, role, user_id, actor_user_id, now):
    deadline_days = get_effective_policy(db, project_id=project_id)["box_deadline_days"]
    row = DossierAssignment(
        project_id=project_id,
        case_id=case_id,
        folder_key=folder_key,
        role=role,
        user_id=user_id,
        assigned_by_user_id=actor_user_id,
        assigned_at=now,
        due_at=now + timedelta(days=deadline_days),
        deadline_days=deadline_days,
    )
    repository.add(row)
    return row


def _sync(db, project_id):
    # Nhập muộn: project_workspace_service nhập module này (active_dossier_users).
    from server.services.project_workspace_service import sync_project_assets_to_documents

    sync_project_assets_to_documents(db, project_id=project_id)


def assign_dossier(db, *, project_id, case_id, folder_key, role, user_id, actor_user_id) -> dict:
    """Admin giao một bộ hồ sơ (Q5, Q9): không giới hạn số bộ một người đang giữ."""
    _check_role(role)
    repository = DossierAssignmentRepository(db)
    _lock_project(repository, db, project_id)
    dossier = _find_dossier(repository, project_id, case_id, folder_key)
    if is_cover_only(dossier):
        raise cover_only_error()
    if repository.active_row(case_id, folder_key, role) is not None:
        raise HTTPException(status_code=409, detail=f"Bộ hồ sơ đã có {ROLE_LABELS[role]}")
    user = _check_assignee(repository, project_id=project_id, case_id=case_id, folder_key=folder_key, role=role,
                           user_id=user_id)
    row = _new_assignment(db, repository, project_id=project_id, case_id=case_id, folder_key=folder_key, role=role,
                          user_id=user_id, actor_user_id=actor_user_id, now=get_utc_now())
    repository.add_history(project_id=project_id, case_id=case_id, folder_key=folder_key, role=role,
                           from_user_id=None, to_user_id=user_id, changed_by_user_id=actor_user_id,
                           reason="manual_assignment")
    db.flush()
    _sync(db, project_id)
    if role == "reviewer":
        repository.sync_submission_reviewer(dossier["all_document_ids"], user_id)
    db.commit()
    return {"status": "ok", "label": dossier["label"], "role": role, **_assignment_dict(row, user)}


def revoke_dossier(db, *, project_id, case_id, folder_key, role, reason_code, note, new_user_id,
                   actor_user_id) -> dict:
    """Thu hồi (bộ về "chưa giao") hoặc chuyển giao một bộ hồ sơ cho người khác, ghi lý do."""
    _check_role(role)
    if reason_code not in VALID_REASONS:
        raise HTTPException(status_code=400, detail="Lý do thu hồi không hợp lệ")
    if reason_code == "other" and (not note or not note.strip()):
        raise HTTPException(status_code=400, detail="Vui lòng nhập ghi chú khi chọn lý do khác")
    reason = (VALID_REASONS[reason_code] + (f": {note.strip()}" if note and note.strip() else ""))[:255]

    repository = DossierAssignmentRepository(db)
    _lock_project(repository, db, project_id)
    dossier = _find_dossier(repository, project_id, case_id, folder_key)
    current = repository.active_row(case_id, folder_key, role)
    if current is None:
        raise HTTPException(status_code=409, detail=f"Bộ hồ sơ chưa giao {ROLE_LABELS[role]}")
    if new_user_id is not None and new_user_id == current.user_id:
        raise HTTPException(status_code=409, detail="Không cho giao lại cho chính người đang giữ bộ hồ sơ")
    user = None
    if new_user_id is not None and is_cover_only(dossier):
        raise cover_only_error()  # D12: thu hồi được, không chuyển giao bộ chỉ có bìa
    if new_user_id is not None:
        user = _check_assignee(repository, project_id=project_id, case_id=case_id, folder_key=folder_key,
                               role=role, user_id=new_user_id)

    now = get_utc_now()
    previous_user_id = current.user_id
    current.ended_at = now
    current.ended_by_user_id = actor_user_id
    current.end_reason = reason
    db.flush()  # kết thúc dòng cũ trước khi thêm dòng mới (chỉ mục duy nhất cho dòng đang hiệu lực)
    row = None
    if new_user_id is not None:
        row = _new_assignment(db, repository, project_id=project_id, case_id=case_id, folder_key=folder_key,
                              role=role, user_id=new_user_id, actor_user_id=actor_user_id, now=now)
    repository.add_history(project_id=project_id, case_id=case_id, folder_key=folder_key, role=role,
                           from_user_id=previous_user_id, to_user_id=new_user_id, changed_by_user_id=actor_user_id,
                           reason=reason)
    db.flush()
    _sync(db, project_id)
    if role == "reviewer":
        # Phiếu chưa kiểm của bộ đi theo người kiểm mới (thu hồi: phiếu không còn người kiểm).
        repository.sync_submission_reviewer(dossier["all_document_ids"], new_user_id)
    db.commit()
    result = {"status": "ok", "label": dossier["label"], "role": role, "assigned_user_id": new_user_id}
    if row is not None:
        result.update(_assignment_dict(row, user))
    return result


def release_assignments_of_removed_members(db, *, project_id, input_user_ids, reviewer_user_ids,
                                           actor_user_id) -> dict:
    """D6: người bị gỡ khỏi nhóm thì các bộ họ đang giữ (theo vai trò đó) trở về "chưa giao"."""
    repository = DossierAssignmentRepository(db)
    now = get_utc_now()
    released = {}
    released_reviewer_keys = set()
    for role, keep in (("input", input_user_ids), ("reviewer", reviewer_user_ids)):
        rows = repository.active_rows_of_users_outside(project_id, role, keep)
        for row in rows:
            if role == "reviewer":
                released_reviewer_keys.add((row.case_id, row.folder_key))
            row.ended_at = now
            row.ended_by_user_id = actor_user_id
            row.end_reason = "member_removed"
            repository.add_history(project_id=project_id, case_id=row.case_id, folder_key=row.folder_key,
                                   role=role, from_user_id=row.user_id, to_user_id=None,
                                   changed_by_user_id=actor_user_id, reason="member_removed")
        released[role] = len(rows)
    db.flush()
    if released_reviewer_keys:
        dossiers = project_dossiers(repository.active_assets(project_id))
        repository.sync_submission_reviewer(
            [document_id for key in released_reviewer_keys for document_id in dossiers.get(key, {}).get(
                "all_document_ids", [])],
            None,
        )
    return {"input_dossiers_released": released["input"], "reviewer_dossiers_released": released["reviewer"]}


def _cover_only_items(repository, project_id) -> list[dict]:
    """D12: bộ chỉ có file bìa (dự án chưa khóa bàn giao) hiện cho Admin, giao hay chưa giao đều hiện."""
    by_project = {}
    for asset, case_row, project in repository.active_assets_with_project(project_id):
        by_project.setdefault(project.id, (project, []))[1].append((asset, case_row))
    items = []
    for project, asset_rows in by_project.values():
        for dossier in project_dossiers(asset_rows).values():
            if not is_cover_only(dossier):
                continue
            items.append({
                "project_id": project.id,
                "project_name": project.name,
                "case_id": dossier["case_id"],
                "case_key": dossier["case_key"],
                "folder_key": dossier["folder_key"],
                "label": dossier["label"],
                "role": None,
                "role_label": "Lỗi dữ liệu",
                "assignee_user_id": None,
                "assignee_username": None,
                "assignee_full_name": None,
                "assignee_locked": False,
                "assignee_expired": False,
                "assigned_at": None,
                "due_at": None,
                "deadline_days": None,
                "issues": ["cover_only"],
                "message": COVER_ONLY_MESSAGE,
                "is_overdue": False,
                "overdue_hours": 0,
            })
    return items


# XH10: Admin cập nhật PDF. Bộ không còn PDF nào: kết thúc mọi phân công của bộ; Admin thay PDF trong bộ (tải lại
# cùng đường dẫn, nội dung khác): người nhập bị thu hồi, bộ về "chưa giao" (người dùng chọn 07/12/2026).
REVOKE_NOTICE_DAYS = 3
END_REASON_LABELS = {
    **VALID_REASONS,
    "member_removed": "Bạn không còn trong nhóm của dự án",
    "dossier_removed": "Admin cập nhật PDF, bộ hồ sơ không còn trong dự án",
    "pdf_replaced": "Admin thay PDF trong bộ hồ sơ",
}


def release_assignments_after_pdf_update(db, *, project_id, replaced_keys=(), actor_user_id=None) -> dict:
    """Kết thúc phân công của bộ không còn PDF (cả hai vai) và người nhập của bộ có PDF bị thay."""
    repository = DossierAssignmentRepository(db)
    db.flush()
    existing = set(project_dossiers(repository.active_assets(project_id)))
    replaced = set(replaced_keys)
    now = get_utc_now()
    released = {"dossier_removed": 0, "pdf_replaced": 0}
    for row in repository.active_for_project(project_id):
        key = (row.case_id, row.folder_key)
        if key not in existing:
            reason = "dossier_removed"
        elif key in replaced and row.role == "input":
            reason = "pdf_replaced"
        else:
            continue
        row.ended_at = now
        row.ended_by_user_id = actor_user_id
        row.end_reason = reason
        repository.add_history(project_id=project_id, case_id=row.case_id, folder_key=row.folder_key,
                               role=row.role, from_user_id=row.user_id, to_user_id=None,
                               changed_by_user_id=actor_user_id, reason=reason)
        released[reason] += 1
    db.flush()
    return released


def _end_reason_label(end_reason) -> str:
    """Mã lý do hệ thống -> nhãn; thu hồi tay của Admin lưu sẵn nhãn (kèm ghi chú) nên hiện nguyên văn."""
    if end_reason in END_REASON_LABELS:
        return END_REASON_LABELS[end_reason]
    return f"Admin thu hồi: {end_reason}" if end_reason else "Admin thu hồi"


def _revoked_notices(repository, *, project_id, user_id, held_keys) -> list[dict]:
    """Bộ của người nhập bị thu hồi trong REVOKE_NOTICE_DAYS ngày qua (bỏ bộ họ đang giữ lại)."""
    since = get_utc_now() - timedelta(days=REVOKE_NOTICE_DAYS)
    notices, seen = [], set(held_keys)
    for row in repository.ended_rows_of_user(project_id, user_id, "input", since):
        key = (row.case_id, row.folder_key)
        if key in seen:
            continue
        seen.add(key)
        case_row = repository.case_by_id(row.case_id)
        notices.append({
            "case_id": row.case_id,
            "folder_key": row.folder_key,
            "label": (dossier_label(case_row.display_name, case_row.case_key, row.folder_key)
                      if case_row else row.folder_key),
            "end_reason": row.end_reason,
            "reason_label": _end_reason_label(row.end_reason),
            "ended_at": _iso(row.ended_at),
        })
    return notices


def list_action_needed_dossiers(db, *, project_id=None) -> list[dict]:
    """Bộ hồ sơ cần xử lý: bộ chỉ có file bìa (lỗi dữ liệu, D12, lên đầu); người giữ bị khóa / CTV hết hạn,
    hoặc quá hạn mà chưa xong.

    Người nhập xong = nộp xong (Q3). Người kiểm xong = bộ đã có kết quả Check nhập theo bộ (D2; XH5 mới ghi kết quả,
    nên trước XH5 bộ quá hạn của người kiểm luôn hiện ở đây).
    """
    repository = DossierAssignmentRepository(db)
    result = _cover_only_items(repository, project_id)
    rows = repository.active_rows_with_context(project_id)
    if not rows:
        return result
    now = get_utc_now()
    overdue_rows = [(row, project, case_row) for row, project, case_row, _user in rows
                    if row.due_at is not None and row.due_at < now]
    dossiers = {}
    for overdue_project_id in sorted({project.id for _row, project, _case in overdue_rows}):
        dossiers.update(project_dossiers(repository.active_assets(overdue_project_id)))
    latest = repository.latest_statuses_by_document(
        document_id for dossier in dossiers.values() for document_id in dossier["document_ids"]
    ) if overdue_rows else {}
    reviewed = repository.qc_result_keys({case_row.id for _row, _project, case_row in overdue_rows})

    for row, project, case_row, user in rows:
        issues = []
        if account_policy.is_locked(user):
            issues.append("user_locked")
        if account_policy.is_expired(user):
            issues.append("ctv_expired")
        is_overdue = False
        if row.due_at is not None and row.due_at < now:
            key = (row.case_id, row.folder_key)
            if row.role == "input":
                dossier = dossiers.get(key)
                done = dossier is not None and input_done(dossier, latest)
            else:
                done = key in reviewed
            if not done:
                issues.append("overdue")
                is_overdue = True
        if not issues:
            continue
        result.append({
            "project_id": project.id,
            "project_name": project.name,
            "case_id": case_row.id,
            "case_key": case_row.case_key,
            "folder_key": row.folder_key,
            "label": dossier_label(case_row.display_name, case_row.case_key, row.folder_key),
            "role": row.role,
            "role_label": ROLE_LABELS[row.role],
            "assignee_user_id": user.id,
            "assignee_username": user.username,
            "assignee_full_name": user.full_name or user.username,
            "assignee_locked": account_policy.is_locked(user),
            "assignee_expired": account_policy.is_expired(user),
            "assigned_at": _iso(row.assigned_at),
            "due_at": _iso(row.due_at),
            "deadline_days": row.deadline_days,
            "issues": issues,
            "is_overdue": is_overdue,
            "overdue_hours": int((now - row.due_at).total_seconds() // 3600) if is_overdue else 0,
        })
    return result


def open_dossier_work(db, *, project_id, now=None) -> list[dict]:
    """XH9 (thống kê): bộ hồ sơ mỗi người còn phải làm trong dự án, cả hai vai.

    Người nhập: bộ chưa nộp xong (Q3) hoặc không đạt Check nhập chờ xác nhận (D4). Người kiểm: bộ chưa chốt Check nhập
    (D2). "Quá hạn" theo đúng quy tắc của "Hồ sơ cần xử lý": quá hạn mà chưa xong (người nhập: chưa nộp xong; người kiểm:
    chưa chốt). Trả [{case_id, folder_key, role, user_id, is_overdue}].
    """
    from server.repositories.entry_qc_repository import EntryQcRepository  # tránh vòng import
    from server.services.entry_qc_service import dossier_awaiting, needs_confirmation, result_state

    repository = DossierAssignmentRepository(db)
    rows = repository.active_for_project(project_id)
    if not rows:
        return []
    now = now or get_utc_now()
    dossiers = project_dossiers(repository.active_assets(project_id))
    latest = repository.latest_statuses_by_document(
        document_id for dossier in dossiers.values() for document_id in dossier["all_document_ids"]
    )
    qc_results = EntryQcRepository(db).dossier_results(project_id)
    result = []
    for row in rows:
        key = (row.case_id, row.folder_key)
        qc_row = qc_results.get(key)
        if row.role == "input":
            dossier = dossiers.get(key)
            done = dossier is not None and input_done(dossier, latest)
            awaiting = dossier is not None and dossier_awaiting(dossier, latest)
            is_open = not done or needs_confirmation(result_state(qc_row, awaiting))
        else:
            done = qc_row is not None
            is_open = not done
        if not is_open:
            continue
        result.append({
            "case_id": row.case_id,
            "folder_key": row.folder_key,
            "role": row.role,
            "user_id": row.user_id,
            "is_overdue": bool(not done and row.due_at is not None and row.due_at < now),
        })
    return result


# --- XH4: người nhập tự xin bộ hồ sơ (Q3–Q6, D8–D10) -------------------------------------------------------------


def _input_request_state(db, repository, *, project, user_id) -> dict:
    """Bộ người nhập đang giữ trong dự án, bộ còn chưa nộp xong, bộ có thể nhận và lý do không xin được (nếu có)."""
    from server.repositories.entry_qc_repository import EntryQcRepository  # tránh vòng import
    from server.services.entry_qc_service import (
        dossier_awaiting, dossier_error_files, needs_confirmation, result_dict, result_state,
    )

    assets = repository.active_assets(project.id)
    dossiers = project_dossiers(assets)
    assets_by_document = {asset.assigned_document_id: asset for asset, _case in assets}
    rows = {(row.case_id, row.folder_key, row.role): row for row in repository.active_for_project(project.id)}
    latest = repository.latest_statuses_by_document(
        document_id for dossier in dossiers.values() for document_id in dossier["all_document_ids"]
    )
    qc_results = EntryQcRepository(db).dossier_results(project.id)
    now = get_utc_now()
    held, pending, unacknowledged, candidates = [], [], [], []
    for (case_id, folder_key), dossier in dossiers.items():
        input_row = rows.get((case_id, folder_key, "input"))
        reviewer_row = rows.get((case_id, folder_key, "reviewer"))
        done = input_done(dossier, latest)
        if input_row is not None and input_row.user_id == user_id:
            submitted = sum(1 for document_id in dossier["document_ids"] if latest.get(document_id) in INPUT_DONE_STATUSES)
            item = {
                "case_id": case_id,
                "folder_key": folder_key,
                "label": dossier["label"],
                "pdf_count": dossier["pdf_count"],
                "document_count": len(dossier["document_ids"]),
                "submitted_count": submitted,
                "done": done,
                "assigned_at": _iso(input_row.assigned_at),
                "due_at": _iso(input_row.due_at),
                "is_overdue": bool(not done and input_row.due_at is not None and input_row.due_at < now),
            }
            # XH6 (D4), XC1: kết quả Check nhập của bộ; chờ xác nhận (không đạt, hoặc đạt còn file chờ xác nhận) thì
            # kèm file người kiểm đã sửa để người nhập xem lại.
            qc_row = qc_results.get((case_id, folder_key))
            state = result_state(qc_row, dossier_awaiting(dossier, latest))
            item["entry_qc"] = result_dict(qc_row, awaiting=state == "passed_unconfirmed")
            item["error_files"] = (dossier_error_files(db, dossier, assets_by_document)
                                   if qc_row is not None and (not qc_row.passed or needs_confirmation(state)) else [])
            # XH6c (D13): "Bộ hồ sơ đang giữ" = chưa nộp xong, hoặc chờ xác nhận; còn lại vào "Lịch sử".
            item["cover_only"] = is_cover_only(dossier)
            item["section"] = "active" if (not done or needs_confirmation(state)) else "history"
            held.append(item)
            if not done:
                pending.append(item)
            if needs_confirmation(state):
                unacknowledged.append(item)
        elif input_row is None and not done and not (reviewer_row is not None and reviewer_row.user_id == user_id):
            # D8: bộ nhập dở (có nháp của người khác) vẫn nhận được; bộ đã nộp xong chờ người kiểm tra (XH7).
            candidates.append(dossier)

    reason = None
    user = repository.users_by_ids([user_id]).get(user_id)
    if project.handover_locked_at is not None:
        reason = "Dự án đã khóa bàn giao, không nhận thêm hồ sơ."
    elif user is None or user_id not in {member.id for member in repository.active_members(project.id, "input")}:
        reason = "Bạn không thuộc nhóm nhập liệu của dự án."
    elif account_policy.is_locked(user) or account_policy.is_expired(user):
        reason = "Tài khoản của bạn đang bị khóa hoặc đã hết hạn."
    elif pending:
        names = ", ".join(item["label"] for item in pending[:3]) + (" …" if len(pending) > 3 else "")
        reason = f"Nộp duyệt xong {len(pending)} bộ hồ sơ đang giữ rồi mới xin bộ mới: {names}."
    elif unacknowledged:
        names = ", ".join(item["label"] for item in unacknowledged[:3]) + (" …" if len(unacknowledged) > 3 else "")
        reason = (f"Xem lại và xác nhận {len(unacknowledged)} bộ hồ sơ đã có kết quả Check nhập liệu rồi mới xin bộ "
                  f"mới: {names}.")
    elif not candidates:
        reason = "Dự án hết bộ hồ sơ chờ nhập."
    revoked = _revoked_notices(repository, project_id=project.id, user_id=user_id,
                               held_keys={(item["case_id"], item["folder_key"]) for item in held})
    return {"held": held, "pending": pending, "candidates": candidates, "reason": reason, "revoked": revoked}


def input_request_status(db, *, project_id, user_id) -> dict:
    """Màn hình nhập: bộ hồ sơ đang giữ và có xin được bộ mới không."""
    repository = DossierAssignmentRepository(db)
    project = repository.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    state = _input_request_state(db, repository, project=project, user_id=user_id)
    return {
        "project_id": project.id,
        # bộ không đạt chờ xác nhận lên đầu, rồi bộ đang nhập
        "held": sorted(state["held"], key=lambda item: (
            (item["entry_qc"] or {}).get("state") not in ("failed", "passed_unconfirmed"), item["done"])),
        "can_request": state["reason"] is None,
        "blocked_reason": state["reason"],
        "available_count": len(state["candidates"]),
        "revoked": state["revoked"],  # XH10: bộ bị thu hồi trong 3 ngày qua
    }


def request_input_dossier(db, *, project_id, user_id) -> dict:
    """Q2, Q4: nhận 1 bộ hồ sơ nguyên vẹn, theo thứ tự Năm → Hộp → Hồ sơ, hạn tính từ lúc nhận (Q10)."""
    repository = DossierAssignmentRepository(db)
    project = _lock_project(repository, db, project_id)  # khóa dòng dự án: hai người bấm cùng lúc không nhận trùng
    state = _input_request_state(db, repository, project=project, user_id=user_id)
    if state["reason"] is not None:
        raise HTTPException(status_code=409, detail=state["reason"])
    dossier = state["candidates"][0]
    row = _new_assignment(db, repository, project_id=project.id, case_id=dossier["case_id"],
                          folder_key=dossier["folder_key"], role="input", user_id=user_id, actor_user_id=user_id,
                          now=get_utc_now())
    repository.add_history(project_id=project.id, case_id=dossier["case_id"], folder_key=dossier["folder_key"],
                           role="input", from_user_id=None, to_user_id=user_id, changed_by_user_id=user_id,
                           reason="self_request")
    db.flush()
    _sync(db, project.id)
    db.commit()
    user = repository.users_by_ids([user_id]).get(user_id)
    return {"status": "ok", "label": dossier["label"], "case_id": dossier["case_id"],
            "folder_key": dossier["folder_key"], "pdf_count": dossier["pdf_count"], **_assignment_dict(row, user)}


# --- XH7: người kiểm tra tự xin bộ hồ sơ để kiểm (Q7, D2, D7, D9, D10, D15) ----------------------------------------


def _review_request_state(db, repository, *, project, user_id) -> dict:
    """Bộ người kiểm đang giữ chưa chốt Check nhập, bộ có thể nhận và lý do không xin được (nếu có).

    D7: bộ nhận được = đã nhập xong (Q3), chưa có người kiểm, chưa chốt, không phải bộ chỉ có bìa (D12), người xin không
    giữ vai nhập và không có bản nhập nào trong bộ (BR-04). D2: "kiểm xong" = đã chốt Check nhập (bắt buộc ở mọi dự án, D15).
    """
    from server.repositories.entry_qc_repository import EntryQcRepository  # tránh vòng import

    dossiers = project_dossiers(repository.active_assets(project.id))
    rows = {(row.case_id, row.folder_key, row.role): row for row in repository.active_for_project(project.id)}
    latest = repository.latest_statuses_by_document(
        document_id for dossier in dossiers.values() for document_id in dossier["document_ids"]
    )
    qc = EntryQcRepository(db)
    qc_results = qc.dossier_results(project.id)
    mine = qc.documents_submitted_by(
        [document_id for dossier in dossiers.values() for document_id in dossier["all_document_ids"]], user_id)
    now = get_utc_now()
    pending, candidates = [], []
    for (case_id, folder_key), dossier in dossiers.items():
        reviewer_row = rows.get((case_id, folder_key, "reviewer"))
        input_row = rows.get((case_id, folder_key, "input"))
        if reviewer_row is not None and reviewer_row.user_id == user_id:
            if (case_id, folder_key) not in qc_results:
                pending.append({
                    "case_id": case_id,
                    "folder_key": folder_key,
                    "label": dossier["label"],
                    "due_at": _iso(reviewer_row.due_at),
                    "is_overdue": bool(reviewer_row.due_at is not None and reviewer_row.due_at < now),
                })
            continue
        if (
            reviewer_row is None
            and (case_id, folder_key) not in qc_results
            and not is_cover_only(dossier)
            and input_done(dossier, latest)
            and not (input_row is not None and input_row.user_id == user_id)
            and not mine.intersection(dossier["all_document_ids"])
        ):
            candidates.append(dossier)

    reason = None
    user = repository.users_by_ids([user_id]).get(user_id)
    if project.handover_locked_at is not None:
        reason = "Dự án đã khóa bàn giao, không nhận thêm hồ sơ."
    elif user is None or user_id not in {member.id for member in repository.active_members(project.id, "reviewer")}:
        reason = "Bạn không thuộc nhóm kiểm tra của dự án."
    elif account_policy.is_locked(user) or account_policy.is_expired(user):
        reason = "Tài khoản của bạn đang bị khóa hoặc đã hết hạn."
    elif account_policy.ctv_user_ids([user]):
        reason = account_policy.CTV_REVIEWER_ERROR
    elif pending:
        names = ", ".join(item["label"] for item in pending[:3]) + (" …" if len(pending) > 3 else "")
        reason = f"Chốt Check nhập liệu xong {len(pending)} bộ hồ sơ đang kiểm rồi mới xin bộ mới: {names}."
    elif not candidates:
        reason = "Chưa có bộ hồ sơ nào nhập xong đang chờ người kiểm tra."
    return {"pending": pending, "candidates": candidates, "reason": reason}


def review_request_status(db, *, project_id, user_id) -> dict:
    """Tab "Việc của tôi": có xin được bộ để kiểm không, còn bao nhiêu bộ chờ kiểm."""
    repository = DossierAssignmentRepository(db)
    project = repository.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    state = _review_request_state(db, repository, project=project, user_id=user_id)
    return {
        "project_id": project.id,
        "pending": state["pending"],
        "can_request": state["reason"] is None,
        "blocked_reason": state["reason"],
        "available_count": len(state["candidates"]),
    }


def request_review_dossier(db, *, project_id, user_id) -> dict:
    """Q7: nhận 1 bộ đã nhập xong để kiểm, theo thứ tự Năm → Hộp → Hồ sơ, hạn tính từ lúc nhận (Q10)."""
    repository = DossierAssignmentRepository(db)
    project = _lock_project(repository, db, project_id)  # khóa dòng dự án: hai người bấm cùng lúc không nhận trùng
    state = _review_request_state(db, repository, project=project, user_id=user_id)
    if state["reason"] is not None:
        raise HTTPException(status_code=409, detail=state["reason"])
    dossier = state["candidates"][0]
    row = _new_assignment(db, repository, project_id=project.id, case_id=dossier["case_id"],
                          folder_key=dossier["folder_key"], role="reviewer", user_id=user_id, actor_user_id=user_id,
                          now=get_utc_now())
    repository.add_history(project_id=project.id, case_id=dossier["case_id"], folder_key=dossier["folder_key"],
                           role="reviewer", from_user_id=None, to_user_id=user_id, changed_by_user_id=user_id,
                           reason="self_request")
    db.flush()
    _sync(db, project.id)
    repository.sync_submission_reviewer(dossier["all_document_ids"], user_id)  # phiếu chờ duyệt về người kiểm mới
    db.commit()
    user = repository.users_by_ids([user_id]).get(user_id)
    return {"status": "ok", "label": dossier["label"], "case_id": dossier["case_id"],
            "folder_key": dossier["folder_key"], "pdf_count": dossier["pdf_count"], **_assignment_dict(row, user)}
