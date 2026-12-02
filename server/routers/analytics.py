from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from server.database import get_db
from server.routers.auth import get_admin_user
from server.services import analytics_service

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/dashboard")
def api_analytics_dashboard(
    start: str | None = None,
    end: str | None = None,
    project_id: int | None = None,
    current_user: dict = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Dashboard thống kê tiến độ và sản lượng; start/end là ngày theo giờ Việt Nam (YYYY-MM-DD)."""
    return {
        "status": "ok",
        "data": analytics_service.get_dashboard(db, start=start, end=end, project_id=project_id),
    }
