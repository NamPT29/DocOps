from datetime import timezone
from fastapi import HTTPException

from server.database import get_utc_now
from server.models import (
    CaseStageEvent,
    CaseStageState,
    ProjectStage,
    ProjectStageEvent,
    ProjectStageState,
)
from server.repositories.workflow_repository import WorkflowRepository
from server.services import account_policy_service as account_policy
from server.services import workflow_engine as engine
from server.services.entry_qc_service import check_project_entry_qc_gate, list_reviewer_dossiers

_CLIENT_ERROR_CODES = {"unknown_stage", "unknown_action", "reason_required"}


def _http_error(error):
    status = 400 if error.code in _CLIENT_ERROR_CODES else 409
    return HTTPException(
        status_code=status,
        detail={"code": error.code, "message": error.message},
    )


def _stage(stage_key):
    try:
        return engine.get_stage(stage_key)
    except engine.WorkflowError as error:
        raise _http_error(error)


def stage_catalog():
    return [
        {
            "key": stage.key,
            "label": stage.label,
            "kind": stage.kind,
            "reviews": stage.reviews,
            "derived": stage.derived,
            "allowed_roles": list(stage.allowed_roles),
        }
        for stage in engine.STAGE_CATALOG
    ]


def _is_ctv(db, current_user):
    from server.repositories import UserRepository
    user = UserRepository(db).get(current_user["id"])
    return account_policy.account_type_of(user) == "ctv"


def get_my_projects(db, current_user):
    if _is_ctv(db, current_user):
        return []
    repository = WorkflowRepository(db)
    return repository.get_my_projects_data(current_user["id"])


def _project_or_404(repository, project_id):
    project = repository.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    return project


def _enabled_keys(repository, project_id):
    stored = {row.stage_key for row in repository.stage_rows(project_id) if row.is_enabled}
    return list(stored | set(engine.MANDATORY_STAGE_KEYS))  # XH7a: Nhập liệu, Check nhập luôn bật


# --------------------------------------------------------------------------- config
def get_workflow_config(db, *, project_id):
    repository = WorkflowRepository(db)
    _project_or_404(repository, project_id)
    rows = {row.stage_key: row for row in repository.stage_rows(project_id)}
    stages = []
    for stage in engine.STAGE_CATALOG:
        row = rows.get(stage.key)
        # Nhập liệu/Check nhập lấy người từ "Người tham gia" (trước U2: "Quản lý nhân sự") của dự án; Chuẩn hóa, Bàn giao chỉ Admin (T8).
        member_ids = (
            repository.legacy_member_ids(project_id, stage.member_role) if stage.member_role else []
        )
        stages.append({
            "key": stage.key,
            "label": stage.label,
            "kind": stage.kind,
            "reviews": stage.reviews,
            "derived": stage.derived,
            "allowed_roles": list(stage.allowed_roles),
            "enabled": stage.key in engine.MANDATORY_STAGE_KEYS or bool(row and row.is_enabled),
            "mandatory": stage.key in engine.MANDATORY_STAGE_KEYS,
            "project_level": stage.key in engine.PROJECT_STAGE_KEYS,
            "member_user_ids": member_ids,
            "members_from_project": stage.member_role is not None,
        })
    return {"project_id": project_id, "configured": bool(rows), "stages": stages}


def _validate_enabled(enabled_keys):
    keys = set(enabled_keys)
    for key in keys:
        _stage(key)
    if not keys:
        raise HTTPException(status_code=400, detail="Cần bật ít nhất một bước quy trình")
    for key in keys:
        reviewed = engine.STAGES_BY_KEY[key].reviews
        if reviewed and reviewed not in keys:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Bước '{engine.STAGES_BY_KEY[key].label}' cần bật kèm "
                    f"'{engine.STAGES_BY_KEY[reviewed].label}'"
                ),
            )
    return keys


