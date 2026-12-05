"""Arrangement catalogue (mục lục chỉnh lý) import: preview, then apply.

FR-ARR-01, QC-16. A box is (năm, hộp): numbering restarts every year, so the
file's Năm column and the year folder above each box folder pick the box.
A file only touches the boxes it lists. Inside such a box, rows missing from
the file are deleted while the box has no PDF yet, and kept with a
warning flag once it has. Any error in the file blocks the whole import.

Rows imported before the Năm column have no year; a box number listed in the
new file takes them over in the earliest year the file gives that number.
"""

import hashlib
import json
from datetime import timezone

from fastapi import HTTPException

from server.models import ArrangementDossier, ArrangementImport, ProjectCase
from server.repositories.arrangement_repository import ArrangementRepository
from server.services import account_policy_service
from server.services.arrangement_catalog_parser import (
    DOSSIER_COLUMN_LABEL,
    DOSSIER_FIELDS,
    MAINTENANCE_CODES,
    MAX_REPORTED_ERRORS,
    PLACEHOLDER_BOX_KEY_PREFIX,
    YEAR_NUMBERING_HINT,
    box_identity_of_case_key,
    catalog_case_level_problem,
    catalog_structure_problems,
    is_placeholder_box_key,
    parse_catalog_workbook,
    placeholder_box_key,
    placeholder_box_name,
)

PREVIEW_LIST_LIMIT = 200


def _project_or_404(repository, project_id, *, lock=False):
    project = repository.lock_project(project_id) if lock else repository.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    return project


def _box_label(year, number):
    return f"Hộp {number} năm {year}" if year is not None else f"Hộp {number}"


def _box_cases(repository, project):
    """Map (year, box) -> project case (box folder or box awaiting its PDFs)."""
    by_box, problems = {}, []
    for case_row in repository.cases(project.id):
        identity = box_identity_of_case_key(case_row.case_key)
        if identity is None:
            continue
        if identity in by_box:
            problems.append(
                f"{_box_label(*identity)} xuất hiện ở nhiều thư mục: "
                f"{by_box[identity].case_key}, {case_row.case_key}."
            )
            continue
        by_box[identity] = case_row
    return by_box, problems


def _dossier_label(item):
    return f"{item.dossier_number}{item.dossier_suffix}"


def _year_numbering_errors(repository, project, rows, plan):
    """Số hồ sơ đánh liên tục trong năm (QC-16): không trùng số với hồ sơ đã nhập ở hộp khác cùng năm.

    File chỉ thay các hộp nó liệt kê; hồ sơ của hộp khác (và hồ sơ được giữ vì hộp đã có PDF) vẫn còn
    sau lần nhập này. Mã hồ sơ QC-03 không có số hộp, nên trùng số là trùng mã khi đóng gói.
    Năm của hồ sơ cũ theo mã hồ sơ: năm của hộp, chưa có năm thì năm bắt đầu (code_year).
    """
    replaced = {current.id for current, _row in plan["updated"] + plan["unchanged"]}
    replaced.update(current.id for current in plan["removed"])
    taken = {}
    for item_id, box_year, start_year, box_number, number, suffix in repository.dossier_numbers(project.id):
        if item_id in replaced:
            continue
        year = box_year if box_year is not None else start_year
        taken.setdefault((year, number, suffix or ""), set()).add(box_number)
    errors = []
    for row in rows:
        others = sorted(taken.get(row.year_key, set()) - {row.box_number})
        if not others:
            continue
        box_number = others[0]
        errors.append({
            "row": row.row,
            "column": DOSSIER_COLUMN_LABEL,
            "message": (
                f"Hồ sơ số {row.dossier_label} năm {row.box_year} đã có ở Hộp số {box_number} "
                f"(nhập lần trước). {YEAR_NUMBERING_HINT}"
            ),
        })
    return errors


