import hashlib
import logging
import os
import secrets
import time
import uuid
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException

from server.database import get_utc_now
from server.models import (
    ProjectCase,
    ProjectDocumentAsset,
    ProjectReportUnit,
    ProjectUploadFile,
    ProjectUploadSession,
)
from server.repositories.project_upload_repository import ProjectUploadRepository
from server.services.dossier_assignment_service import release_assignments_after_pdf_update
from server.services.dossier_lock_service import ensure_upload_paths_editable
from server.services.project_pdf_removal_service import (
    dump_removal_ids,
    load_removal_ids,
    plan_folder_removal,
    remove_assets,
    removal_preview,
)
from server.services.arrangement_catalog_service import require_catalog_upload_structure
from server.services.project_workspace_service import sync_project_assets_to_documents
from server.utils.dossier_utils import dossier_folder_key
from server.services.project_manifest_service import (
    ProjectManifestError,
    derive_project_group_keys,
    prepare_project_manifest,
    select_required_project_uploads,
)


DEFAULT_CHUNK_BYTES = 1 * 1024 * 1024
MAX_CHUNK_BYTES = 16 * 1024 * 1024
DEFAULT_UPLOAD_RETENTION_HOURS = 24
_CLEANUP_RETRY_ATTEMPTS = 10
_CLEANUP_RETRY_DELAY_SECONDS = 0.05
logger = logging.getLogger(__name__)


def _configured_chunk_bytes():
    try:
        value = int(os.getenv("PROJECT_UPLOAD_CHUNK_BYTES", str(DEFAULT_CHUNK_BYTES)))
    except ValueError:
        value = DEFAULT_CHUNK_BYTES
    return max(1024 * 1024, min(value, MAX_CHUNK_BYTES))


def _configured_concurrency():
    try:
        value = int(os.getenv("PROJECT_UPLOAD_CONCURRENCY", "4"))
    except ValueError:
        value = 4
    return max(1, min(value, 8))


def _configured_fsync_policy():
    value = os.getenv("PROJECT_UPLOAD_FSYNC_POLICY", "file").strip().lower()
    return value if value in {"chunk", "file"} else "file"


def _storage_root():
    return Path(os.getenv("PDF_STORAGE_PATH", "uploads")).resolve()


def _staging_path(session, upload_file):
    filename = os.path.basename(upload_file.staging_filename or "")
    if not filename or filename != upload_file.staging_filename:
        raise HTTPException(status_code=500, detail="Tên file tạm không hợp lệ")
    return _storage_root() / ".project_uploads" / session.id / filename


def serialize_upload_session(db, session):
    files = ProjectUploadRepository(db).list_session_files(session.id)
    completed_files = sum(item.status == "uploaded" for item in files)
    failed_files = sum(item.status == "failed" for item in files)
    state = session.status
    if state not in {"completed", "cancelled"}:
        state = (
            "uploading"
            if any(item.status != "pending" or item.next_offset > 0 for item in files)
            else "created"
        )
    return {
        "id": session.id,
        "project_id": session.project_id,
        "state": state,
        "manifest_digest": session.manifest_digest,
        "total_files": session.total_files,
        "requested_files": session.requested_files,
        "completed_files": completed_files,
        "failed_files": failed_files,
        "chunk_size_bytes": _configured_chunk_bytes(),
        "concurrency": _configured_concurrency(),
        "files": [
            {
                "file_id": item.id,
                "relative_path": item.relative_path,
                "size": item.expected_size,
                "sha256": item.expected_sha256,
                "next_offset": item.next_offset,
                "state": item.status,
                "error_message": item.error_message,
            }
            for item in files
        ],
    }


def _with_removal_preview(db, session):
    """XH11: phiên chưa hoàn tất kèm tóm tắt PDF sẽ xóa (không còn trong folder gốc) để Admin đồng ý."""
    result = serialize_upload_session(db, session)
    result["removal"] = (
        removal_preview(db, session.project_id, load_removal_ids(session))
        if session.status != "completed" else None
    )
    return result