def configure_workflow(db, *, project_id, enabled_stage_keys, actor_user_id):
    repository = WorkflowRepository(db)
    _project_or_404(repository, project_id)
    # XH7a: Nhập liệu, Check nhập bắt buộc: lưu luôn bật dù yêu cầu có bỏ.
    enabled = _validate_enabled(set(enabled_stage_keys) | set(engine.MANDATORY_STAGE_KEYS))

    existing_rows = {row.stage_key: row for row in repository.stage_rows(project_id)}
    try:
        for position, stage in enumerate(engine.STAGE_CATALOG):
            row = existing_rows.get(stage.key)
            is_enabled = stage.key in enabled
            if row is None:
                repository.add_stage(ProjectStage(
                    project_id=project_id,
                    stage_key=stage.key,
                    position=position,
                    is_enabled=is_enabled,
                ))
            else:
                row.is_enabled = is_enabled
                row.position = position

        db.commit()
    except Exception:
        db.rollback()
        raise
    return get_workflow_config(db, project_id=project_id)


# --------------------------------------------------------------------------- views
def _status_matrix(repository, project_id, enabled, cases):
    """``{case_id: {stage_key: {status, assigned_user_id, rework_count}}}``."""
    stored = {}
    for state in repository.states_for_project(project_id):
        if state.stage_key in engine.PROJECT_STAGE_KEYS:
            continue  # XH8: trạng thái theo hộp cũ không dùng nữa (giữ để xem lại)
        stored.setdefault(state.case_id, {})[state.stage_key] = state
    # XH8 (D5): Chuẩn hóa, Bàn giao theo cả dự án: mọi hộp mang trạng thái của dự án.
    project_states = repository.project_states(project_id)
    for case in cases:
        for key, state in project_states.items():
            stored.setdefault(case.id, {})[key] = state
    derived_keys = [key for key in enabled if engine.STAGES_BY_KEY[key].derived]
    progress = repository.entry_progress_by_case(project_id) if derived_keys else {}

    matrix = {}
    for case in cases:
        row = {}
        derived = {}
        if derived_keys:
            derived = engine.derive_entry_statuses(
                **progress.get(case.id, {
                    "report_total": 0,
                    "reports_entered": 0,
                    "submissions_total": 0,
                    "submissions_under_review": 0,
                    "submissions_completed": 0,
                })
            )
        for key in enabled:
            state = stored.get(case.id, {}).get(key)
            if engine.STAGES_BY_KEY[key].derived:
                row[key] = {"status": derived[key], "assigned_user_id": None, "rework_count": 0}
            elif state is None:
                row[key] = {"status": engine.PENDING, "assigned_user_id": None, "rework_count": 0}
            else:
                row[key] = {
                    "status": state.status,
                    "assigned_user_id": state.assigned_user_id,
                    "rework_count": state.rework_count,
                }
        matrix[case.id] = row
    return matrix


def case_status_matrix(db, *, project_id):
    """(bước đang bật theo thứ tự, danh sách hộp, ma trận trạng thái); dùng cho bảng tiến độ (D1)."""
    repository = WorkflowRepository(db)
    enabled = engine.ordered_enabled(_enabled_keys(repository, project_id))
    cases = repository.list_cases(project_id)
    return enabled, cases, _status_matrix(repository, project_id, enabled, cases)


def get_overview(db, *, project_id):
    repository = WorkflowRepository(db)
    _project_or_404(repository, project_id)
    enabled = engine.ordered_enabled(_enabled_keys(repository, project_id))
    cases = repository.list_cases(project_id)
    matrix = _status_matrix(repository, project_id, enabled, cases)

    stages = []
    for stage in engine.STAGE_CATALOG:
        if stage.key not in enabled:
            stages.append({
                "key": stage.key, "label": stage.label, "kind": stage.kind,
                "enabled": False,
                "counts": {status: 0 for status in engine.STATUSES},
                "ready": 0, "backlog": 0, "rework_total": 0,
            })
            continue
        counts = {status: 0 for status in engine.STATUSES}
        ready = 0
        rework_total = 0
        for case in cases:
            row = matrix[case.id]
            cell = row[stage.key]
            counts[cell["status"]] += 1
            rework_total += cell["rework_count"]
            statuses = {key: value["status"] for key, value in row.items()}
            if cell["status"] in (engine.PENDING, engine.REJECTED) and engine.is_available(
                stage.key, statuses, enabled
            ):
                ready += 1
        stages.append({
            "key": stage.key, "label": stage.label, "kind": stage.kind,
            "enabled": True,
            "counts": counts,
            "ready": ready,
            "backlog": ready + counts[engine.IN_PROGRESS],
            "rework_total": rework_total,
        })

    bottleneck = None
    best = 0
    for stage in stages:
        if stage["enabled"] and stage["backlog"] > best:
            best = stage["backlog"]
            bottleneck = stage["key"]
    completed_cases = sum(
        1
        for case in cases
        if enabled and all(matrix[case.id][key]["status"] == engine.DONE for key in enabled)
    )
    return {
        "project_id": project_id,
        "configured": bool(enabled),
        "cases_total": len(cases),
        "completed_cases": completed_cases,
        "bottleneck": bottleneck,
        "stages": stages,
    }


