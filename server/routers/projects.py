from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from server.database import get_db, get_utc_now
from server.routers.auth import get_admin_user, get_current_user
from server.routers.project_access import get_project_input_member, get_project_reviewer_member
from server.services.project_service import create_project, list_projects, update_project_status
from server.services.project_admin_service import (
    delete_project,
    hard_delete_project_pdf,
    list_project_assets,
    update_project_members,
)
from server.services.project_policy_service import get_project_policy, update_project_policy
from server.services.project_template_refresh_service import refresh_project_template
from server.services.normalization_plan_service import ascii_name, build_plan, plan_workbook
from server.services.project_dashboard_service import build_dashboard
from server.services.handover_lock_service import ensure_project_editable, lock_project, unlock_project
from server.services.handover_package_service import read_job, report_path, start_package
from server.services.project_ocr_scan_service import (
    clear_scan,
    read_scan,
    start_scan,
    stop_scan,
    suggestions_for_user,
)
from server.services.project_workspace_service import get_project_workspace
from server.services.export_job_service import (
    ExportJobBusyError,
    public_export_job,
    start_export_job,
)
from server.services.dossier_assignment_service import (
    assign_dossier,
    input_request_status,
    list_action_needed_dossiers,
    list_project_dossiers,
    request_input_dossier,
    request_review_dossier,
    review_request_status,
    revoke_dossier,
)
from server.services.api_rate_limit_service import enforce_heavy_api_rate_limit
from server.services.project_reporting_service import (
    get_project_or_404,
    get_project_submissions,
    list_project_submission_folders,
    resolve_project_template_path,
)


router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreateRequest(BaseModel):
    name: str | None = None
    root_folder_name: str
    template_id: int
    start_date: datetime | None = None
    end_date: datetime | None = None
    case_level: int
    report_mode: Literal["folder_level", "pdf"]
    report_level: int | None = None
    input_user_ids: list[int] = Field(default_factory=list)
    reviewer_user_ids: list[int] = Field(default_factory=list)


class ProjectMembersUpdateRequest(BaseModel):
    input_user_ids: list[int] = Field(default_factory=list)
    reviewer_user_ids: list[int] = Field(default_factory=list)


class ProjectStatusUpdateRequest(BaseModel):
    status: Literal["new", "in_progress", "completed", "overdue"]


class DossierAssignRequest(BaseModel):
    case_id: int
    folder_key: str = Field(max_length=255)
    role: Literal["input", "reviewer"]
    user_id: int


class DossierRevokeRequest(BaseModel):
    case_id: int
    folder_key: str = Field(max_length=255)
    role: Literal["input", "reviewer"]
    reason: str
    note: str | None = None
    new_user_id: int | None = None