def create_or_resume_upload_session(
    db,
    *,
    project_id,
    created_by_user_id,
    client_session_key,
    raw_items,
):
    repository = ProjectUploadRepository(db)
    project = repository.lock_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    try:
        prepared = prepare_project_manifest(
            raw_items,
            case_level=project.case_level,
            report_mode=project.report_mode,
            report_level=project.report_level,
        )
    except ProjectManifestError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    require_catalog_upload_structure(
        db, project, [item["relative_path"] for item in prepared["items"]]
    )

    session_key = str(client_session_key or "").strip()
    if not session_key or len(session_key) > 100:
        raise HTTPException(status_code=400, detail="Khóa phiên tải không hợp lệ")

    existing_session = repository.find_session_by_client_key(project.id, session_key)
    if existing_session:
        if existing_session.manifest_digest != prepared["manifest_digest"]:
            raise HTTPException(
                status_code=409,
                detail="Khóa phiên đã được dùng cho một manifest khác",
            )
        if existing_session.status == "cancelled":
            for upload_file in repository.list_session_files(existing_session.id):
                upload_file.status = "pending"
                upload_file.next_offset = 0
                upload_file.error_message = None
            existing_session.status = "created"
            existing_session.completed_files = 0
            existing_session.failed_files = 0
            existing_session.expires_at = get_utc_now() + timedelta(
                hours=DEFAULT_UPLOAD_RETENTION_HOURS
            )
            db.commit()
            db.refresh(existing_session)
        return _with_removal_preview(db, existing_session)

    assets = repository.asset_identities(project.id)
    existing_assets = [
        {
            "normalized_relative_path": row[0],
            "content_sha256": row[1],
            "byte_size": row[2],
            "status": row[3],
        }
        for row in assets
    ]
    required_items = select_required_project_uploads(prepared["items"], existing_assets)
    # XH6b (D11): file mới / đổi nội dung rơi vào bộ đã chốt Check nhập thì từ chối cả lần tải.
    ensure_upload_paths_editable(
        db, project.id, [(item["relative_path"], item["case_key"]) for item in required_items]
    )
    # XH11: PDF đang dùng không còn trong folder gốc -> xóa khi hoàn tất, nếu Admin đồng ý (bộ đã chốt: chặn).
    removal_ids = plan_folder_removal(
        db, project.id, [item["normalized_relative_path"] for item in prepared["items"]]
    )

    session = ProjectUploadSession(
        id=secrets.token_hex(24),
        project_id=project.id,
        created_by_user_id=created_by_user_id,
        client_session_key=session_key,
        manifest_digest=prepared["manifest_digest"],
        status="created",
        total_files=prepared["total_files"],
        requested_files=len(required_items),
        expires_at=get_utc_now() + timedelta(hours=DEFAULT_UPLOAD_RETENTION_HOURS),
        removal_asset_ids_json=dump_removal_ids(removal_ids),
    )
    db.add(session)
    # ProjectUploadFile only stores the foreign-key value; no ORM relationship
    # links it to the pending parent object. Flush the parent first so databases
    # that enforce foreign keys never insert child rows ahead of the session.
    db.flush()
    upload_files = []
    for item in required_items:
        upload_file = ProjectUploadFile(
            session_id=session.id,
            relative_path=item["relative_path"],
            normalized_relative_path=item["normalized_relative_path"],
            expected_sha256=item["sha256"],
            expected_size=item["size"],
            client_last_modified=(
                str(item["last_modified"])
                if item.get("last_modified") is not None
                else None
            ),
        )
        upload_files.append(upload_file)

    db.add_all(upload_files)
    db.flush()
    for upload_file in upload_files:
        upload_file.staging_filename = f"{upload_file.id}-{upload_file.expected_sha256}.part"
    project.status = "in_progress" if required_items else project.status
    db.commit()
    db.refresh(session)
    return _with_removal_preview(db, session)


def get_upload_session(db, *, session_id):
    session = ProjectUploadRepository(db).get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên tải")
    return _with_removal_preview(db, session)


def _hash_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _unlink_staged_upload(path):
    for attempt in range(_CLEANUP_RETRY_ATTEMPTS):
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            if attempt + 1 < _CLEANUP_RETRY_ATTEMPTS:
                time.sleep(_CLEANUP_RETRY_DELAY_SECONDS)
                continue
            logger.warning("Không thể dọn file upload đang bị khóa: %s", path)
            return False
        except OSError as exc:
            logger.warning("Không thể dọn file upload %s: %s", path, exc)
            return False
    return False


def _latest_upload_activity(session, latest_file_activity):
    timestamps = [
        value
        for value in (session.updated_at, session.created_at, latest_file_activity)
        if value is not None
    ]
    return max(timestamps) if timestamps else None


