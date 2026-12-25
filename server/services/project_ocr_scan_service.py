"""Quét OCR trước cho cả dự án (DEMO-OCR, 25/12/2026): Admin bấm một lần, máy chủ đọc lần lượt ở luồng nền.

- Chỉ đọc PDF CHƯA NHẬP của bộ hồ sơ CHƯA GIAO, bỏ file bìa, theo đúng thứ tự giao bộ (Năm → Hộp → Hồ sơ). Bộ được
  giao giữa lúc quét thì bỏ qua phần còn lại của bộ đó: người giữ bộ tự bấm "Gợi ý cả hồ sơ" nếu cần (DEMO-OCR2).
- Không tạo hay sửa bản nhập: kết quả chỉ là gợi ý. Người nhận bộ mở PDF là thấy ô điền sẵn viền vàng, soát rồi mới
  Lưu nháp (``suggestions_for_user``; API /api/files/{uuid}/ocr cũng trả ngay kết quả đã quét).
- Mỗi lúc một PDF (dùng chung khóa PDF_LOCK với nút gợi ý). Dừng rồi chạy lại: PDF đã đọc thì bỏ qua.
- Không thêm bảng: trạng thái và kết quả là file JSON trong OCR_SCAN_DIR (mặc định "ocr_scan" cạnh kho PDF).
  Kết quả có nội dung văn bản nên thư mục này nằm ngoài Git; PDF bị xóa hoặc thay thì kết quả cũ bị dọn ở lần quét sau.
- Khóa kết quả = SHA-256 của PDF + cách đọc + bộ đọc: đổi file, đổi cài đặt hay bật VietOCR thì đọc lại.
"""
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from server.repositories.project_ocr_scan_repository import ProjectOcrScanRepository
from server.services.normalization_plan_service import natural_key

logger = logging.getLogger(__name__)

ACTIVE_STATES = {"queued", "running"}
BUSY_MESSAGE = "Dự án đang được quét OCR."
EMPTY_MESSAGE = "Dự án đã hết hồ sơ để quét: mọi bộ hồ sơ đã giao cho nhân viên hoặc đã nhập xong."
MAX_ERRORS = 50
# Nhường khóa OCR giữa hai file để nút gợi ý của người nhập không phải chờ cả lượt quét.
PAUSE_SECONDS = 0.05


def scan_dir() -> Path:
    configured = os.getenv("OCR_SCAN_DIR")
    if configured:
        return Path(configured).resolve()
    return Path(os.getenv("PDF_STORAGE_PATH", "uploads")).resolve().parent / "ocr_scan"


def _path(project_id: int, suffix: str) -> Path:
    return scan_dir() / f"project_{int(project_id)}{suffix}"


def _result_path(project_id: int, sha256: str, read_mode: str) -> Path:
    return _path(project_id, "") / f"{sha256}.{read_mode}.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)
    return payload


def engine_key() -> str:
    from server.services.document_ocr_service import PIPELINE_VERSION
    from server.services.vietocr_service import line_reader

    return PIPELINE_VERSION + ("+vietocr" if line_reader() else "")


def read_scan(project_id: int) -> dict:
    return _read_json(_path(project_id, ".json")) or {"project_id": project_id, "state": "none"}


def _process_is_running(pid) -> bool:
    from server.services.export_job_service import _process_is_running as is_running

    return is_running(pid)


