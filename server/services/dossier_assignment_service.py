"""Bộ hồ sơ và phân công theo bộ hồ sơ (kế hoạch docs/plans/2026-12-07-giao-viec-theo-bo-ho-so.md).

Bộ hồ sơ (D1) = thư mục ngay dưới thư mục hộp chứa PDF; khóa ``folder_key`` = đường dẫn thư mục đó trong dự án
(``2020/003/0007``). PDF nằm thẳng trong thư mục hộp thì cả hộp là một bộ (``folder_key`` = khóa hộp).

Từ XH2, đồng bộ văn bản lấy người nhập / người kiểm của mỗi PDF từ ``dossier_assignments`` theo bộ chứa PDF;
cột ``project_cases.assigned_input_user_id`` / ``assigned_reviewer_user_id`` không còn quyết định quyền.

CẦU NỐI TẠM (người dùng chọn 07/12/2026, bỏ ở XH3 khi có giao từng bộ): "Giao hộp = giao mọi bộ". Mọi chỗ còn
giao / thu hồi / chuyển giao theo hộp gọi ``apply_box_assignment`` để ghi người đó vào mọi bộ của hộp. Hộp được
giao trước XH2 (chưa có dòng nào theo bộ) không được mang sang (D8): bộ của hộp đó "chưa giao" tới khi giao lại.
"""

import unicodedata

from server.database import get_utc_now
from server.models import DossierAssignment
from server.repositories.dossier_assignment_repository import DossierAssignmentRepository

ROLES = ("input", "reviewer")
_CASE_COLUMN = {"input": "assigned_input_user_id", "reviewer": "assigned_reviewer_user_id"}


def dossier_folder_key(relative_path, case_key) -> str:
    """Khóa bộ hồ sơ chứa PDF: khóa hộp + thư mục kế tiếp; PDF thẳng trong hộp (hoặc lệch hộp) thì là khóa hộp."""
    case_parts = [part for part in str(case_key or "").replace("\\", "/").split("/") if part]
    path = unicodedata.normalize("NFC", str(relative_path or "")).replace("\\", "/")
    folders = [part.casefold() for part in path.split("/")[:-1] if part not in ("", ".")]
    depth = len(case_parts)
    if len(folders) > depth and folders[:depth] == [part.casefold() for part in case_parts]:
        return "/".join([*case_parts, folders[depth]])
    return "/".join(case_parts)


def apply_box_assignment(db, *, case_row, role, actor_user_id, end_reason, folder_keys=None, active_rows=None):
    """Cầu nối tạm tới XH3: đưa người đang giữ hộp (theo vai trò) vào mọi bộ hồ sơ của hộp.

    Phân công đang hiệu lực khác người (hoặc hộp không còn ai) thì kết thúc với ``end_reason``; bộ chưa có thì tạo.
    Hạn của bộ nhập lấy theo phân công nhập của hộp (cùng người) nếu có. Trả số bộ được giao mới.
    """
    if role not in ROLES:
        raise ValueError(f"Vai trò không hợp lệ: {role}")
    repository = DossierAssignmentRepository(db)
    target_user_id = getattr(case_row, _CASE_COLUMN[role])
    if folder_keys is None:
        folder_keys = {
            dossier_folder_key(path, case_row.case_key)
            for path in repository.active_asset_paths(case_row.id)
        }
    now = get_utc_now()
    kept = set()
    ended = False
    if active_rows is None:
        active_rows = repository.active_for_case(case_row.id, role)
    for row in active_rows:
        if target_user_id is not None and row.user_id == target_user_id:
            kept.add(row.folder_key)
            continue
        row.ended_at = now
        row.ended_by_user_id = actor_user_id
        row.end_reason = end_reason
        ended = True
    if ended:
        # Kết thúc dòng cũ trước khi thêm dòng mới: chỉ mục duy nhất cho dòng đang hiệu lực.
        db.flush()
    if target_user_id is None:
        return 0

    due_at = deadline_days = None
    if role == "input":
        box_assignment = repository.active_case_input_assignment(case_row.id)
        if box_assignment is not None and box_assignment.user_id == target_user_id:
            due_at, deadline_days = box_assignment.due_at, box_assignment.deadline_days
    created = 0
    for folder_key in sorted(set(folder_keys) - kept):
        repository.add(DossierAssignment(
            project_id=case_row.project_id,
            case_id=case_row.id,
            folder_key=folder_key,
            role=role,
            user_id=target_user_id,
            assigned_by_user_id=actor_user_id,
            assigned_at=now,
            due_at=due_at,
            deadline_days=deadline_days,
        ))
        created += 1
    if created:
        db.flush()
    return created


def dossier_users_for_sync(db, *, project_id, cases_by_id, folder_keys_by_case):
    """{(case_id, folder_key, vai trò): user_id} đang hiệu lực, dùng cho đồng bộ văn bản (một lần đọc khi không đổi gì).

    Cầu nối tạm tới XH3: hộp đã giao theo cầu nối (mọi bộ đang giữ cùng một người, trùng người của hộp) có thêm bộ
    mới (tải thêm PDF) thì bộ mới theo người đó. Không kết thúc phân công nào; hộp chưa có dòng theo bộ (giao trước
    XH2) không được mang sang (D8).
    """
    repository = DossierAssignmentRepository(db)
    rows = repository.active_for_project(project_id)
    by_case_role = {}
    for row in rows:
        by_case_role.setdefault((row.case_id, row.role), []).append(row)
    changed = False
    for (case_id, role), case_rows in sorted(by_case_role.items()):
        case_row = cases_by_id.get(case_id)
        if case_row is None:
            continue
        box_user_id = getattr(case_row, _CASE_COLUMN[role])
        missing = folder_keys_by_case.get(case_id, set()) - {row.folder_key for row in case_rows}
        if not missing or box_user_id is None or any(row.user_id != box_user_id for row in case_rows):
            continue
        apply_box_assignment(
            db,
            case_row=case_row,
            role=role,
            actor_user_id=None,
            end_reason=None,
            folder_keys=missing,
            active_rows=case_rows,
        )
        changed = True
    if changed:
        rows = repository.active_for_project(project_id)
    return {(row.case_id, row.folder_key, row.role): row.user_id for row in rows}