def cleanup_stale_project_uploads(db, *, max_age_hours=DEFAULT_UPLOAD_RETENTION_HOURS):
    """Expire abandoned upload sessions and remove their recorded staging files."""
    if max_age_hours <= 0:
        raise ValueError("Thời gian lưu phiên upload phải lớn hơn 0 giờ")

    cutoff = get_utc_now() - timedelta(hours=max_age_hours)
    repository = ProjectUploadRepository(db)
    cleaned = 0
    skipped = 0
    errors = 0

    for candidate_session, latest_file_activity in repository.list_open_sessions_with_latest_file_activity():
        session = repository.lock_session(candidate_session.id)
        if not session or session.status in {"completed", "cancelled"}:
            db.rollback()
            skipped += 1
            continue
        upload_files = repository.lock_session_files(session.id)
        locked_file_activity = max(
            (item.updated_at for item in upload_files if item.updated_at is not None),
            default=latest_file_activity,
        )
        last_activity = _latest_upload_activity(session, locked_file_activity)
        if last_activity is not None and last_activity >= cutoff:
            db.rollback()
            skipped += 1
            continue

        retained = []
        for upload_file in upload_files:
            try:
                staging_path = _staging_path(session, upload_file)
            except HTTPException:
                logger.warning(
                    "Không thể xác định file tạm của phiên upload %s",
                    session.id,
                    exc_info=True,
                )
                retained.append(str(upload_file.staging_filename or "<invalid>"))
                continue
            if not _unlink_staged_upload(staging_path):
                retained.append(str(staging_path))

        if retained:
            db.rollback()
            errors += 1
            continue

        staging_directory = _storage_root() / ".project_uploads" / session.id
        try:
            staging_directory.rmdir()
        except FileNotFoundError:
            pass
        except OSError as exc:
            logger.warning(
                "Không thể dọn thư mục phiên upload %s: %s",
                session.id,
                exc,
            )
            db.rollback()
            errors += 1
            continue

        for upload_file in upload_files:
            upload_file.status = "failed"
            upload_file.next_offset = 0
            upload_file.error_message = "Phiên tải đã hết hạn do không hoạt động"
        session.status = "cancelled"
        session.completed_files = 0
        session.failed_files = len(upload_files)
        session.expires_at = get_utc_now()
        try:
            db.commit()
        except Exception:
            db.rollback()
            logger.warning(
                "Không thể cập nhật trạng thái phiên upload cũ %s",
                session.id,
                exc_info=True,
            )
            errors += 1
            continue
        cleaned += 1

    return {"cleaned": cleaned, "skipped": skipped, "errors": errors}


def _mark_upload_timing(timing_marks, name):
    if timing_marks is not None:
        timing_marks[name] = time.perf_counter()