def list_cases(db, *, project_id, stage_key=None, status=None, page=1, page_size=50):
    repository = WorkflowRepository(db)
    _project_or_404(repository, project_id)
    enabled = engine.ordered_enabled(_enabled_keys(repository, project_id))
    if stage_key is not None:
        _stage(stage_key)
    if status is not None and status not in engine.STATUSES:
        raise HTTPException(status_code=400, detail="Trạng thái không hợp lệ")
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    cases = repository.list_cases(project_id)
    matrix = _status_matrix(repository, project_id, enabled, cases)

    rows = []
    for case in cases:
        statuses = {key: value["status"] for key, value in matrix[case.id].items()}
        if stage_key is not None:
            cell = matrix[case.id].get(stage_key)
            if cell is None or (status is not None and cell["status"] != status):
                continue
        elif status is not None and not any(
            value["status"] == status for value in matrix[case.id].values()
        ):
            continue
        rows.append({
            "case_id": case.id,
            "case_key": case.case_key,
            "display_name": case.display_name,
            "stages": {
                key: {
                    **cell,
                    "available": engine.is_available(key, statuses, enabled),
                }
                for key, cell in matrix[case.id].items()
            },
        })
    total = len(rows)
    start = (page - 1) * page_size
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "enabled_stages": enabled,
        "items": rows[start:start + page_size],
    }


