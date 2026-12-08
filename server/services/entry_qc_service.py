"""Check nhập liệu theo bộ hồ sơ (XH5; kế hoạch docs/plans/2026-12-07-giao-viec-theo-bo-ho-so.md, Q8, D2, D3).

Tỉ lệ lỗi và đạt / không đạt tính cho từng bộ hồ sơ (thư mục hồ sơ dưới thư mục hộp, D1). Chốt được khi mọi PDF văn
bản (không tính bìa) của bộ có bản nhập mới nhất đã duyệt (người dùng chọn 07/12/2026). Người chốt: người kiểm tra đang
giữ bộ, hoặc Admin (D3); không ai chốt bộ có bản nhập của chính mình (BR-04). Một vòng; kết quả lưu kèm ngưỡng đã dùng.
Bộ không đạt được trả về người nhập (XH6, D4; người dùng chọn 07/12/2026): người đang giữ vai nhập của bộ thấy file có
lỗi (mở lại bản nhập với ô người kiểm đã sửa tô sáng) và bấm xác nhận đã xem; xác nhận xong bộ coi như qua Check nhập.
Chưa xác nhận thì người đó không xin được bộ mới. Không còn "Admin duyệt kèm lý do".

Cổng sang bước sau của một hộp: mọi bộ hồ sơ của hộp đã qua Check nhập (đạt, hoặc không đạt đã được người nhập xác
nhận). Kết quả Check nhập theo hộp cũ (``case_entry_qc_results``) không tính (D8).

XC1 (người dùng chọn 08/12/2026): người kiểm duyệt xong một file thì file luôn sang "chờ người nhập xác nhận" (kể cả
khi không sửa ô nào). Chốt được khi mọi PDF văn bản đã kiểm (chờ xác nhận hoặc hoàn thành). Sau khi chốt, người nhập
xác nhận cả bộ một lần, cho cả bộ đạt lẫn bộ không đạt: mọi file đang chờ xác nhận của bộ sang hoàn thành. Bộ đạt chỉ
cần xác nhận khi còn file chờ xác nhận (bộ đạt cũ, mọi file đã hoàn thành, vẫn coi như đã qua).
"""

import logging
from datetime import timezone

from server.database import get_utc_now
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException

from server.models_entry_qc import DossierEntryQcResult
from server.models_workflow import CaseStageEvent
from server.repositories.workflow_repository import WorkflowRepository
from server.repositories.dossier_assignment_repository import DossierAssignmentRepository
from server.repositories.entry_qc_repository import EntryQcRepository
from server.repositories.submission_review_history_repository import SubmissionReviewHistoryRepository
from server.services.dossier_assignment_service import (
    COVER_ONLY_CODE,
    COVER_ONLY_MESSAGE,
    _lock_project,
    is_cover_only,
    project_dossiers,
)
from server.services.project_policy_service import get_effective_policy
from server.utils.dossier_utils import dossier_folder_key

audit_logger = logging.getLogger("server.audit.dossier_entry_qc")

REVIEW_DONE_STATUS = "completed"
CONFIRM_STATUS = "pending_input_confirmation"
REVIEWED_STATUSES = (CONFIRM_STATUS, REVIEW_DONE_STATUS)  # XC1: file đã được người kiểm duyệt
REOPEN_REASON_MAX_LENGTH = 300
REOPEN_ACTION = "reopen_dossier"
SELF_REVIEW_MESSAGE = "Người check nhập liệu không được trùng người nhập liệu (của bất kỳ PDF nào trong bộ hồ sơ)."


def _utc_iso(value):
    """Giờ lưu trong DB là UTC không kèm múi giờ; trả ISO có "+00:00" như các API khác."""
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def _name(user):
    return (user.full_name or user.username) if user else None