def _plan(repository, project, parsed):
    """Changes the file would make, with a token pinning the current state."""
    file_errors = list(parsed.file_errors)
    level_problem = catalog_case_level_problem(project.case_level)
    if level_problem:
        file_errors.append(level_problem)
    else:
        asset_paths = repository.active_asset_paths(project.id)
        if asset_paths:
            file_errors.extend(catalog_structure_problems(asset_paths, case_level=project.case_level))
    box_cases, case_problems = _box_cases(repository, project)
    file_errors.extend(problem for problem in case_problems if problem not in file_errors)
    if file_errors or parsed.errors:
        return file_errors, None

    rows_by_box = {}
    for row in parsed.rows:
        rows_by_box.setdefault(row.box, []).append(row)
    # A box number from before the Năm column goes to its earliest year in the file.
    legacy_year = {}
    for year, number in sorted(rows_by_box):
        legacy_year.setdefault(number, year)

    existing, leftovers = {}, []
    candidates = repository.dossiers_for_boxes(project.id, legacy_year)
    for item in sorted(candidates, key=lambda item: (item.box_year is None, item.id)):
        year = item.box_year if item.box_year is not None else legacy_year[item.box_number]
        if (year, item.box_number) not in rows_by_box:
            continue  # same box number, another year that the file does not list
        key = (year, item.box_number, item.dossier_number, item.dossier_suffix)
        if key in existing:
            leftovers.append(item)  # an old row without year next to the same row with year
            continue
        existing[key] = item
    started = repository.case_ids_with_pdfs(project.id)
    file_keys = {row.key for row in parsed.rows}

    plan = {"added": [], "updated": [], "unchanged": [], "removed": [], "kept": []}
    for row in parsed.rows:
        current = existing.get(row.key)
        if current is None:
            plan["added"].append(row)
        elif current.box_year != row.box_year or any(
            getattr(current, name) != row.values[name] for name in DOSSIER_FIELDS
        ):
            plan["updated"].append((current, row))
        else:
            plan["unchanged"].append((current, row))
    for key, current in sorted(existing.items()):
        if key in file_keys:
            continue
        plan["kept" if current.case_id in started else "removed"].append(current)
    for current in leftovers:
        plan["kept" if current.case_id in started else "removed"].append(current)

    numbering_errors = _year_numbering_errors(repository, project, parsed.rows, plan)
    if numbering_errors:
        # Lỗi theo dòng như các lỗi khác của file: Xem trước hiện ra, không ghi gì.
        parsed.errors.extend(numbering_errors)
        parsed.errors.sort(key=lambda error: error["row"])
        return file_errors, None

    # Boxes awaiting their PDFs from before the Năm column take the year now.
    adopted = {}
    for box in sorted(rows_by_box):
        year, number = box
        legacy = box_cases.get((None, number))
        if box in box_cases or legacy is None or legacy_year[number] != year:
            continue
        if is_placeholder_box_key(legacy.case_key):
            adopted[box] = legacy
    plan["box_cases"] = box_cases
    plan["adopted"] = adopted
    plan["new_boxes"] = sorted(
        box for box in rows_by_box if box not in box_cases and box not in adopted
    )

    def case_of(box):
        case_row = box_cases.get(box) or adopted.get(box)
        return case_row.id if case_row else None

    fingerprint = {
        "file": parsed.file_sha256,
        "boxes": {f"{year}/{number}": case_of((year, number)) for year, number in sorted(rows_by_box)},
        "existing": sorted(
            [item.id, item.box_year, item.updated_at.isoformat() if item.updated_at else "",
             item.missing_from_import_id]
            for item in list(existing.values()) + leftovers
        ),
        "started": sorted(
            case_id for case_id in (case_of(box) for box in rows_by_box) if case_id in started
        ),
    }
    plan["token"] = hashlib.sha256(
        json.dumps(fingerprint, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return file_errors, plan


def _listed(items):
    return [
        {"year": item.box_year, "box": item.box_number, "dossier": _dossier_label(item), "title": item.title}
        for item in items[:PREVIEW_LIST_LIMIT]
    ]


def _summary(plan):
    return {
        "added": len(plan["added"]),
        "updated": len(plan["updated"]),
        "unchanged": len(plan["unchanged"]),
        "removed": len(plan["removed"]),
        "kept": len(plan["kept"]),
        "new_boxes": len(plan["new_boxes"]),
    }


def preview_catalog(db, *, project_id, file_name, content, today=None):
    repository = ArrangementRepository(db)
    project = _project_or_404(repository, project_id)
    parsed = parse_catalog_workbook(content, today=today or account_policy_service.vietnam_today())
    file_errors, plan = _plan(repository, project, parsed)
    return {
        "file_name": file_name,
        "file_sha256": parsed.file_sha256,
        "row_count": parsed.data_rows,
        "box_count": len(parsed.boxes),
        "file_errors": file_errors,
        "errors": parsed.errors[:MAX_REPORTED_ERRORS],
        "error_count": len(parsed.errors),
        "summary": _summary(plan) if plan else None,
        "removed": _listed(plan["removed"]) if plan else [],
        "kept": _listed(plan["kept"]) if plan else [],
        "plan_token": plan["token"] if plan else None,
        "can_import": plan is not None,
    }


def import_catalog(db, *, project_id, file_name, content, plan_token, actor_user_id, today=None):
    repository = ArrangementRepository(db)
    project = _project_or_404(repository, project_id, lock=True)
    parsed = parse_catalog_workbook(content, today=today or account_policy_service.vietnam_today())
    _file_errors, plan = _plan(repository, project, parsed)
    if plan is None:
        raise HTTPException(
            status_code=400,
            detail="File mục lục còn lỗi; hãy bấm Xem trước, sửa file rồi ghi lại.",
        )
    if plan["token"] != plan_token:
        raise HTTPException(
            status_code=409,
            detail="Mục lục hoặc file đã thay đổi kể từ lúc xem trước. Hãy bấm Xem trước lại.",
        )

    summary = _summary(plan)
    entry = repository.add_import(ArrangementImport(
        project_id=project.id,
        file_name=str(file_name or "muc_luc.xlsx")[:255],
        file_sha256=parsed.file_sha256,
        row_count=len(parsed.rows),
        added=summary["added"],
        updated=summary["updated"],
        unchanged=summary["unchanged"],
        removed=summary["removed"],
        kept=summary["kept"],
        imported_by_user_id=actor_user_id,
    ))
    box_cases = plan["box_cases"]
    for (year, number), case_row in plan["adopted"].items():
        case_row.case_key = placeholder_box_key(year, number)
        case_row.display_name = placeholder_box_name(year, number)
        box_cases[(year, number)] = case_row
    for year, number in plan["new_boxes"]:
        box_cases[(year, number)] = repository.add_case(ProjectCase(
            project_id=project.id,
            case_key=placeholder_box_key(year, number),
            display_name=placeholder_box_name(year, number),
        ))
    for row in plan["added"]:
        repository.add(ArrangementDossier(
            project_id=project.id,
            case_id=box_cases[row.box].id,
            box_year=row.box_year,
            box_number=row.box_number,
            dossier_number=row.dossier_number,
            dossier_suffix=row.dossier_suffix,
            source_row=row.row,
            import_id=entry.id,
            **row.values,
        ))
    for current, row in plan["updated"] + plan["unchanged"]:
        for name in DOSSIER_FIELDS:
            setattr(current, name, row.values[name])
        current.box_year = row.box_year
        current.case_id = box_cases[row.box].id
        current.source_row = row.row
        current.import_id = entry.id
        current.missing_from_import_id = None
    for current in plan["removed"]:
        repository.delete(current)
    for current in plan["kept"]:
        current.missing_from_import_id = entry.id
    db.commit()
    return {"import_id": entry.id, "summary": summary}


def _utc(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def get_catalog(db, *, project_id):
    repository = ArrangementRepository(db)
    project = _project_or_404(repository, project_id)
    cases = {case_row.id: case_row for case_row in repository.cases(project.id)}
    with_pdfs = repository.case_ids_with_pdfs(project.id)
    boxes = []
    for year, number, case_id, count, bad, missing in repository.box_summaries(project.id):
        case_row = cases.get(case_id)
        awaiting = case_row is None or is_placeholder_box_key(case_row.case_key)
        boxes.append({
            "box_year": year,
            "box_number": number,
            "case_id": case_id,
            "folder": None if awaiting else case_row.case_key,
            "awaiting_pdf": awaiting,
            "has_pdf": case_id in with_pdfs,
            "dossier_count": int(count or 0),
            "bad_paper_dossiers": int(bad or 0),
            "bad_paper_proposed": bool(bad),
            "missing_count": int(missing or 0),
        })
    # Năm rồi Hộp; hộp cũ chưa có năm đứng đầu để Admin thấy và nhập lại mục lục có cột Năm.
    boxes.sort(key=lambda box: (box["box_year"] is not None, box["box_year"] or 0, box["box_number"]))
    return {
        "boxes": boxes,
        "dossier_total": sum(box["dossier_count"] for box in boxes),
        "imports": [
            {
                "created_at": _utc(entry.created_at),
                "file_name": entry.file_name,
                "imported_by": username,
                "row_count": entry.row_count,
                "added": entry.added,
                "updated": entry.updated,
                "unchanged": entry.unchanged,
                "removed": entry.removed,
                "kept": entry.kept,
            }
            for entry, username in repository.recent_imports(project.id)
        ],
        "maintenance_codes": MAINTENANCE_CODES,
    }


def get_box_dossiers(db, *, project_id, box_year, box_number):
    repository = ArrangementRepository(db)
    _project_or_404(repository, project_id)
    return [
        {
            "dossier": _dossier_label(item),
            "fonds_code": item.fonds_code,
            "catalog_number": item.catalog_number,
            "file_notation": item.file_notation,
            "title": item.title,
            "start_date": item.start_date,
            "end_date": item.end_date,
            "maintenance_code": item.maintenance_code,
            "sheet_count": item.sheet_count,
            "term": item.term,
            "bad_paper": item.bad_paper,
            "note": item.note,
            "source_row": item.source_row,
            "missing_from_last_import": item.missing_from_import_id is not None,
        }
        for item in repository.box_dossiers(project_id, box_year, box_number)
    ]


# --- Upload integration: box folders follow the catalogue (QC-16) ---


def require_catalog_upload_structure(db, project, relative_paths):
    """Refuse uploads that would attach PDFs at the wrong folder level."""
    repository = ArrangementRepository(db)
    if not repository.has_catalog(project.id):
        return
    existing = {}
    for case_row in repository.cases(project.id):
        identity = box_identity_of_case_key(case_row.case_key)
        if identity is not None and not is_placeholder_box_key(case_row.case_key):
            existing.setdefault(identity, case_row.case_key)
    problems = catalog_structure_problems(
        relative_paths,
        case_level=project.case_level,
        existing_box_keys=existing,
    )
    if problems:
        raise HTTPException(
            status_code=409,
            detail=(
                "Không nhận lần tải này vì cấu trúc thư mục không khớp mục lục chỉnh lý (QC-16):\n"
                + "\n".join(problems)
            ),
        )


def adopt_box_awaiting_pdf(db, project, grouping):
    """Give the uploaded box folder (<Năm>/<Hộp>) to the catalogue box with the same year and number.

    A box imported before the Năm column (no year) is taken by the first year folder that
    uploads its number, and its rows get that year.
    """
    identity = box_identity_of_case_key(grouping["case_key"])
    if identity is None or identity[0] is None:
        return None
    year, number = identity
    repository = ArrangementRepository(db)
    case_row = repository.find_case_by_key(project.id, placeholder_box_key(year, number))
    if case_row is None:
        case_row = repository.find_case_by_key(project.id, f"{PLACEHOLDER_BOX_KEY_PREFIX}{number}")
        if case_row is None:
            return None
        for item in repository.legacy_case_dossiers(case_row.id):
            item.box_year = year
    case_row.case_key = grouping["case_key"]
    case_row.display_name = grouping["case_name"]
    db.flush()
    return case_row