def list_case_events(db, *, project_id, case_id):
    repository = WorkflowRepository(db)
    _project_or_404(repository, project_id)
    if not repository.get_case(project_id, case_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ")
    return [
        {
            "id": event.id,
            "stage_key": event.stage_key,
            "action": event.action,
            "from_status": event.from_status,
            "to_status": event.to_status,
            "actor_user_id": event.actor_user_id,
            "reason": event.reason,
            "created_at": event.created_at.replace(tzinfo=timezone.utc).isoformat() if event.created_at else None,
        }
        for event in repository.events_for_case(case_id)
    ]


# --------------------------------------------------------------------- transitions
def _require_admin(actor):
    # Bước chuyển tay chỉ còn Chuẩn hóa, Bàn giao: chỉ Admin (T8 bỏ thành viên bước).
    if actor.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Chỉ quản trị viên được chuyển bước này")


def _current_statuses(repository, project_id, case_id, enabled):
    stored = {state.stage_key: state for state in repository.states_for_case(case_id)}
    statuses = {}
    derived = {}
    if any(engine.STAGES_BY_KEY[key].derived for key in enabled):
        progress = repository.entry_progress_by_case(project_id, case_id=case_id)
        derived = engine.derive_entry_statuses(**progress.get(case_id, {
            "report_total": 0,
            "reports_entered": 0,
            "submissions_total": 0,
            "submissions_under_review": 0,
            "submissions_completed": 0,
        }))
    for key in enabled:
        if engine.STAGES_BY_KEY[key].derived:
            statuses[key] = derived[key]
        else:
            state = stored.get(key)
            statuses[key] = state.status if state else engine.PENDING
    return statuses, stored


def transition_case_stage(db, *, project_id, case_id, stage_key, action, actor, reason=None):
    repository = WorkflowRepository(db)
    _project_or_404(repository, project_id)
    case = repository.get_case(project_id, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ")
    enabled = engine.ordered_enabled(_enabled_keys(repository, project_id))

    try:
        _stage(stage_key)
        _require_admin(actor)
        if stage_key in engine.PROJECT_STAGE_KEYS:
            raise HTTPException(status_code=409, detail={"code": "project_level_stage", "message": PROJECT_LEVEL_MESSAGE})

        # Lock the rows we may change so two actors cannot race on one case.
        for key in enabled:
            if not engine.STAGES_BY_KEY[key].derived:
                repository.get_state(case_id, key, lock=True)
        statuses, stored = _current_statuses(repository, project_id, case_id, enabled)
        changes = engine.apply_action(
            stage_key, action, statuses, enabled, reason=reason
        )
        now = get_utc_now()

        for key, new_status in changes.items():
            state = stored.get(key)
            old_status = state.status if state else engine.PENDING
            if state is None:
                state = repository.add_state(CaseStageState(
                    project_id=project_id,
                    case_id=case_id,
                    stage_key=key,
                    status=old_status,
                ))
                stored[key] = state
            state.status = new_status
            if new_status == engine.IN_PROGRESS:
                state.started_at = state.started_at or now
                state.completed_at = None
                # The admin who starts a case becomes its assignee unless one is already set.
                if key == stage_key and action == engine.START and state.assigned_user_id is None:
                    state.assigned_user_id = actor["id"]
            elif new_status == engine.DONE:
                state.completed_at = now
            repository.add_event(CaseStageEvent(
                project_id=project_id,
                case_id=case_id,
                stage_key=key,
                action=action,
                from_status=old_status,
                to_status=new_status,
                actor_user_id=actor["id"],
                reason=(str(reason).strip()[:500] if reason else None),
            ))
        db.commit()
    except engine.WorkflowError as error:
        db.rollback()
        raise _http_error(error)
    except Exception:
        db.rollback()
        raise
    return {
        "case_id": case_id,
        "stage_key": stage_key,
        "action": action,
        "statuses": {key: value for key, value in changes.items()},
    }


# --------------------------------------------------------------------------- XH8: bước theo cả dự án
PROJECT_LEVEL_MESSAGE = ("Chuẩn hóa, Bàn giao làm theo cả dự án: dùng khung \u201cChuẩn hóa, Bàn giao (cả dự án)\u201d "
                         "ở tab Tổng quan của hộp thoại Quy trình.")


def _iso_utc(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def _project_statuses(db, project_id, enabled, states):
    """Trạng thái từng bước đang bật của dự án; Check nhập = Xong khi cổng dự án qua (D5), trả kèm cổng."""
    gate = check_project_entry_qc_gate(db, project_id)
    statuses = {}
    for key in enabled:
        if key in engine.PROJECT_STAGE_KEYS:
            state = states.get(key)
            statuses[key] = state.status if state else engine.PENDING
        else:
            statuses[key] = engine.DONE if not gate["blocked"] else engine.IN_PROGRESS
    return statuses, gate


def get_project_stages(db, *, project_id):
    """Khung "Chuẩn hóa, Bàn giao (cả dự án)": trạng thái, thao tác làm được và lý do chưa bắt đầu được."""
    repository = WorkflowRepository(db)
    _project_or_404(repository, project_id)
    enabled = engine.ordered_enabled(_enabled_keys(repository, project_id))
    states = repository.project_states(project_id)
    statuses, gate = _project_statuses(db, project_id, enabled, states)
    items = []
    for key in engine.PROJECT_STAGE_KEYS:
        stage = engine.STAGES_BY_KEY[key]
        state = states.get(key)
        item = {
            "key": key, "label": stage.label, "enabled": key in enabled,
            "status": statuses.get(key, engine.PENDING),
            "started_at": _iso_utc(state.started_at) if state else None,
            "completed_at": _iso_utc(state.completed_at) if state else None,
            "rework_count": state.rework_count if state else 0,
            "actions": [], "blocked_code": None, "blocked_message": None,
        }
        if key in enabled:
            status = item["status"]
            if status in (engine.PENDING, engine.REJECTED):
                previous = engine.previous_enabled(key, enabled)
                if previous == "entry_qc" and gate["blocked"]:
                    item["blocked_code"], item["blocked_message"] = gate["code"], gate["message"]
                elif not engine.is_available(key, statuses, enabled):
                    label = engine.STAGES_BY_KEY[previous].label if previous else ""
                    item["blocked_code"], item["blocked_message"] = "stage_blocked", f"Bước {label} chưa hoàn tất."
                else:
                    item["actions"] = [engine.START]
            elif status == engine.IN_PROGRESS:
                item["actions"] = [engine.COMPLETE]
            elif status == engine.DONE and not engine.later_started(key, statuses, enabled):
                item["actions"] = [engine.REOPEN]
        items.append(item)
    return {
        "project_id": project_id,
        "stages": items,
        "events": [
            {"stage_key": event.stage_key, "action": event.action, "from_status": event.from_status,
             "to_status": event.to_status, "actor_user_id": event.actor_user_id, "reason": event.reason,
             "created_at": _iso_utc(event.created_at)}
            for event in repository.project_events(project_id, limit=20)
        ],
    }


def transition_project_stage(db, *, project_id, stage_key, action, actor, reason=None):
    """XH8 (D5): Admin bắt đầu / hoàn tất / mở lại Chuẩn hóa, Bàn giao của cả dự án.

    Bắt đầu Chuẩn hóa: mọi bộ hồ sơ của dự án đã qua Check nhập (đạt, hoặc không đạt đã xác nhận); Bàn giao: Chuẩn hóa xong.
    """
    repository = WorkflowRepository(db)
    try:
        _stage(stage_key)
        _require_admin(actor)
        if stage_key not in engine.PROJECT_STAGE_KEYS:
            raise engine.WorkflowError(
                "stage_derived", f"Bước '{engine.STAGES_BY_KEY[stage_key].label}' được tính từ dữ liệu nhập liệu, "
                                 "không chuyển thủ công")
        if repository.lock_project(project_id) is None:  # hai Admin bấm cùng lúc không chuyển hai lần
            raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
        enabled = engine.ordered_enabled(_enabled_keys(repository, project_id))
        states = repository.project_states(project_id)
        statuses, gate = _project_statuses(db, project_id, enabled, states)
        if (action == engine.START and stage_key in enabled
                and engine.previous_enabled(stage_key, enabled) == "entry_qc" and gate["blocked"]):
            raise HTTPException(status_code=409, detail={"code": gate["code"], "message": gate["message"]})
        changes = engine.apply_action(stage_key, action, statuses, enabled, reason=reason)
        now = get_utc_now()
        for key, new_status in changes.items():
            state = states.get(key)
            old_status = state.status if state else engine.PENDING
            if state is None:
                state = repository.add_project_state(ProjectStageState(
                    project_id=project_id, stage_key=key, status=old_status, rework_count=0))
                states[key] = state
            state.status = new_status
            if new_status == engine.IN_PROGRESS:
                state.started_at = state.started_at or now
                state.completed_at = None
                if key == stage_key and action == engine.START and state.assigned_user_id is None:
                    state.assigned_user_id = actor["id"]
            elif new_status == engine.DONE:
                state.completed_at = now
            repository.add_project_event(ProjectStageEvent(
                project_id=project_id,
                stage_key=key,
                action=action,
                from_status=old_status,
                to_status=new_status,
                actor_user_id=actor["id"],
                reason=(str(reason).strip()[:500] if reason else None),
            ))
        db.commit()
    except engine.WorkflowError as error:
        db.rollback()
        raise _http_error(error)
    except Exception:
        db.rollback()
        raise
    return {"project_id": project_id, "stage_key": stage_key, "action": action, "statuses": dict(changes)}


def list_my_work(db, *, project_id, user):
    """Bộ hồ sơ người kiểm tra đang giữ mà chưa chốt Check nhập (XH5: Check nhập theo bộ hồ sơ).

    Chỉ còn mục entry_qc: Chuẩn hóa, Bàn giao chỉ Admin làm ở admin.html.
    """
    repository = WorkflowRepository(db)
    _project_or_404(repository, project_id)
    # XH7a: Check nhập luôn bật nên không còn trường hợp dự án không có việc Check nhập.
    return list_reviewer_dossiers(db, project_id=project_id, user_id=user["id"])