@router.post("")
def api_create_project(
    request: ProjectCreateRequest,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    project = create_project(
        db,
        name=request.name,
        root_folder_name=request.root_folder_name,
        template_id=request.template_id,
        start_date=request.start_date,
        end_date=request.end_date,
        case_level=request.case_level,
        report_mode=request.report_mode,
        report_level=request.report_level,
        input_user_ids=request.input_user_ids,
        reviewer_user_ids=request.reviewer_user_ids,
        created_by_user_id=current_user["id"],
    )
    return {"status": "ok", "project_id": project.id}


@router.get("")
def api_list_projects(
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {"status": "ok", "data": list_projects(db, current_user=current_user)}


@router.get("/mine")
def api_list_my_projects(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"status": "ok", "data": list_projects(db, current_user=current_user)}


@router.get("/action-needed-dossiers")
def api_list_action_needed_dossiers(
    project_id: int | None = None,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": list_action_needed_dossiers(db, project_id=project_id),
    }


@router.get("/{project_id}/dossiers")
def api_list_project_dossiers(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {"status": "ok", "data": list_project_dossiers(db, project_id=project_id)}


@router.get("/{project_id}/dossiers/request-input")
def api_input_request_status(
    project_id: int,
    current_user: dict = Depends(get_project_input_member),
    db: Session = Depends(get_db),
):
    return {"status": "ok", "data": input_request_status(db, project_id=project_id, user_id=current_user["id"])}


@router.post("/{project_id}/dossiers/request-input")
def api_request_input_dossier(
    project_id: int,
    current_user: dict = Depends(get_project_input_member),
    db: Session = Depends(get_db),
):
    return request_input_dossier(db, project_id=project_id, user_id=current_user["id"])


@router.get("/{project_id}/dossiers/request-review")
def api_review_request_status(
    project_id: int,
    current_user: dict = Depends(get_project_reviewer_member),
    db: Session = Depends(get_db),
):
    """XH7: người kiểm tra xem có xin được bộ hồ sơ để kiểm không."""
    return {"status": "ok", "data": review_request_status(db, project_id=project_id, user_id=current_user["id"])}


@router.post("/{project_id}/dossiers/request-review")
def api_request_review_dossier(
    project_id: int,
    current_user: dict = Depends(get_project_reviewer_member),
    db: Session = Depends(get_db),
):
    """XH7 (Q7): nhận 1 bộ hồ sơ đã nhập xong để kiểm."""
    return request_review_dossier(db, project_id=project_id, user_id=current_user["id"])


@router.post("/{project_id}/dossiers/assign")
def api_assign_dossier(
    project_id: int,
    request: DossierAssignRequest,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return assign_dossier(
        db,
        project_id=project_id,
        case_id=request.case_id,
        folder_key=request.folder_key,
        role=request.role,
        user_id=request.user_id,
        actor_user_id=current_user["id"],
    )


@router.post("/{project_id}/dossiers/revoke")
def api_revoke_dossier(
    project_id: int,
    request: DossierRevokeRequest,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return revoke_dossier(
        db,
        project_id=project_id,
        case_id=request.case_id,
        folder_key=request.folder_key,
        role=request.role,
        reason_code=request.reason,
        note=request.note,
        new_user_id=request.new_user_id,
        actor_user_id=current_user["id"],
    )


@router.put("/{project_id}")
@router.put("/{project_id}/status")
def api_update_project_status(
    project_id: int,
    request: ProjectStatusUpdateRequest,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": update_project_status(
            db,
            project_id=project_id,
            status=request.status,
        ),
    }


@router.delete("/{project_id}")
def api_delete_project(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    data = delete_project(db, project_id=project_id)
    clear_scan(project_id)  # kết quả quét OCR có nội dung văn bản: xóa cùng dự án
    return {"status": "ok", "data": data}


@router.post("/{project_id}/template-refresh")
def api_refresh_project_template(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Dự án nhận cột mới thêm ở cuối biểu mẫu (MB2); đổi hoặc chèn giữa cột cũ thì từ chối."""
    return {"status": "ok", "data": refresh_project_template(db, project_id=project_id)}


@router.get("/{project_id}/normalization-plan")
def api_get_normalization_plan(
    project_id: int,
    format: Literal["xlsx", "json"] = "xlsx",
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Kế hoạch chuẩn hóa (G1, chỉ đọc): mã hồ sơ, mã văn bản, đường dẫn bàn giao QC-03/QC-04."""
    plan = build_plan(db, project_id=project_id)
    if format == "json":
        return {"status": "ok", "data": {key: plan[key] for key in ("project", "organ_code", "root", "summary")}}
    filename = f"Xem_truoc_dong_goi_{ascii_name(plan['project']['name']) or project_id}.xlsx"
    return Response(
        content=plan_workbook(plan),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class HandoverLockRequest(BaseModel):
    note: str | None = None


class HandoverUnlockRequest(BaseModel):
    reason: str | None = None


@router.post("/{project_id}/handover-lock")
def api_lock_project_handover(
    project_id: int,
    request: HandoverLockRequest | None = None,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Khóa sửa hồ sơ sau bàn giao (K1): cần một lần đóng gói bàn giao đã xong."""
    note = request.note if request else None
    return {"status": "ok", "data": lock_project(db, project_id=project_id, note=note, actor=current_user)}


@router.delete("/{project_id}/handover-lock")
def api_unlock_project_handover(
    project_id: int,
    request: HandoverUnlockRequest | None = None,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Mở khóa bàn giao (K1): bắt buộc lý do, ghi nhật ký audit."""
    reason = request.reason if request else None
    return {"status": "ok", "data": unlock_project(db, project_id=project_id, reason=reason, actor=current_user)}


@router.get("/{project_id}/dashboard")
def api_get_project_dashboard(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Bảng tiến độ dự án (D1, chỉ đọc): hộp theo bước, văn bản, sản lượng 14 ngày, dự kiến xong."""
    return {"status": "ok", "data": build_dashboard(db, project_id, get_utc_now())}


@router.post("/{project_id}/handover-package")
def api_start_handover_package(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Đóng gói bàn giao (G2): chép file theo kế hoạch chuẩn hóa, SHA-256, metadata NN-SIP; chạy nền."""
    from server.database import SessionLocal

    job = start_package(db, project_id=project_id, current_user=current_user, session_factory=SessionLocal)
    return {"status": "ok", "data": job}


@router.get("/{project_id}/handover-package")
def api_get_handover_package(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
):
    return {"status": "ok", "data": read_job(project_id) or {"project_id": project_id, "state": "none"}}


@router.get("/{project_id}/handover-package/report")
def api_download_handover_report(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
):
    """Biên bản bàn giao (G3) của lần đóng gói xong gần nhất."""
    return FileResponse(
        report_path(project_id),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"Bien_ban_ban_giao_du_an_{project_id}.docx",
    )


@router.post("/{project_id}/ocr-scan")
def api_start_project_ocr_scan(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Quét OCR trước mọi bộ hồ sơ chưa giao của dự án (DEMO-OCR); chạy nền, không tạo bản nhập."""
    from server.database import SessionLocal

    return {"status": "ok", "data": start_scan(db, project_id=project_id, current_user=current_user,
                                               session_factory=SessionLocal)}


@router.get("/{project_id}/ocr-scan")
def api_get_project_ocr_scan(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
):
    return {"status": "ok", "data": read_scan(project_id)}


@router.get("/{project_id}/ocr-scan/suggestions")
def api_get_my_ocr_scan_suggestions(
    project_id: int,
    current_user: dict = Depends(get_project_input_member),
    db: Session = Depends(get_db),
):
    """Người nhập: gợi ý đã quét sẵn cho các PDF mình đang giữ, chưa nhập."""
    return {"status": "ok", "data": suggestions_for_user(db, project_id=project_id, user_id=current_user["id"])}


@router.delete("/{project_id}/ocr-scan")
def api_stop_project_ocr_scan(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
):
    return {"status": "ok", "data": stop_scan(project_id)}


@router.get("/{project_id}/submission-folders")
def api_list_project_submission_folders(
    project_id: int,
    view: Literal["review", "completed"],
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": list_project_submission_folders(
            db,
            project_id=project_id,
            view=view,
        ),
    }


@router.get("/{project_id}/submissions")
def api_list_project_submissions(
    project_id: int,
    view: Literal["review", "completed"],
    folder_path: str | None = None,
    page: int = 1,
    page_size: int = 20,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": get_project_submissions(
            db,
            project_id=project_id,
            view=view,
            folder_path=folder_path,
            page=page,
            page_size=page_size,
        ),
    }


@router.post("/{project_id}/export-jobs", status_code=202)
def api_start_project_export_job(
    project_id: int,
    include_pending_review: bool = False,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    enforce_heavy_api_rate_limit("project-export", current_user["id"], cost=30)
    project = get_project_or_404(db, project_id)
    snapshot_path = resolve_project_template_path(project)
    try:
        job = start_export_job(
            template_id=project.template_id,
            extension=snapshot_path.suffix.casefold(),
            include_pending_review=include_pending_review,
            folder_path=None,
            start_date=None,
            end_date=None,
            requested_by_user_id=current_user["id"],
            project_id=project.id,
        )
    except ExportJobBusyError as exc:
        detail = "Một tác vụ xuất khác đang chạy. Vui lòng chờ tác vụ hiện tại hoàn tất."
        if exc.job_id:
            detail += f" Mã tác vụ: {exc.job_id}"
        raise HTTPException(status_code=409, detail=detail) from exc
    return {"status": "ok", "job": public_export_job(job)}


@router.get("/{project_id}/workspace")
def api_get_project_workspace(
    project_id: int,
    current_user: dict = Depends(get_project_input_member),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": get_project_workspace(
            db,
            project_id=project_id,
            current_user=current_user,
        ),
    }


@router.put("/{project_id}/members")
def api_update_project_members(
    project_id: int,
    request: ProjectMembersUpdateRequest,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": update_project_members(
            db,
            project_id=project_id,
            input_user_ids=request.input_user_ids,
            reviewer_user_ids=request.reviewer_user_ids,
            changed_by_user_id=current_user["id"],
        ),
    }


class ProjectPolicyRequest(BaseModel):
    """Every project setting; null or empty = follow QC-01 (FR-PRJ-03).

    Values stay loosely typed so the service reports range and format errors
    in Vietnamese, field by field.
    """

    model_config = ConfigDict(extra="forbid")

    error_threshold_percent: Any = None
    box_deadline_days: Any = None
    organ_code: Any = None
    file_notation: Any = None
    fonds_code: Any = None
    fonds_name: Any = None
    catalog_number: Any = None
    default_year: Any = None
    ocr_read_mode: Any = None


@router.get("/{project_id}/policy")
def api_get_project_policy(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {"status": "ok", "data": get_project_policy(db, project_id=project_id)}


@router.put("/{project_id}/policy")
def api_update_project_policy(
    project_id: int,
    request: ProjectPolicyRequest,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": update_project_policy(
            db,
            project_id=project_id,
            values=request.model_dump(),
            actor_user_id=current_user["id"],
        ),
    }


@router.get("/{project_id}/assets")
def api_list_project_assets(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {"status": "ok", "data": list_project_assets(db, project_id=project_id)}


@router.delete("/{project_id}/assets/{asset_id}")
def api_delete_project_asset(
    project_id: int,
    asset_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    ensure_project_editable(db, project_id)
    return {
        "status": "ok",
        "data": hard_delete_project_pdf(
            db,
            project_id=project_id,
            asset_id=asset_id,
            deleted_by_user_id=current_user["id"],
        ),
    }

