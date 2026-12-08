from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from server.database import get_db
from server.routers.auth import get_admin_user, get_current_user
from server.services import workflow_service

router = APIRouter(prefix="/api/projects/{project_id}/workflow", tags=["workflow"])
catalog_router = APIRouter(prefix="/api/workflow", tags=["workflow"])


class WorkflowConfigRequest(BaseModel):
    enabled_stages: list[str]


class TransitionRequest(BaseModel):
    action: Literal["start", "complete", "reopen"]
    reason: str | None = None


@catalog_router.get("/stages")
def api_stage_catalog(current_user: dict = Depends(get_current_user)):
    return {"status": "ok", "data": workflow_service.stage_catalog()}


@catalog_router.get("/my-projects")
def api_get_my_projects(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": workflow_service.get_my_projects(db, current_user),
    }


@router.get("")
def api_get_workflow(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": workflow_service.get_workflow_config(db, project_id=project_id),
    }


@router.put("")
def api_configure_workflow(
    project_id: int,
    request: WorkflowConfigRequest,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": workflow_service.configure_workflow(
            db,
            project_id=project_id,
            enabled_stage_keys=request.enabled_stages,
            actor_user_id=current_user["id"],
        ),
    }


@router.get("/overview")
def api_workflow_overview(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": workflow_service.get_overview(db, project_id=project_id),
    }


@router.get("/cases")
def api_workflow_cases(
    project_id: int,
    stage_key: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 50,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": workflow_service.list_cases(
            db,
            project_id=project_id,
            stage_key=stage_key,
            status=status,
            page=page,
            page_size=page_size,
        ),
    }


@router.get("/my-work")
def api_workflow_my_work(
    project_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": workflow_service.list_my_work(db, project_id=project_id, user=current_user),
    }


@router.get("/cases/{case_id}/events")
def api_workflow_case_events(
    project_id: int,
    case_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": workflow_service.list_case_events(
            db, project_id=project_id, case_id=case_id
        ),
    }


@router.get("/stages")
def api_workflow_project_stages(
    project_id: int,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """XH8 (D5): Chuẩn hóa, Bàn giao theo cả dự án."""
    return {"status": "ok", "data": workflow_service.get_project_stages(db, project_id=project_id)}


@router.post("/stages/{stage_key}/transition")
def api_workflow_project_transition(
    project_id: int,
    stage_key: str,
    request: TransitionRequest,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """XH8 (D5): Admin bắt đầu / hoàn tất / mở lại Chuẩn hóa, Bàn giao của cả dự án."""
    return {
        "status": "ok",
        "data": workflow_service.transition_project_stage(
            db, project_id=project_id, stage_key=stage_key, action=request.action, actor=current_user,
            reason=request.reason,
        ),
    }


@router.post("/cases/{case_id}/stages/{stage_key}/transition")
def api_workflow_transition(
    project_id: int,
    case_id: int,
    stage_key: str,
    request: TransitionRequest,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": workflow_service.transition_case_stage(
            db,
            project_id=project_id,
            case_id=case_id,
            stage_key=stage_key,
            action=request.action,
            actor=current_user,
            reason=request.reason,
        ),
    }


from server.services import entry_qc_service


class DossierEntryQcRequest(BaseModel):
    case_id: int
    folder_key: str = Field(..., min_length=1, max_length=1024)


# XH5: Check nhập liệu theo bộ hồ sơ (khóa bộ có dấu "/" nên đi qua tham số truy vấn / thân yêu cầu).
@router.get("/dossiers/entry-qc")
def api_get_dossier_entry_qc(
    project_id: int,
    case_id: int,
    folder_key: str,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": entry_qc_service.get_dossier_entry_qc(
            db, project_id=project_id, case_id=case_id, folder_key=folder_key, actor=current_user),
    }


@router.post("/dossiers/entry-qc/finalize")
def api_finalize_dossier_entry_qc(
    project_id: int,
    request: DossierEntryQcRequest,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {
        "status": "ok",
        "data": entry_qc_service.finalize_dossier_entry_qc(
            db, project_id=project_id, case_id=request.case_id, folder_key=request.folder_key, actor=current_user),
    }


@router.post("/dossiers/entry-qc/acknowledge")
def api_acknowledge_dossier_entry_qc(
    project_id: int,
    request: DossierEntryQcRequest,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """XH6, XC1: người nhập xác nhận cả bộ hồ sơ đã chốt Check nhập (không đạt, hoặc đạt còn file chờ xác nhận)."""
    return {
        "status": "ok",
        "data": entry_qc_service.acknowledge_dossier_entry_qc(
            db, project_id=project_id, case_id=request.case_id, folder_key=request.folder_key, actor=current_user),
    }


class DossierReopenRequest(DossierEntryQcRequest):
    reason: str = Field(..., max_length=2000)


@router.post("/dossiers/entry-qc/reopen")
def api_reopen_dossier_entry_qc(
    project_id: int,
    request: DossierReopenRequest,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """XH6b (D11): Admin mở lại bộ đã chốt Check nhập (bắt buộc lý do); bộ phải chốt lại."""
    return {
        "status": "ok",
        "data": entry_qc_service.reopen_dossier_entry_qc(
            db, project_id=project_id, case_id=request.case_id, folder_key=request.folder_key,
            reason=request.reason, actor=current_user),
    }