def write_upload_chunk(
    db,
    *,
    session_id,
    file_id,
    offset,
    chunk,
    timing_marks=None,
):
    _mark_upload_timing(timing_marks, "backend_started")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise HTTPException(status_code=400, detail="Offset không hợp lệ")
    if not chunk:
        raise HTTPException(status_code=400, detail="Chunk rỗng")
    if len(chunk) > _configured_chunk_bytes():
        raise HTTPException(status_code=413, detail="Chunk vượt quá giới hạn")

    repository = ProjectUploadRepository(db)
    _mark_upload_timing(timing_marks, "file_lock_started")
    upload_file = repository.lock_session_file(session_id, file_id)
    _mark_upload_timing(timing_marks, "file_lock_acquired")
    session = repository.get_session(session_id)
    if not session or not upload_file:
        raise HTTPException(status_code=404, detail="Không tìm thấy file trong phiên tải")
    if session.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=409, detail="Phiên tải đã kết thúc")

    staging_path = _staging_path(session, upload_file)
    staging_path.parent.mkdir(parents=True, exist_ok=True)
    actual_size = staging_path.stat().st_size if staging_path.exists() else 0
    if actual_size > upload_file.next_offset:
        with staging_path.open("r+b") as output:
            output.truncate(upload_file.next_offset)
        actual_size = upload_file.next_offset
    if actual_size < upload_file.next_offset:
        upload_file.next_offset = actual_size
        _mark_upload_timing(timing_marks, "database_commit_started")
        db.commit()
        _mark_upload_timing(timing_marks, "database_committed")
        raise HTTPException(
            status_code=409,
            detail={"message": "File tạm bị thiếu dữ liệu", "next_offset": actual_size},
        )

    if offset < upload_file.next_offset:
        if offset + len(chunk) > upload_file.next_offset or not staging_path.exists():
            raise HTTPException(
                status_code=409,
                detail={"message": "Chunk chồng lấn không hợp lệ", "next_offset": upload_file.next_offset},
            )
        with staging_path.open("rb") as source:
            source.seek(offset)
            stored = source.read(len(chunk))
        if stored != chunk:
            raise HTTPException(
                status_code=409,
                detail={"message": "Nội dung chunk gửi lại không khớp", "next_offset": upload_file.next_offset},
            )
        return {
            "status": "ok",
            "file_id": upload_file.id,
            "next_offset": upload_file.next_offset,
            "state": upload_file.status,
        }
    if offset > upload_file.next_offset:
        raise HTTPException(
            status_code=409,
            detail={"message": "Chunk đến sai thứ tự", "next_offset": upload_file.next_offset},
        )
    if offset + len(chunk) > upload_file.expected_size:
        raise HTTPException(status_code=400, detail="Chunk vượt quá dung lượng khai báo")
    if offset == 0 and not chunk.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Nội dung không phải PDF")

    mode = "r+b" if staging_path.exists() else "xb"
    with staging_path.open(mode) as output:
        output.seek(offset)
        _mark_upload_timing(timing_marks, "file_write_started")
        output.write(chunk)
        _mark_upload_timing(timing_marks, "file_written")
        output.flush()
        _mark_upload_timing(timing_marks, "flush_completed")
        is_final_chunk = offset + len(chunk) == upload_file.expected_size
        if _configured_fsync_policy() == "chunk" or is_final_chunk:
            _mark_upload_timing(timing_marks, "fsync_started")
            os.fsync(output.fileno())
            _mark_upload_timing(timing_marks, "fsync_completed")

    upload_file.next_offset = offset + len(chunk)
    upload_file.status = "uploading"
    upload_file.error_message = None
    if upload_file.next_offset == upload_file.expected_size:
        _mark_upload_timing(timing_marks, "sha256_started")
        actual_sha256 = _hash_file(staging_path)
        _mark_upload_timing(timing_marks, "sha256_completed")
        if actual_sha256 != upload_file.expected_sha256:
            upload_file.status = "failed"
            upload_file.error_message = "SHA-256 không khớp"
            upload_file.next_offset = 0
            _mark_upload_timing(timing_marks, "database_commit_started")
            db.commit()
            _mark_upload_timing(timing_marks, "database_committed")
            staging_path.unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail="SHA-256 của file không khớp")
        upload_file.status = "uploaded"

    _mark_upload_timing(timing_marks, "database_update_started")
    db.flush()
    _mark_upload_timing(timing_marks, "database_commit_started")
    db.commit()
    _mark_upload_timing(timing_marks, "database_committed")
    return {
        "status": "ok",
        "file_id": upload_file.id,
        "next_offset": upload_file.next_offset,
        "state": upload_file.status,
    }


def _get_or_create_case(db, repository, project, grouping):
    case_row = repository.find_case(project.id, grouping["case_key"])
    if case_row:
        return case_row
    case_row = ProjectCase(
        project_id=project.id,
        case_key=grouping["case_key"],
        display_name=grouping["case_name"],
    )
    db.add(case_row)
    db.flush()
    return case_row


def _get_or_create_report(db, repository, project, case_row, grouping):
    report = repository.find_report(case_row.id, grouping["report_key"])
    if report:
        return report
    report = ProjectReportUnit(
        project_id=project.id,
        case_id=case_row.id,
        report_key=grouping["report_key"],
        display_name=grouping["report_name"],
    )
    db.add(report)
    db.flush()
    return report


