"""Thống kê theo người (trang Tổng quan) và hàng PDF của người nhập.

Các API điều phối tài liệu kiểu cũ (nhập từ thư mục máy chủ, tải lên và giao, kho tài liệu,
thu hồi, chia lại người kiểm tra) đã gỡ ở lát R1: giao diện của chúng không còn.
"""
from urllib.parse import quote

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from server.database import get_db
from server.repositories import (
    DocumentRepository,
    ReviewRepository,
    SubmissionRepository,
    UserRepository,
)
from server.routers.auth import get_admin_user, get_input_user

router = APIRouter(prefix="/api", tags=["documents"])


@router.get("/documents/stats")
def get_document_stats(current_user: dict = Depends(get_admin_user), db: Session = Depends(get_db)):
    users = [user for user in UserRepository(db).list_all() if user.role != "admin"]
    document_repository = DocumentRepository(db)
    document_counts = document_repository.user_document_counts()
    reservation_counts = document_repository.reviewer_reservation_counts()
    active_review_counts = ReviewRepository(db).active_review_counts()
    # Submission counts grouped by user and status
    submission_counts = SubmissionRepository(db).user_submission_status_counts()

    stats = []
    for u in users:
        counts = document_counts.get(u.id, {})
        pending = counts.get("pending", 0)
        completed = counts.get("completed", 0)
        review_reservations = reservation_counts.get(u.id, 0)
        active_reviews = active_review_counts.get(u.id, 0)
        sub_counts = submission_counts.get(u.id, {})
        
        stats.append({
            "user_id": u.id,
            "username": u.username,
            "pending": pending,
            "completed": completed,
            "review_pending": review_reservations + active_reviews,
            "submissions_draft": sub_counts.get("draft", 0),
            "submissions_pending_review": sub_counts.get("pending_review", 0),
            "submissions_completed": sub_counts.get("completed", 0),
            "submissions_total": sum(sub_counts.values()),
        })
        
    return {
        "status": "ok", 
        "user_stats": stats
    }

@router.get("/documents/my-queue")
def get_my_queue(current_user: dict = Depends(get_input_user), db: Session = Depends(get_db)):
    repository = DocumentRepository(db)
    linked_pdf_uuids = repository.linked_pdf_uuids(current_user["id"])
    docs = repository.list_input_queue(current_user["id"])
    
    # Group by template
    grouped = {}
    for d, template_name, relative_path, folder_group in docs:
        tid = d.template_id or 0
        tname = template_name or "Chưa phân loại"
        
        if tid not in grouped:
            grouped[tid] = {
                "template_id": tid,
                "template_name": tname,
                "files": []
            }
            
        grouped[tid]["files"].append({
            "name": d.original_filename,
            "url": f"/api/files/{quote(d.uuid_filename, safe='')}",
            "uuid": d.uuid_filename,
            "relative_path": relative_path,
            "folder_group": folder_group,
            "entered": d.status == "completed" or d.uuid_filename in linked_pdf_uuids,
        })
        
    return {
        "status": "ok",
        "data": list(grouped.values()),
        "linked_pdf_uuids": sorted(linked_pdf_uuids),
    }
