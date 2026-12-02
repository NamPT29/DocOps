"""Dashboard thống kê tiến độ và sản lượng (nhân viên, dự án).

Giờ trong CSDL là UTC không kèm múi giờ; khoảng ngày và số liệu theo ngày tính theo giờ Việt Nam (UTC+7),
cùng quy ước với trang Tổng quan. Chỉ đọc dữ liệu, không ghi gì.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import HTTPException

from server.database import get_utc_now
from server.repositories.analytics_repository import AnalyticsRepository
from server.services import workflow_service
from server.services.project_policy_service import get_effective_policy

VN_OFFSET = timedelta(hours=7)
MAX_RANGE_DAYS = 366
STAGE_STATUSES = ("done", "in_progress", "pending", "rejected")


def _parse_day(value, field):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{field} phải có dạng YYYY-MM-DD.") from None


def _vn_day(moment):
    return (moment + VN_OFFSET).date() if moment else None


def _rate(errors, total):
    return round(errors * 100 / total, 2) if total else None


def resolve_range(start, end, today=None):
    """Khoảng ngày [start, end] theo giờ Việt Nam; mặc định 30 ngày gần nhất."""
    today = today or _vn_day(get_utc_now())
    end_day = _parse_day(end, "Ngày kết thúc") if end else today
    start_day = _parse_day(start, "Ngày bắt đầu") if start else end_day - timedelta(days=29)
    if start_day > end_day:
        raise HTTPException(status_code=400, detail="Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
    if (end_day - start_day).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status_code=400, detail=f"Khoảng thống kê tối đa {MAX_RANGE_DAYS} ngày.")
    return start_day, end_day


def _display_name(user):
    return (user.full_name or user.username) if user else "—"


def get_dashboard(db, *, start=None, end=None, project_id=None, now=None):
    repository = AnalyticsRepository(db)
    now = now or get_utc_now()
    start_day, end_day = resolve_range(start, end, today=_vn_day(now))
    in_range = lambda moment: moment is not None and start_day <= _vn_day(moment) <= end_day  # noqa: E731

    all_projects = repository.projects()
    projects = [row for row in all_projects if project_id is None or row.id == project_id]
    if project_id is not None and not projects:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    project_ids = [row.id for row in projects]
    users = {row.id: row for row in repository.users()}

    assets = repository.active_asset_counts(project_ids)
    submissions = repository.submissions(project_ids)
    assessments = repository.assessments(project_ids)
    packages = repository.scan_packages(project_ids)
    assignments = repository.open_input_assignments(project_ids)

    # --- Theo ngày -------------------------------------------------------------------------
    days = [start_day + timedelta(days=offset) for offset in range((end_day - start_day).days + 1)]
    daily = {day: {"date": day.isoformat(), "entered": 0, "reviewed": 0, "scan_pages": 0} for day in days}
    for row in submissions:
        if in_range(row.created_at):
            daily[_vn_day(row.created_at)]["entered"] += 1
    for row in assessments:
        if in_range(row.assessed_at):
            daily[_vn_day(row.assessed_at)]["reviewed"] += 1
    for row in packages:
        if in_range(row.created_at):
            daily[_vn_day(row.created_at)]["scan_pages"] += int(row.total_a4_equivalent or row.total_pages or 0)

    # --- Tiến độ quy trình theo dự án (dùng lại bảng trạng thái của trang Quy trình) --------
    stage_totals = {}
    project_rows = []
    overdue_cases = set()
    entry_done_cases = set()
    boxes_total = boxes_completed = 0
    for project in projects:
        overview = workflow_service.get_overview(db, project_id=project.id)
        enabled, cases, matrix = workflow_service.case_status_matrix(db, project_id=project.id)
        for case in cases:
            if matrix.get(case.id, {}).get("data_entry", {}).get("status") == "done":
                entry_done_cases.add(case.id)
        boxes_total += overview["cases_total"]
        boxes_completed += overview["completed_cases"]
        for stage in overview["stages"]:
            if not stage["enabled"]:
                continue
            total = stage_totals.setdefault(stage["key"], {
                "key": stage["key"], "label": stage["label"],
                "counts": {status: 0 for status in STAGE_STATUSES}, "backlog": 0,
            })
            for status in STAGE_STATUSES:
                total["counts"][status] += stage["counts"].get(status, 0)
            total["backlog"] += stage["backlog"]
        bottleneck = next((s["label"] for s in overview["stages"] if s["key"] == overview["bottleneck"]), None)
        project_subs = [row for row in submissions if row.project_id == project.id]
        project_assessed = [row for row in assessments if row.project_id == project.id]
        pdf_total = int(assets.get(project.id, 0))
        entered = len({row.id for row in project_subs})
        completed = sum(1 for row in project_subs if row.status == "completed")
        visible = sum(int(row.visible_field_count or 0) for row in project_assessed)
        changed = sum(int(row.changed_field_count or 0) for row in project_assessed)
        threshold = float(get_effective_policy(db, project_id=project.id)["error_threshold_percent"])
        project_rows.append({
            "id": project.id,
            "name": project.name,
            "handed_over": project.handover_locked_at is not None,
            "boxes_total": overview["cases_total"],
            "boxes_completed": overview["completed_cases"],
            "pdf_total": pdf_total,
            "entered": entered,
            "completed": completed,
            "entered_percent": _rate(entered, pdf_total),
            "completed_percent": _rate(completed, pdf_total),
            "error_rate_percent": _rate(changed, visible),
            "error_threshold_percent": threshold,
            "bottleneck": bottleneck,
        })

    for row in assignments:
        if row.due_at is not None and row.due_at < now and row.case_id not in entry_done_cases:
            overdue_cases.add(row.case_id)

    # --- Nhân viên ------------------------------------------------------------------------
    staff = defaultdict(lambda: {
        "entered": 0, "reviewed": 0, "assessed_entries": 0, "error_entries": 0,
        "fields_visible": 0, "fields_changed": 0, "scan_boxes": set(), "scan_pages": 0,
        "active_days": set(), "open_boxes": 0, "overdue_boxes": 0,
    })
    for row in submissions:
        if row.created_by_user_id is not None and in_range(row.created_at):
            item = staff[row.created_by_user_id]
            item["entered"] += 1
            item["active_days"].add(_vn_day(row.created_at))
    for row in assessments:
        if not in_range(row.assessed_at):
            continue
        if row.reviewer_user_id is not None:
            reviewer = staff[row.reviewer_user_id]
            reviewer["reviewed"] += 1
            reviewer["active_days"].add(_vn_day(row.assessed_at))
        if row.input_user_id is not None:
            author = staff[row.input_user_id]
            author["assessed_entries"] += 1
            author["error_entries"] += 1 if row.is_error_report else 0
            author["fields_visible"] += int(row.visible_field_count or 0)
            author["fields_changed"] += int(row.changed_field_count or 0)
    for row in packages:
        worker = row.scanned_by_user_id or row.submitted_by_user_id
        if worker is not None and in_range(row.created_at):
            item = staff[worker]
            item["scan_boxes"].add(row.case_id)
            item["scan_pages"] += int(row.total_a4_equivalent or row.total_pages or 0)
            item["active_days"].add(_vn_day(row.created_at))
    for row in assignments:
        item = staff[row.user_id]
        item["open_boxes"] += 1
        if row.case_id in overdue_cases:
            item["overdue_boxes"] += 1

    staff_rows = []
    for user_id, item in staff.items():
        user = users.get(user_id)
        active = len(item["active_days"])
        staff_rows.append({
            "user_id": user_id,
            "name": _display_name(user),
            "username": user.username if user else None,
            "account_type": user.account_type if user else None,
            "entered": item["entered"],
            "reviewed": item["reviewed"],
            "scan_boxes": len(item["scan_boxes"]),
            "scan_pages": item["scan_pages"],
            "assessed_entries": item["assessed_entries"],
            "error_entries": item["error_entries"],
            "error_rate_percent": _rate(item["fields_changed"], item["fields_visible"]),
            "active_days": active,
            "entered_per_day": round(item["entered"] / active, 1) if active else 0,
            "open_boxes": item["open_boxes"],
            "overdue_boxes": item["overdue_boxes"],
        })
    staff_rows.sort(key=lambda row: (-row["entered"], -row["reviewed"], -row["scan_pages"], row["name"]))

    # --- Chỉ số chính ---------------------------------------------------------------------
    pdf_total = sum(int(value) for value in assets.values())
    entered_total = len({row.id for row in submissions})
    assessed_in_range = [row for row in assessments if in_range(row.assessed_at)]
    visible = sum(int(row.visible_field_count or 0) for row in assessed_in_range)
    changed = sum(int(row.changed_field_count or 0) for row in assessed_in_range)
    thresholds = [row["error_threshold_percent"] for row in project_rows]
    kpi = {
        "pdf_total": pdf_total,
        "entered_total": entered_total,
        "entered_percent": _rate(entered_total, pdf_total),
        "completed_total": sum(1 for row in submissions if row.status == "completed"),
        "boxes_total": boxes_total,
        "boxes_completed": boxes_completed,
        "entered_in_range": sum(day["entered"] for day in daily.values()),
        "reviewed_in_range": len(assessed_in_range),
        "error_rate_percent": _rate(changed, visible),
        "error_threshold_percent": min(thresholds) if thresholds else None,
        "scan_pages_in_range": sum(day["scan_pages"] for day in daily.values()),
        "pending_review": sum(1 for row in submissions if row.status == "pending_review"),
        "awaiting_input_confirmation": sum(1 for row in submissions if row.status == "pending_input_confirmation"),
        "overdue_boxes": len(overdue_cases),
        "active_staff": sum(1 for row in staff_rows if row["active_days"]),
    }

    stages = [stage_totals[key] for key in workflow_service.engine.STAGE_KEYS if key in stage_totals]
    bottleneck = max(stages, key=lambda stage: stage["backlog"], default=None)
    return {
        "range": {"start": start_day.isoformat(), "end": end_day.isoformat(), "days": len(days)},
        "project_id": project_id,
        "projects": [{"id": row.id, "name": row.name} for row in all_projects],
        "generated_at": datetime.replace(now, microsecond=0).isoformat() + "+00:00",
        "kpi": kpi,
        "daily": [daily[day] for day in days],
        "stages": stages,
        "bottleneck": bottleneck["label"] if bottleneck and bottleneck["backlog"] > 0 else None,
        "project_rows": project_rows,
        "staff": staff_rows,
    }