def finalize_upload_session(db, *, session_id, confirm_removal=False):
    repository = ProjectUploadRepository(db)
    session = repository.lock_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên tải")
    if session.status == "completed":
        return serialize_upload_session(db, session)

    project = repository.lock_project(session.project_id)
    # K1: phiên mở trước khi khóa bàn giao cũng không được thêm PDF sau khi khóa.
    from server.services.handover_lock_service import ensure_project_editable
    ensure_project_editable(db, session.project_id)
    upload_files = repository.list_session_files(session.id)
    # A catalogue may have been imported after this session was opened.
    require_catalog_upload_structure(db, project, [item.relative_path for item in upload_files])
    # XH6b: bộ có thể vừa được chốt Check nhập sau khi mở phiên tải.
    ensure_upload_paths_editable(db, project.id, [
        (item.relative_path, derive_project_group_keys(
            item.relative_path, case_level=project.case_level, report_mode=project.report_mode,
            report_level=project.report_level)["case_key"])
        for item in upload_files
    ])
    removal_ids = load_removal_ids(session)
    # XH11b: chỉ đòi đồng ý khi còn PDF thật sự sẽ xóa (PDF trong danh sách có thể đã bị xóa / thay từ trước).
    pending_removal = removal_preview(db, project.id, removal_ids) if removal_ids else None
    if pending_removal and not confirm_removal:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "removal_not_confirmed",
                "message": ("Có PDF không còn trong folder gốc sẽ bị xóa khỏi dự án; cần Admin đồng ý trước. "
                            "Nếu không thấy hộp hỏi đồng ý: tải lại trang (Ctrl+F5) rồi cập nhật lại."),
                "removal": pending_removal,
            },
        )
    incomplete = [item.relative_path for item in upload_files if item.status != "uploaded"]
    if incomplete:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Chưa tải xong toàn bộ file",
                "remaining_files": len(incomplete),
            },
        )

    storage_root = _storage_root()
    storage_root.mkdir(parents=True, exist_ok=True)
    moved_files = []
    replaced_dossiers = set()
    imported_files = 0
    reused_files = 0
    try:
        for upload_file in upload_files:
            staging_path = _staging_path(session, upload_file)
            if not staging_path.is_file():
                raise HTTPException(
                    status_code=409,
                    detail=f"Không tìm thấy file tạm: {upload_file.relative_path}",
                )
            grouping = derive_project_group_keys(
                upload_file.relative_path,
                case_level=project.case_level,
                report_mode=project.report_mode,
                report_level=project.report_level,
            )
            case_row = _get_or_create_case(db, repository, project, grouping)
            report = _get_or_create_report(db, repository, project, case_row, grouping)

            exact_asset = repository.find_exact_asset(
                project.id,
                upload_file.normalized_relative_path,
                upload_file.expected_sha256,
                upload_file.expected_size,
            )
            if exact_asset:
                exact_asset.case_id = case_row.id
                exact_asset.report_unit_id = report.id
                exact_asset.status = "active"
                exact_asset.error_message = None
                staging_path.unlink(missing_ok=True)
                reused_files += 1
                continue

            if repository.mark_other_active_path_assets_replaced(
                project.id,
                upload_file.normalized_relative_path,
            ):
                # XH10: thay PDF trong bộ hồ sơ -> người nhập của bộ bị thu hồi.
                replaced_dossiers.add(
                    (case_row.id, dossier_folder_key(upload_file.relative_path, case_row.case_key)))
            storage_filename = f"project-{project.id}-{uuid.uuid4().hex}.pdf"
            destination = storage_root / storage_filename
            os.replace(staging_path, destination)
            moved_files.append((staging_path, destination))
            db.add(
                ProjectDocumentAsset(
                    project_id=project.id,
                    case_id=case_row.id,
                    report_unit_id=report.id,
                    relative_path=upload_file.relative_path,
                    normalized_relative_path=upload_file.normalized_relative_path,
                    original_filename=Path(upload_file.relative_path).name,
                    storage_filename=storage_filename,
                    content_sha256=upload_file.expected_sha256,
                    byte_size=upload_file.expected_size,
                    client_last_modified=upload_file.client_last_modified,
                    status="active",
                )
            )
            imported_files += 1

        removed = {"removed_pdfs": 0, "removed_submissions": 0, "storage_filenames": []}
        if removal_ids:
            removed = remove_assets(db, project.id, removal_ids, actor_user_id=session.created_by_user_id)
        released = release_assignments_after_pdf_update(
            db, project_id=project.id, replaced_keys=replaced_dossiers,
            actor_user_id=session.created_by_user_id,
        )
        # D6 (XH3): không tự chia; Admin giao từng bộ hồ sơ hoặc nhân viên tự xin.
        workspace_counts = sync_project_assets_to_documents(
            db,
            project_id=project.id,
        )
        session.status = "completed"
        session.completed_files = session.requested_files
        session.failed_files = 0
        project.status = "in_progress"
        db.commit()
    except Exception:
        db.rollback()
        for staging_path, destination in reversed(moved_files):
            try:
                if destination.exists():
                    staging_path.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(destination, staging_path)
            except OSError:
                pass
        raise

    removed_files_left = 0
    for storage_filename in removed["storage_filenames"]:
        # Xóa file trên đĩa SAU khi commit: lỗi đĩa không làm mất nhất quán CSDL, chỉ để lại file thừa.
        try:
            path = (storage_root / os.path.basename(storage_filename)).resolve()
            path.relative_to(storage_root.resolve())
            path.unlink(missing_ok=True)
        except (OSError, ValueError):
            removed_files_left += 1

    result = serialize_upload_session(db, session)
    result["removed_pdfs"] = removed["removed_pdfs"]  # XH11
    result["removed_submissions"] = removed["removed_submissions"]
    result["removed_files_left"] = removed_files_left
    result["imported_files"] = imported_files
    result["reused_files"] = reused_files
    result["workspace_counts"] = workspace_counts
    result["released_dossiers"] = released  # XH10: số phân công kết thúc do bộ không còn / bị thay PDF
    return result