def _rate(error_fields, total_fields):
    return (Decimal(error_fields) * 100 / Decimal(total_fields)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def result_state(row, awaiting=False) -> str:
    """not_finalized | passed | passed_unconfirmed | failed | acknowledged.

    failed: không đạt, chờ người nhập xác nhận (XH6); acknowledged: không đạt đã xác nhận, coi như qua (D4).
    passed_unconfirmed (XC1): đạt nhưng bộ còn file chờ người nhập xác nhận (``awaiting``) và chưa xác nhận cả bộ.
    """
    if row is None:
        return "not_finalized"
    if row.passed:
        return "passed_unconfirmed" if awaiting and row.acknowledged_at is None else "passed"
    return "acknowledged" if row.acknowledged_at is not None else "failed"


def needs_confirmation(state) -> bool:
    """Bộ đã chốt, chờ người nhập xác nhận cả bộ (XC1)."""
    return state in ("failed", "passed_unconfirmed")


def result_cleared(row, awaiting=False) -> bool:
    return result_state(row, awaiting) in ("passed", "acknowledged")


def dossier_awaiting(dossier, latest) -> bool:
    """Bộ còn file (kể cả bìa) có bản nhập mới nhất chờ người nhập xác nhận; latest: {document_id: status}."""
    return any(latest.get(document_id) == CONFIRM_STATUS for document_id in dossier["all_document_ids"])


def awaiting_by_dossier(repository, dossiers) -> dict:
    """{(case_id, folder_key): còn file chờ xác nhận} cho các bộ (một lượt truy vấn)."""
    dossiers = list(dossiers)
    latest = repository.latest_statuses_by_document(
        document_id for dossier in dossiers for document_id in dossier["all_document_ids"])
    return {(dossier["case_id"], dossier["folder_key"]): dossier_awaiting(dossier, latest) for dossier in dossiers}


def result_dict(row, users=None, awaiting=False) -> dict | None:
    if row is None:
        return None
    users = users or {}
    return {
        "round": row.round,
        "state": result_state(row, awaiting),
        "reports_total": row.reports_total,
        "reports_assessed": row.reports_assessed,
        "error_reports": row.error_reports,
        "total_fields": row.total_fields,
        "error_fields": row.error_fields,
        "rate_percent": float(row.rate_percent),
        "threshold_percent": float(row.threshold_percent),
        "passed": bool(row.passed),
        "created_at": _utc_iso(row.created_at),
        "created_by_name": _name(users.get(row.created_by_user_id)),
        "acknowledged_at": _utc_iso(row.acknowledged_at),
        "acknowledged_by_name": _name(users.get(row.acknowledged_by_user_id)),
    }


def _labels(items, limit=3):
    names = [item["label"] for item in items[:limit]]
    return ", ".join(names) + ("…" if len(items) > limit else "")


def _entry_qc_gate(dossiers, results, scope, empty_message, awaiting=None):
    """Mọi bộ hồ sơ đã qua Check nhập (đạt, hoặc đã được người nhập xác nhận); scope: "của hộp" / "của dự án".

    awaiting: {(case_id, folder_key): còn file chờ xác nhận} (XC1).
    """
    awaiting = awaiting or {}
    if not dossiers:
        return {"blocked": True, "code": "entry_qc_not_finalized", "message": empty_message}
    pending = [d for d in dossiers if (d["case_id"], d["folder_key"]) not in results]
    if pending:
        message = (f"Còn {len(pending)}/{len(dossiers)} bộ hồ sơ {scope} chưa chốt Check nhập liệu: "
                   f"{_labels(pending)}.")
        cover_only = [d for d in pending if is_cover_only(d)]
        if cover_only:  # D12: bộ chỉ có bìa là bộ chưa xong, ghi rõ là lỗi dữ liệu
            message += (f" Trong đó {len(cover_only)} bộ chỉ có file bìa, chưa có PDF văn bản (lỗi dữ liệu: tải bổ "
                        f"sung hoặc xóa bìa): {_labels(cover_only)}.")
        return {"blocked": True, "code": "entry_qc_not_finalized", "message": message}
    def key(d):
        return d["case_id"], d["folder_key"]

    failed = [d for d in dossiers if result_state(results[key(d)]) == "failed"]
    if failed:
        row = results[key(failed[0])]
        return {"blocked": True, "code": "entry_qc_failed",
                "message": f"{len(failed)} bộ hồ sơ không đạt ngưỡng lỗi, chờ người nhập xác nhận đã xem: "
                           f"{failed[0]['label']} {float(row.rate_percent)}% (cần dưới "
                           f"{float(row.threshold_percent)}%)"
                           + (f", {_labels(failed[1:])}" if len(failed) > 1 else "") + "."}
    unconfirmed = [d for d in dossiers if not result_cleared(results[key(d)], awaiting.get(key(d), False))]
    if unconfirmed:  # XC1: bộ đạt còn file chờ người nhập xác nhận
        return {"blocked": True, "code": "entry_qc_unconfirmed",
                "message": f"{len(unconfirmed)} bộ hồ sơ đạt Check nhập, chờ người nhập xác nhận cả bộ: "
                           f"{_labels(unconfirmed)}."}
    return {"blocked": False, "code": None, "message": None}


def check_entry_qc_gate(db, project_id, case_id):
    """Hộp qua Check nhập khi mọi bộ hồ sơ của hộp đã qua (dùng để xem theo hộp; cổng Chuẩn hóa tính theo dự án, XH8)."""
    dossiers = [
        dossier for (dossier_case_id, _folder), dossier in
        project_dossiers(DossierAssignmentRepository(db).active_assets(project_id)).items()
        if dossier_case_id == case_id
    ]
    repository = DossierAssignmentRepository(db)
    return _entry_qc_gate(dossiers, EntryQcRepository(db).dossier_results(project_id), "của hộp",
                          "Hộp chưa có bộ hồ sơ nào (chưa có PDF) để Check nhập liệu.",
                          awaiting_by_dossier(repository, dossiers))


def check_project_entry_qc_gate(db, project_id):
    """XH8 (D5): Chuẩn hóa chạy được khi mọi bộ hồ sơ của dự án đã qua Check nhập (bộ chỉ có bìa là bộ chưa xong, D12)."""
    repository = DossierAssignmentRepository(db)
    dossiers = list(project_dossiers(repository.active_assets(project_id)).values())
    return _entry_qc_gate(dossiers, EntryQcRepository(db).dossier_results(project_id), "của dự án",
                          "Dự án chưa có bộ hồ sơ nào (chưa có PDF) để Check nhập liệu.",
                          awaiting_by_dossier(repository, dossiers))


def _dossier_or_404(repository, project_id, case_id, folder_key):
    dossier = project_dossiers(repository.active_assets(project_id)).get((case_id, folder_key))
    if dossier is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ hồ sơ (hoặc bộ chưa có PDF)")
    return dossier


def _check_permission(repository, *, project_id, case_id, folder_key, actor):
    """D3: người kiểm tra đang giữ bộ, hoặc Admin."""
    if repository.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    if actor.get("role") == "admin":
        return
    row = repository.active_row(case_id, folder_key, "reviewer")
    if row is None or row.user_id != actor["id"]:
        raise HTTPException(status_code=403, detail={
            "code": "forbidden", "message": "Chỉ người kiểm tra đang giữ bộ hồ sơ này hoặc Admin được Check nhập liệu."})


def _review_progress(repository, dossier):
    """(số PDF văn bản đã kiểm, tổng, còn file chờ người nhập xác nhận); XC1: đã kiểm = chờ xác nhận hoặc hoàn thành."""
    latest = repository.latest_statuses_by_document(dossier["all_document_ids"])
    approved = sum(1 for document_id in dossier["document_ids"] if latest.get(document_id) in REVIEWED_STATUSES)
    return approved, len(dossier["document_ids"]), dossier_awaiting(dossier, latest)


def _finalize_block(*, result, approved, total, total_fields, self_review, cover_only):
    """Lý do chưa chốt được (mã, lời) hoặc None."""
    if result is not None:
        return "already_finalized", "Bộ hồ sơ đã chốt kết quả Check nhập liệu."
    if cover_only:  # XH6c (D12)
        return COVER_ONLY_CODE, COVER_ONLY_MESSAGE
    if self_review:
        return "self_review", SELF_REVIEW_MESSAGE
    if approved < total or total == 0:
        return "entry_qc_not_done", f"Bộ hồ sơ chưa kiểm xong: đã kiểm {approved}/{total} PDF văn bản."
    if total_fields <= 0:
        return "no_fields", "Bộ hồ sơ không có trường dữ liệu nào để tính tỷ lệ lỗi."
    return None


def get_dossier_entry_qc(db, *, project_id, case_id, folder_key, actor):
    repository = DossierAssignmentRepository(db)
    _check_permission(repository, project_id=project_id, case_id=case_id, folder_key=folder_key, actor=actor)
    dossier = _dossier_or_404(repository, project_id, case_id, folder_key)
    qc = EntryQcRepository(db)
    approved, total, awaiting = _review_progress(repository, dossier)
    stats = qc.quality_stats(dossier["all_document_ids"])
    policy = get_effective_policy(db, project_id=project_id)
    live = None
    if stats["total_fields"] > 0:
        threshold = policy["error_threshold_percent"]
        rate = _rate(stats["error_fields"], stats["total_fields"])
        live = {
            "reports_total": qc.submission_count(dossier["all_document_ids"]),
            **stats,
            "rate_percent": float(rate),
            "threshold_percent": float(threshold),
            "would_pass": rate < threshold,
        }
    result = qc.dossier_result(case_id, folder_key)
    users = repository.users_by_ids(
        [result.created_by_user_id, result.acknowledged_by_user_id] if result else [])
    block = _finalize_block(
        result=result, approved=approved, total=total, total_fields=stats["total_fields"],
        self_review=qc.has_submission_by_user(dossier["all_document_ids"], actor["id"]),
        cover_only=is_cover_only(dossier),
    )
    return {
        "case_id": case_id,
        "folder_key": folder_key,
        "label": dossier["label"],
        "documents_total": total,
        "documents_approved": approved,
        "review_done": total > 0 and approved == total,
        "live": live,
        "result": result_dict(result, users, awaiting),
        "state": result_state(result, awaiting),
        "can_finalize": block is None,
        # XH6b: Admin mở lại bộ đã chốt (dự án chưa khóa bàn giao).
        "can_reopen": bool(result is not None and actor.get("role") == "admin"
                           and repository.get_project(project_id).handover_locked_at is None),
        "blocked_code": block[0] if block else None,
        "blocked_reason": block[1] if block else None,
    }


def finalize_dossier_entry_qc(db, *, project_id, case_id, folder_key, actor):
    repository = DossierAssignmentRepository(db)
    _check_permission(repository, project_id=project_id, case_id=case_id, folder_key=folder_key, actor=actor)
    _lock_project(repository, db, project_id)  # hai người bấm cùng lúc không chốt hai lần; dự án khóa bàn giao: 423
    dossier = _dossier_or_404(repository, project_id, case_id, folder_key)
    qc = EntryQcRepository(db)
    approved, total, awaiting = _review_progress(repository, dossier)
    stats = qc.quality_stats(dossier["all_document_ids"])
    block = _finalize_block(
        result=qc.dossier_result(case_id, folder_key), approved=approved, total=total,
        total_fields=stats["total_fields"],
        self_review=qc.has_submission_by_user(dossier["all_document_ids"], actor["id"]),
        cover_only=is_cover_only(dossier),
    )
    if block:
        raise HTTPException(status_code=409, detail={"code": block[0], "message": block[1]})
    threshold = get_effective_policy(db, project_id=project_id)["error_threshold_percent"]
    rate = _rate(stats["error_fields"], stats["total_fields"])
    row = qc.add_result(DossierEntryQcResult(
        project_id=project_id,
        case_id=case_id,
        folder_key=folder_key,
        round=1,
        reports_total=qc.submission_count(dossier["all_document_ids"]),
        reports_assessed=stats["reports_assessed"],
        error_reports=stats["error_reports"],
        total_fields=stats["total_fields"],
        error_fields=stats["error_fields"],
        rate_percent=rate,
        threshold_percent=threshold,
        passed=bool(rate < threshold),
        created_by_user_id=actor["id"],
    ))
    db.commit()
    data = result_dict(row, repository.users_by_ids([actor["id"]]), awaiting)
    data["label"] = dossier["label"]
    return data


APPROVE_ALL_STATUS = "pending_review"


def approve_dossier_of_submission(db, *, submission_id, actor):
    """SN7 (người dùng 08/12/2026: "thêm tính năng duyệt toàn bộ hồ sơ"; chọn "đánh dấu đã kiểm và chốt luôn").

    Từ một bản nhập trên trang kiểm tra: mọi file "chờ kiểm duyệt" (bản mới nhất) của bộ hồ sơ chứa nó được đánh dấu
    đã kiểm, giữ nguyên dữ liệu người nhập (như "Lưu kết quả kiểm tra" từng file mà không sửa ô nào: XC1, sang chờ người
    nhập xác nhận), rồi chốt Check nhập của bộ. Một giao dịch: chốt không được thì không file nào đổi.
    """
    from server.repositories import SubmissionRepository
    from server.services.project_workspace_service import project_id_of_folder

    submission = SubmissionRepository(db).get(submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ.")
    qc = EntryQcRepository(db)
    location = qc.document_dossier_locations({submission.assigned_document_id}).get(submission.assigned_document_id)
    project_id = project_id_of_folder(submission.folder_path)
    if location is None or not project_id:
        raise HTTPException(status_code=404, detail="Bản nhập này không thuộc bộ hồ sơ nào của dự án.")
    case_id, case_key, relative_path = location
    return approve_dossier_and_finalize(
        db, project_id=project_id, case_id=case_id,
        folder_key=dossier_folder_key(relative_path, case_key), actor=actor,
    )


def approve_dossier_and_finalize(db, *, project_id, case_id, folder_key, actor):
    import json

    from server.repositories.submission_view_repository import SubmissionViewRepository
    from server.services.handover_lock_service import ensure_submission_editable
    from server.services.review_workflow_service import ReviewWorkflowService
    from server.services.submission_quality_service import SubmissionQualityService

    repository = DossierAssignmentRepository(db)
    _check_permission(repository, project_id=project_id, case_id=case_id, folder_key=folder_key, actor=actor)
    dossier = _dossier_or_404(repository, project_id, case_id, folder_key)
    qc = EntryQcRepository(db)
    # Chặn sớm những lý do chốt không được mà duyệt file không gỡ được.
    block = _finalize_block(
        result=qc.dossier_result(case_id, folder_key), approved=1, total=1, total_fields=1,
        self_review=qc.has_submission_by_user(dossier["all_document_ids"], actor["id"]),
        cover_only=is_cover_only(dossier),
    )
    if block:
        raise HTTPException(status_code=409, detail={"code": block[0], "message": block[1]})
    pending = sorted(
        (
            submission for submission, _assessment in qc.latest_assessments(dossier["all_document_ids"]).values()
            if submission.status == APPROVE_ALL_STATUS
        ),
        key=lambda submission: submission.id,
    )
    viewers = {
        submission_id: viewer
        for submission_id, viewer in SubmissionViewRepository(db).active_map({s.id for s in pending}).items()
        if viewer.get("user_id") != actor["id"]
    }
    if viewers:
        names = sorted({str(viewer.get("username") or "người khác") for viewer in viewers.values()})
        raise HTTPException(status_code=409, detail={
            "code": "submission_in_use",
            "message": f"Có {len(viewers)} file của bộ đang được {', '.join(names)} mở. Đóng các file đó rồi thử lại.",
        })
    try:
        for submission in pending:
            ensure_submission_editable(db, submission)
            ReviewWorkflowService.require_assigned_reviewer(submission, actor, db)
            stored_data = json.loads(submission.data_json or "{}")
            stored_data.pop("_wrong_fields", None)
            SubmissionQualityService.assess_confirmed_review(submission, stored_data, actor["id"], db)
            submission.data_json = json.dumps(stored_data, ensure_ascii=False)
            submission.is_checked = True
            submission.status = CONFIRM_STATUS
        db.flush()
        data = finalize_dossier_entry_qc(
            db, project_id=project_id, case_id=case_id, folder_key=folder_key, actor=actor,
        )
    except Exception:
        db.rollback()
        raise
    data["approved_files"] = len(pending)
    audit_logger.info(
        "approve_all dossier project=%s case=%s folder=%s files=%s by=%s",
        project_id, case_id, folder_key, len(pending), actor["id"],
    )
    return data


def dossier_error_files(db, dossier, assets_by_document) -> list[dict]:
    """File có lỗi của bộ: bản nhập mới nhất có ô người kiểm đã sửa (thứ tự đường dẫn)."""
    latest = EntryQcRepository(db).latest_assessments(dossier["all_document_ids"])
    files = []
    for document_id in dossier["all_document_ids"]:
        submission, assessment = latest.get(document_id, (None, None))
        if submission is None or assessment is None or not int(assessment.changed_field_count or 0):
            continue
        asset = assets_by_document.get(document_id)
        files.append({
            "document_id": document_id,
            "submission_id": submission.id,
            "name": asset.original_filename if asset else str(document_id),
            "relative_path": asset.relative_path if asset else None,
            "changed_field_count": int(assessment.changed_field_count or 0),
            "visible_field_count": int(assessment.visible_field_count or 0),
        })
    return sorted(files, key=lambda item: str(item["relative_path"] or item["name"]).casefold())


def acknowledge_dossier_entry_qc(db, *, project_id, case_id, folder_key, actor):
    """D4, XC1: người đang giữ vai nhập của bộ xác nhận cả bộ một lần (bộ không đạt, hoặc bộ đạt còn file chờ xác nhận).

    Mọi file của bộ (kể cả bìa) có bản nhập mới nhất đang chờ người nhập xác nhận sang hoàn thành, ghi lịch sử xác nhận
    như xác nhận từng file (giữ nguyên giá trị người kiểm đã sửa). Bộ đã chốt bị khóa sửa (D11) nhưng lệnh này vẫn chạy.
    """
    from server.services.submission_quality_service import SubmissionQualityService  # tránh vòng import

    repository = DossierAssignmentRepository(db)
    if repository.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    _lock_project(repository, db, project_id)
    dossier = _dossier_or_404(repository, project_id, case_id, folder_key)
    holder = repository.active_row(case_id, folder_key, "input")
    if holder is None or holder.user_id != actor["id"]:
        raise HTTPException(status_code=403, detail={
            "code": "forbidden", "message": "Chỉ người đang giữ vai nhập của bộ hồ sơ được xác nhận."})
    qc = EntryQcRepository(db)
    row = qc.dossier_result(case_id, folder_key)
    latest = qc.latest_assessments(dossier["all_document_ids"])
    waiting = [submission for submission, _assessment in latest.values() if submission.status == CONFIRM_STATUS]
    state = result_state(row, bool(waiting))
    if not needs_confirmation(state):
        message = {
            "not_finalized": ("not_finalized", "Bộ hồ sơ chưa chốt kết quả Check nhập liệu."),
            "passed": ("not_failed", "Bộ hồ sơ đạt Check nhập và không còn file chờ xác nhận."),
            "acknowledged": ("already_acknowledged", "Bộ hồ sơ đã được xác nhận."),
        }[state]
        raise HTTPException(status_code=409, detail={"code": message[0], "message": message[1]})
    history = SubmissionReviewHistoryRepository(db)
    for submission in sorted(waiting, key=lambda item: item.id):
        review = history.latest_confirmed_review(submission.id)
        if review is not None and history.get_input_correction(review.id) is None:
            SubmissionQualityService.apply_input_correction(submission, {}, actor["id"], db)
        else:  # bản nhập không có lịch sử kiểm (dữ liệu cũ): chỉ đổi trạng thái
            submission.status = REVIEW_DONE_STATUS
            submission.is_checked = True
    row.acknowledged_at = get_utc_now()
    row.acknowledged_by_user_id = actor["id"]
    db.commit()
    data = result_dict(row, repository.users_by_ids([row.created_by_user_id, actor["id"]]))
    data["label"] = dossier["label"]
    data["confirmed_files"] = len(waiting)
    return data


def reviewer_visible_submissions(db, submissions) -> list:
    """D18 (XC2): danh sách "Hồ sơ cần kiểm tra" của người kiểm: bản chờ duyệt, cộng bản đã kiểm (chờ người nhập xác
    nhận / hoàn thành) là bản nhập mới nhất của PDF thuộc bộ chưa chốt Check nhập. Chốt bộ xong thì bản đã kiểm ẩn đi."""
    submissions = list(submissions)
    reviewed = [s for s in submissions if s.status in REVIEWED_STATUSES and s.assigned_document_id is not None]
    keep = set()
    if reviewed:
        qc = EntryQcRepository(db)
        document_ids = {s.assigned_document_id for s in reviewed}
        latest = qc.latest_assessments(document_ids)
        locations = qc.document_dossier_locations(document_ids)
        finalized = qc.finalized_keys({location[0] for location in locations.values()})
        for submission in reviewed:
            location = locations.get(submission.assigned_document_id)
            newest = latest.get(submission.assigned_document_id, (None, None))[0]
            if location is None or newest is None or newest.id != submission.id:
                continue
            case_id, case_key, relative_path = location
            if (case_id, dossier_folder_key(relative_path, case_key)) not in finalized:
                keep.add(submission.id)
    return [s for s in submissions if s.status == "pending_review" or s.id in keep]


def list_reviewer_dossiers(db, *, project_id, user_id) -> list[dict]:
    """Bộ hồ sơ người kiểm tra đang giữ trong dự án mà chưa chốt Check nhập (tab Việc của tôi)."""
    repository = DossierAssignmentRepository(db)
    held = {
        (row.case_id, row.folder_key) for row in repository.active_for_project(project_id)
        if row.role == "reviewer" and row.user_id == user_id
    }
    if not held:
        return []
    results = EntryQcRepository(db).dossier_results(project_id)
    dossiers = [dossier for key, dossier in project_dossiers(repository.active_assets(project_id)).items()
                if key in held and key not in results]
    latest = repository.latest_statuses_by_document(
        document_id for dossier in dossiers for document_id in dossier["document_ids"])
    items = []
    for dossier in dossiers:
        total = len(dossier["document_ids"])
        approved = sum(1 for document_id in dossier["document_ids"] if latest.get(document_id) in REVIEWED_STATUSES)
        items.append({
            "case_id": dossier["case_id"],
            "case_key": dossier["case_key"],
            "folder_key": dossier["folder_key"],
            "display_name": dossier["label"],
            "stage_key": "entry_qc",
            "documents_total": total,
            "documents_approved": approved,
            "gate_code": "entry_qc_ready" if total and approved == total else "entry_qc_waiting_review",
        })
    return items


def _reopen_log_text(label, reason, row, users) -> str:
    """Nhật ký "Mở lại bộ": bộ, lý do và kết quả cũ (tỉ lệ, ngưỡng, người chốt, người xác nhận) để không mất dấu."""
    old = (f"{float(row.rate_percent)}% / ngưỡng {float(row.threshold_percent)}%, "
           f"{'đạt' if row.passed else 'không đạt'}, chốt bởi {_name(users.get(row.created_by_user_id)) or '?'} "
           f"lúc {_utc_iso(row.created_at)}")
    if row.acknowledged_at is not None:
        old += f", xác nhận bởi {_name(users.get(row.acknowledged_by_user_id)) or '?'} lúc {_utc_iso(row.acknowledged_at)}"
    return f"Mở lại bộ {label}: {reason} | Kết quả cũ: {old}"[:500]


def reopen_dossier_entry_qc(db, *, project_id, case_id, folder_key, reason, actor):
    """XH6b (D11): Admin mở lại bộ đã chốt để sửa; kết quả chốt mất hiệu lực, bộ phải chốt lại.

    Bắt buộc lý do; kết quả cũ và lý do ghi vào nhật ký của hộp (case_stage_events, chỉ ghi thêm) và log audit.
    """
    if actor.get("role") != "admin":
        raise HTTPException(status_code=403, detail={
            "code": "forbidden", "message": "Chỉ Admin được mở lại bộ hồ sơ đã chốt Check nhập liệu."})
    text = " ".join(str(reason or "").split())
    if not text:
        raise HTTPException(status_code=400, detail={"code": "reason_required", "message": "Cần nhập lý do mở lại bộ."})
    if len(text) > REOPEN_REASON_MAX_LENGTH:
        raise HTTPException(status_code=400, detail={
            "code": "text_too_long", "message": f"Lý do tối đa {REOPEN_REASON_MAX_LENGTH} ký tự."})
    repository = DossierAssignmentRepository(db)
    _lock_project(repository, db, project_id)  # 404 dự án; 423 dự án đã khóa bàn giao (D9)
    qc = EntryQcRepository(db)
    row = qc.dossier_result(case_id, folder_key)
    if row is None or row.project_id != project_id:
        raise HTTPException(status_code=409, detail={
            "code": "not_finalized", "message": "Bộ hồ sơ chưa chốt Check nhập liệu, không cần mở lại."})
    dossier = project_dossiers(repository.active_assets(project_id)).get((case_id, folder_key))
    label = dossier["label"] if dossier else folder_key
    users = repository.users_by_ids([row.created_by_user_id, row.acknowledged_by_user_id])
    previous = result_dict(row, users)
    WorkflowRepository(db).add_event(CaseStageEvent(
        project_id=project_id,
        case_id=case_id,
        stage_key="entry_qc",
        action=REOPEN_ACTION,
        from_status=result_state(row),
        to_status="not_finalized",
        actor_user_id=actor["id"],
        reason=_reopen_log_text(label, text, row, users),
    ))
    qc.delete_result(row)
    db.commit()
    audit_logger.info(
        "dossier_entry_qc_reopened project_id=%s case_id=%s folder_key=%s actor_user_id=%s previous_state=%s",
        project_id, case_id, folder_key, actor["id"], previous["state"],
    )
    return {"label": label, "case_id": case_id, "folder_key": folder_key, "state": "not_finalized",
            "previous": previous, "reason": text}