def _acquire_lock(project_id: int) -> None:
    path = _path(project_id, ".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    for _attempt in range(2):
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                owner = int(path.read_text(encoding="utf-8").strip() or 0)
            except (OSError, ValueError):
                owner = 0
            if _process_is_running(owner):
                break
            path.unlink(missing_ok=True)
            continue
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
        return
    raise HTTPException(status_code=409, detail=BUSY_MESSAGE)


def _release(project_id: int) -> None:
    _path(project_id, ".stop").unlink(missing_ok=True)
    _path(project_id, ".lock").unlink(missing_ok=True)


def saved_result(project_id: int, sha256: str, read_mode: str, engine: str | None = None) -> dict | None:
    record = _read_json(_result_path(project_id, sha256, read_mode))
    if not record or record.get("engine") != (engine or engine_key()):
        return None
    return record["result"]


def saved_result_for_document(db, *, uuid_filename: str, read_mode: str) -> dict | None:
    """Kết quả đã quét của đúng nội dung PDF hiện tại; chưa quét thì None. Người gọi đã kiểm quyền xem PDF."""
    if not scan_dir().is_dir():
        return None
    asset = ProjectOcrScanRepository(db).asset_for_document(uuid_filename)
    if asset is None:
        return None
    return saved_result(asset.project_id, asset.content_sha256, read_mode)


def suggestions_for_user(db, *, project_id: int, user_id: int) -> dict:
    """Kết quả đã quét của các PDF người này đang giữ mà chưa nhập: {tên file trên máy chủ: gợi ý}."""
    from server.services.project_policy_service import get_effective_policy
    from server.services.signer_service import choose_signer, known_signers

    held = ProjectOcrScanRepository(db).waiting_documents_of_user(project_id, user_id)
    suggestions = {}
    if held and scan_dir().is_dir():
        read_mode = get_effective_policy(db, project_id=project_id)["ocr_read_mode"]
        engine = engine_key()
        known = None
        for document_id, uuid_filename, sha256 in held:
            result = saved_result(project_id, sha256, read_mode, engine)
            if result is None:
                continue
            if known is None:  # tên đã nhập trong dự án: như nhau cho mọi file chưa nhập, chỉ đọc một lần
                known = known_signers(db, document_id=document_id)
            signer, _matched = choose_signer(result.get("signer_candidates"), known)
            suggestions[uuid_filename] = {
                "fields": {**result["fields"], "signer": signer}, "method": result["method"],
                "field_confidence": result.get("field_confidence") or {},
            }
    return {"files_total": len(held), "suggestions": suggestions}


def _collect(db, project_id: int) -> tuple[list[dict], set[str]]:
    """PDF cần quét, xếp như thứ tự bộ hồ sơ được giao; SHA-256 của mọi PDF đang dùng trong dự án."""
    from server.repositories.dossier_assignment_repository import DossierAssignmentRepository
    from server.services.dossier_assignment_service import active_dossier_users, project_dossiers

    rows = DossierAssignmentRepository(db).active_assets(project_id)
    assets = {asset.assigned_document_id: asset for asset, _case in rows if asset.assigned_document_id is not None}
    entered = ProjectOcrScanRepository(db).entered_document_ids(project_id)
    assigned = active_dossier_users(db, project_id=project_id)
    files = []
    for (case_id, folder_key), dossier in project_dossiers(rows).items():
        if (case_id, folder_key, "input") in assigned:
            continue
        waiting = [assets[document_id] for document_id in dossier["document_ids"] if document_id not in entered]
        files += [
            {"relative_path": asset.relative_path, "storage_filename": asset.storage_filename,
             "sha256": asset.content_sha256, "case_id": case_id, "folder_key": folder_key}
            for asset in sorted(waiting, key=lambda asset: natural_key(asset.relative_path))
        ]
    return files, {asset.content_sha256 for asset, _case in rows}


def _is_assigned(session_factory, item: dict) -> bool:
    from server.repositories.dossier_assignment_repository import DossierAssignmentRepository

    with session_factory() as db:
        return DossierAssignmentRepository(db).active_row(item["case_id"], item["folder_key"], "input") is not None


def _remove_old_results(project_id: int, current_hashes: set[str]) -> None:
    directory = _path(project_id, "")
    if directory.is_dir():
        for path in directory.glob("*.json"):
            if path.name.split(".")[0] not in current_hashes:
                path.unlink(missing_ok=True)


def run_scan(project_id: int, files: list[dict], read_mode: str, session_factory) -> dict:
    """Đọc lần lượt (trong luồng nền). Luôn nhả khóa và ghi trạng thái cuối."""
    from server.services.document_ocr_service import recognize_document

    status_path = _path(project_id, ".json")
    job = {**read_scan(project_id), "state": "running", "message": "Đang quét"}
    storage = Path(os.getenv("PDF_STORAGE_PATH", "uploads")).resolve()
    start = time.perf_counter()
    try:
        engine = engine_key()
        for item in files:
            if _path(project_id, ".stop").exists():
                job.update({"state": "stopped", "message": "Đã dừng theo yêu cầu. Quét lại sẽ bỏ qua PDF đã đọc."})
                break
            job["current_file"] = item["relative_path"]
            _write_json(status_path, job)
            if _is_assigned(session_factory, item):
                job["files_assigned"] += 1
            elif saved_result(project_id, item["sha256"], read_mode, engine) is not None:
                job["files_reused"] += 1
            else:
                try:
                    result = recognize_document(
                        str(storage / item["storage_filename"]), from_image=read_mode == "image", signer=True)
                except (OSError, RuntimeError, ValueError, IndexError) as error:
                    logger.warning("Quét OCR dự án %s: không đọc được %s: %s: %s", project_id,
                                   item["storage_filename"], type(error).__name__, error)
                    job["error_count"] += 1
                    job["errors"] = (job["errors"] + [item["relative_path"]])[:MAX_ERRORS]
                else:
                    result.pop("raw", None)
                    _write_json(_result_path(project_id, item["sha256"], read_mode),
                                {"engine": engine, "result": result})
                    job["files_read"] += 1
                time.sleep(PAUSE_SECONDS)
            job["files_done"] += 1
            job["elapsed_seconds"] = round(time.perf_counter() - start, 1)
        else:
            job.update({"state": "done", "message": "Đã quét hết hồ sơ chưa giao."})
    except ImportError as error:
        logger.warning("Quét OCR dự án %s: thiếu thư viện: %s", project_id, error)
        job.update({"state": "error", "message": "Máy chủ chưa cài bộ nhận dạng OCR"})
    except Exception as error:  # noqa: BLE001 - mọi lỗi phải hiện ra trạng thái
        logger.exception("Quét OCR dự án %s thất bại", project_id)
        job.update({"state": "error", "message": f"Quét OCR thất bại: {type(error).__name__}"})
    finally:
        job.update({"finished_at": _now(), "current_file": None})
        _write_json(status_path, job)
        _release(project_id)
    return job


def start_scan(db, *, project_id: int, current_user: dict, session_factory, runner=None) -> dict:
    """Kiểm điều kiện rồi quét ở luồng nền. ``runner`` thay luồng nền trong test."""
    from server.services.project_policy_service import get_effective_policy
    from server.services.project_reporting_service import get_project_or_404

    get_project_or_404(db, project_id)
    _acquire_lock(project_id)
    try:
        files, current_hashes = _collect(db, project_id)
        if not files:
            raise HTTPException(status_code=409, detail=EMPTY_MESSAGE)
        read_mode = get_effective_policy(db, project_id=project_id)["ocr_read_mode"]
        _path(project_id, ".stop").unlink(missing_ok=True)
        _remove_old_results(project_id, current_hashes)
        job = _write_json(_path(project_id, ".json"), {
            "project_id": project_id, "state": "queued", "message": "Đang chuẩn bị", "pid": os.getpid(),
            "requested_by": current_user.get("username"), "started_at": _now(), "read_mode": read_mode,
            "files_total": len(files), "files_done": 0, "files_read": 0, "files_reused": 0,
            "files_assigned": 0,
            "error_count": 0, "errors": [], "elapsed_seconds": 0, "current_file": None,
        })
        if runner is None:
            threading.Thread(target=run_scan, args=(project_id, files, read_mode, session_factory),
                             name=f"ocr-scan-{project_id}", daemon=True).start()
    except BaseException:
        _release(project_id)
        raise
    if runner is not None:
        runner(project_id, files, read_mode, session_factory)
    return job


def stop_scan(project_id: int) -> dict:
    """Xin dừng: file đang đọc xong thì dừng. Không có lượt quét nào đang chạy thì 409."""
    job = read_scan(project_id)
    if job.get("state") not in ACTIVE_STATES:
        raise HTTPException(status_code=409, detail="Dự án không có lượt quét OCR nào đang chạy.")
    _path(project_id, ".stop").touch()
    return job


def clear_scan(project_id: int) -> None:
    """Dự án bị xóa: xóa kết quả đã quét; đang quét thì xin dừng và để lượt đó tự kết thúc."""
    if read_scan(project_id).get("state") in ACTIVE_STATES:
        _path(project_id, ".stop").touch()
    _remove_old_results(project_id, set())
    if not _path(project_id, ".lock").exists():
        _path(project_id, ".json").unlink(missing_ok=True)


def fail_stale_scans() -> int:
    """Khởi động máy chủ: lượt quét mà tiến trình đã chết thì đánh lỗi, nhả khóa."""
    failed = 0
    for path in scan_dir().glob("project_*.json"):
        job = _read_json(path) or {}
        if job.get("state") in ACTIVE_STATES and not _process_is_running(job.get("pid")):
            job.update({"state": "error", "finished_at": _now(), "current_file": None,
                        "message": "Máy chủ khởi động lại khi đang quét. Quét lại sẽ bỏ qua PDF đã đọc."})
            _write_json(path, job)
            _release(int(path.stem.split("_")[-1]))
            failed += 1
    return failed
