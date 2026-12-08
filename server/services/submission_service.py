from server.services.submission_helpers import COMPLETED_WITHOUT_FOLDER, _pdf_url
from server.services.submission_metadata_service import apply_submission_metadata
from server.services.submission_quality_service import SubmissionQualityService
from server.services.project_workspace_service import project_id_of_folder, project_names_for_folders
from server.repositories.submission_quality_repository import SubmissionQualityRepository
from server.repositories.submission_review_history_repository import (
    SubmissionReviewHistoryRepository,
)

from typing import Literal
from fastapi import HTTPException
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from server.models import AssignedDocument, Submission, Template
from server.repositories import (
    DocumentRepository,
    LookupRepository,
    ReviewRepository,
    SubmissionRepository,
    SubmissionViewRepository,
    TemplateRepository,
)
from server.utils.folder_utils import (
    NO_FOLDER_SENTINEL,
    normalize_folder_path,
)

def _load_submission_document_metadata(
    submissions: list[Submission],
    db: Session,
) -> dict[int, dict]:
    document_ids = {
        submission.assigned_document_id
        for submission in submissions
        if submission.assigned_document_id is not None
    }
    metadata = DocumentRepository(db).metadata_map(document_ids)
    for item in metadata.values():
        item["folder_path"] = normalize_folder_path(item["folder_path"])
    return metadata


ENTERED_DOCUMENT_MESSAGE = (
    "File này đã có hồ sơ nhập. Hãy mở tab \"Hồ sơ đã nhập\" để sửa hoặc nộp duyệt."
)

_CONTEXT_UNSET = object()


def cover_scope_folder(folder_path: str, cover_folder_level: int) -> str:
    """Thư mục dùng chung bìa: cấp 1 là chính thư mục chứa PDF, cấp 2 là thư mục cha...

    Ví dụ "A/B/C/D": cấp 1 -> "A/B/C/D", cấp 2 -> "A/B/C". Thiếu cấp thì lấy cả đường dẫn.
    """
    parts = folder_path.split("/")
    level = max(int(cover_folder_level or 0), 1)
    if len(parts) >= level:
        parts = parts[:len(parts) - level + 1]
    return "/".join(parts)

_COVER_FILE_STEM = re.compile(r"^bia(?![a-z])")


def submission_file_label(data: dict, submission_id: object = None) -> str:
    """Tên tệp để báo lỗi: đường dẫn PDF như ở danh sách "Hồ sơ đã nhập", thiếu thì tên tệp."""
    for key in ("_pdf_relative_path", "_pdf_filename"):
        value = str((data or {}).get(key) or "").strip()
        if value:
            return value.replace("\\", "/")
    return f"Hồ sơ {submission_id}" if submission_id is not None else "Hồ sơ"


def is_cover_pdf(data: dict) -> bool:
    """Bản nhập của tệp bìa (BIA.pdf, Bia_01.pdf, Bìa.pdf…): chỉ cần nhập các trường bìa.

    Quy tắc TG13 (nhận theo tên tệp; bìa bắt buộc mọi trường bìa đang hiện) đã được người dùng
    xác nhận ngày 05/12/2026, không còn là giả định.
    """
    name = str((data or {}).get("_pdf_filename") or "").strip()
    if not name:
        name = str((data or {}).get("_pdf_relative_path") or "").replace("\\", "/").rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name
    folded = unicodedata.normalize("NFD", stem.replace("đ", "d").replace("Đ", "D"))
    folded = "".join(char for char in folded if unicodedata.category(char) != "Mn").casefold()
    return bool(_COVER_FILE_STEM.match(folded))


def document_cover_folder(folder_group: object, relative_path: object) -> str:
    """Thư mục bìa của một PDF: thư mục hồ sơ chứa PDF, không phải cả hộp.

    Tài liệu dự án có folder_group "project/<id>/<mã hộp>" (mã hộp viết thường) cho mọi PDF trong
    hộp. Nếu PDF nằm trong thư mục con của hộp (<Hộp>/<Hồ sơ>/*.pdf) thì nối thêm các thư mục con
    đó, để cấp 1 = thư mục hồ sơ, cấp 2 = hộp. Thư mục khác giữ nguyên. Cùng quy tắc với
    getCoverFolder ở form_renderer.js.
    """
    folder = normalize_folder_path(folder_group)
    parts = folder.split("/") if folder else []
    if len(parts) < 3 or parts[0] != "project":
        return folder
    case_parts = parts[2:]
    path = unicodedata.normalize("NFC", str(relative_path or "")).replace("\\", "/")
    parent_parts = [part for part in path.split("/")[:-1] if part not in ("", ".")]
    if len(parent_parts) <= len(case_parts):
        return folder
    if [part.casefold() for part in parent_parts[:len(case_parts)]] != [part.casefold() for part in case_parts]:
        return folder
    return "/".join([folder, *parent_parts[len(case_parts):]])


WHOLE_DOSSIER_CODE = "submit_whole_dossier"


def dossier_dir_key(relative_path: object) -> str:
    """Thư mục hồ sơ chứa PDF (bỏ tên tệp), so không phân biệt hoa thường, NFC, \\ như /."""
    path = unicodedata.normalize("NFC", str(relative_path or "")).replace("\\", "/").strip("/")
    return path.rsplit("/", 1)[0].casefold() if "/" in path else ""


def submission_group_key(project_id: object, relative_path: object) -> str:
    """SN5: khóa thư mục của bản nhập, viết giống submissionGroupOf ở admin_panel.js."""
    path = str(relative_path or "").replace("\\", "/").strip("/")
    cut = path.rfind("/")
    folder = path[:cut] if cut > 0 else ""
    return f"{int(project_id)}::{folder}" if project_id else folder


class SubmissionService:

    @staticmethod
    def ensure_whole_dossiers(
        db: Session,
        selected: list[Submission],
        user_id: int,
        metadata: dict[int, dict] | None = None,
    ) -> None:
        """Người nhập chỉ nộp duyệt cả hồ sơ (TG15, chặn ở máy chủ từ R-API1).

        Mỗi thư mục hồ sơ có bản trong lô: mọi bản nháp khác của chính người nhập trong thư mục đó
        phải cùng lô. Thiếu thì 409, không nộp bản nào. Tệp chưa nhập không chặn (giao diện hỏi xác nhận).
        """
        document_repository = DocumentRepository(db)
        submission_repository = SubmissionRepository(db)
        selected_ids = {submission.id for submission in selected}
        if metadata is None:
            metadata = document_repository.metadata_map({
                submission.assigned_document_id
                for submission in selected
                if submission.assigned_document_id is not None
            })
        dossiers = set()
        for submission in selected:
            meta = metadata.get(submission.assigned_document_id)
            if meta and meta.get("folder_path"):
                dossiers.add((meta["folder_path"], dossier_dir_key(meta.get("relative_path"))))
        candidate_paths: dict[int, str] = {
            submission_id: str(relative_path or "")
            for folder_group, relative_path, submission_id in document_repository.draft_submissions_in_folders(
                {folder for folder, _ in dossiers}
            )
            if submission_id not in selected_ids
            and (folder_group, dossier_dir_key(relative_path)) in dossiers
        }
        if not candidate_paths:
            return
        candidates = submission_repository.list_by_ids(sorted(candidate_paths))
        owners = submission_repository.active_input_user_ids(candidates)
        missing = sorted(
            (
                {"submission_id": candidate.id, "file": candidate_paths[candidate.id].replace("\\", "/")}
                for candidate in candidates
                if owners.get(candidate.id) == user_id
            ),
            key=lambda item: item["file"],
        )
        if missing:
            lines = "\n".join(f"• {item['file']}" for item in missing)
            raise HTTPException(
                status_code=409,
                detail={
                    "code": WHOLE_DOSSIER_CODE,
                    "message": (
                        "Chỉ nộp duyệt cả hồ sơ. Chưa nộp bản nào vì còn "
                        f"{len(missing)} bản nháp cùng hồ sơ chưa chọn:\n{lines}"
                    ),
                    "items": missing,
                },
            )

    @staticmethod
    def sync_cover_data(
        submission: Submission,
        template_id: int,
        data_dict: dict,
        db: Session,
    ) -> None:
        if not template_id:
            return
            
        from server.repositories import TemplateRepository, SubmissionRepository
        template = TemplateRepository(db).get(template_id)
        if not template or not template.config_json:
            return
            
        config = json.loads(template.config_json)
        cover_cols = config.get("cover_cols", [])
        cover_folder_level = config.get("cover_folder_level", 0)
        
        if not cover_cols or cover_folder_level <= 0:
            return
            
        folder_path = submission.folder_path
        if not folder_path or folder_path == NO_FOLDER_SENTINEL:
            return

        # Lấy tất cả submission cùng template
        all_subs = SubmissionRepository(db).list_by_template_id(template_id)
        relative_paths = DocumentRepository(db).relative_paths_by_document_ids(
            {sub.assigned_document_id for sub in all_subs} | {submission.assigned_document_id}
        )
        own_folder = document_cover_folder(folder_path, relative_paths.get(submission.assigned_document_id))
        target_parts = cover_scope_folder(own_folder, cover_folder_level).split("/")
        # K1: không đồng bộ bìa vào hồ sơ của dự án đã khóa bàn giao.
        from server.services.handover_lock_service import locked_document_ids
        locked = locked_document_ids(db, {sub.assigned_document_id for sub in all_subs if sub.assigned_document_id})

        updates_count = 0
        for sub in all_subs:
            if sub.id == submission.id:
                continue
            if sub.assigned_document_id in locked:
                continue
            if not sub.folder_path or sub.folder_path == NO_FOLDER_SENTINEL:
                continue
            
            sub_parts = document_cover_folder(
                sub.folder_path, relative_paths.get(sub.assigned_document_id)
            ).split("/")
            if len(sub_parts) >= len(target_parts) and sub_parts[:len(target_parts)] == target_parts:
                sub_data = json.loads(sub.data_json) if sub.data_json else {}
                changed = False
                for c in cover_cols:
                    key = f"col_{c-1}"
                    if sub_data.get(key) != data_dict.get(key):
                        sub_data[key] = data_dict.get(key, "")
                        changed = True
                if changed:
                    sub.data_json = json.dumps(sub_data, ensure_ascii=False)
                    updates_count += 1


    @staticmethod
    def get_folder_cover_data(
        db: Session,
        *,
        template_id: int,
        folder_path: str,
        current_user: dict,
    ) -> dict:
        """Các ô bìa đã lưu gần nhất của thư mục hồ sơ, để file mới trong thư mục tự điền bìa."""
        empty = {"status": "ok", "found": False, "data": {}}
        template = TemplateRepository(db).get(template_id)
        config = json.loads(template.config_json) if template and template.config_json else {}
        cover_cols = [int(col) for col in config.get("cover_cols", []) if str(col).isdigit() and int(col) > 0]
        folder = normalize_folder_path(folder_path)
        if not cover_cols or not folder or folder == NO_FOLDER_SENTINEL:
            return empty
        scope = cover_scope_folder(folder, config.get("cover_folder_level", 0))
        owner_id = None if current_user.get("role") == "admin" else current_user["id"]
        candidates = SubmissionRepository(db).list_in_folder_scope_or_ancestors(
            template_id=template_id,
            scope=scope,
            created_by_user_id=owner_id,
        )
        relative_paths = DocumentRepository(db).relative_paths_by_document_ids(
            {sub.assigned_document_id for sub in candidates}
        )
        latest = None
        for sub in candidates:  # mới nhất trước
            sub_folder = document_cover_folder(sub.folder_path, relative_paths.get(sub.assigned_document_id))
            if sub_folder == scope or sub_folder.startswith(f"{scope}/"):
                latest = sub
                break
        if latest is None:
            return empty
        data = json.loads(latest.data_json) if latest.data_json else {}
        return {
            "status": "ok",
            "found": True,
            "data": {f"col_{col - 1}": data.get(f"col_{col - 1}", "") for col in cover_cols},
        }

    @staticmethod
    def sync_submission_metadata(
        submission: Submission,
        data: dict,
        document: AssignedDocument | None,
        db: Session,
        *,
        document_folder_path: object = _CONTEXT_UNSET,
    ) -> None:
        folder_path = normalize_folder_path(data.get("_folder_path"))
        if not folder_path and document:
            if document_folder_path is _CONTEXT_UNSET:
                folder_metadata = DocumentRepository(db).get_folder(document.id)
                document_folder_path = getattr(folder_metadata, "folder_group", None)
            folder_path = normalize_folder_path(document_folder_path)
        apply_submission_metadata(
            submission,
            data,
            document=document,
            folder_path=folder_path,
        )


    @staticmethod
    def bulk_submission_action(
        db: Session,
        action: Literal["delete", "submit_for_review"],
        submission_ids: list[int],
        current_user: dict
    ) -> int:
        submission_repository = SubmissionRepository(db)
        selected = submission_repository.list_by_ids(submission_ids)
        if len(selected) != len(submission_ids):
            raise HTTPException(status_code=404, detail="Có hồ sơ không tồn tại")
        # K1: một hồ sơ thuộc dự án đã khóa bàn giao thì chặn cả lệnh, chưa ghi gì.
        from server.services.handover_lock_service import ensure_submissions_editable
        ensure_submissions_editable(db, selected)
        if current_user["role"] != "admin":
            active_input_user_ids = submission_repository.active_input_user_ids(selected)
            if any(
                active_input_user_ids.get(submission.id) != current_user["id"]
                for submission in selected
            ):
                raise HTTPException(status_code=403, detail="Bạn không có quyền xử lý một hoặc nhiều hồ sơ đã chọn")

        view_repository = SubmissionViewRepository(db)
        active_viewers = view_repository.active_map(submission_ids)
        conflict = next(
            (
                viewer
                for viewer in active_viewers.values()
                if viewer.get("user_id") != current_user["id"]
            ),
            None,
        )
        if conflict:
            viewer_name = conflict.get("username") or "Người dùng khác"
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "submission_view_conflict",
                    "message": f"{viewer_name} đang mở một hồ sơ đã chọn. Vui lòng thử lại sau.",
                    "viewing_user_id": conflict.get("user_id"),
                    "viewing_user_name": viewer_name,
                },
            )
        # A bulk action intentionally supersedes this user's own open tabs.
        # Releasing in the same transaction also prevents stale presences from
        # blocking the newly assigned reviewer after a bulk submit.
        view_repository.release_owned(submission_ids, current_user["id"])

        if action == "delete":
            invalid = [submission.id for submission in selected if submission.status != "draft"]
            if invalid:
                raise HTTPException(
                    status_code=409,
                    detail="Chỉ có thể xóa hàng loạt các hồ sơ đang lưu nháp",
                )
            doc_ids = {s.assigned_document_id for s in selected if s.assigned_document_id}
            ReviewRepository(db).delete_for_submissions(submission_ids)
            for submission in selected:
                submission_repository.delete(submission)
            db.flush()

            if doc_ids:
                doc_repo = DocumentRepository(db)
                submission_counts = submission_repository.counts_by_document_ids(doc_ids)
                documents = doc_repo.map_by_ids(doc_ids)
                for doc_id in doc_ids:
                    other_count = submission_counts.get(doc_id, 0)
                    if other_count == 0:
                        document = documents.get(doc_id)
                        if document and document.status == "completed":
                            document.status = "pending"
        else:
            invalid = [
                submission.id
                for submission in selected
                if submission.status != "draft"
            ]
            if invalid:
                raise HTTPException(
                    status_code=409,
                    detail="Chỉ hồ sơ lưu nháp mới có thể nộp duyệt",
                )

            parsed_data: dict[int, dict] = {}
            for submission in selected:
                try:
                    raw_data = json.loads(submission.data_json or "{}")
                except (TypeError, ValueError, json.JSONDecodeError):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Hồ sơ {submission.id} chứa dữ liệu không hợp lệ",
                    )
                if not isinstance(raw_data, dict):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Hồ sơ {submission.id} chứa dữ liệu không hợp lệ",
                    )
                parsed_data[submission.id] = raw_data

            template_ids = {
                submission.template_id
                for submission in selected
                if submission.template_id is not None
            }
            templates = TemplateRepository(db).map_by_ids(template_ids)
            template_configs = {
                template_id: SubmissionService._template_config(template)
                for template_id, template in templates.items()
            }
            # Báo một lần, đủ mọi bản thiếu trường, kèm tên tệp để người nhập biết mở bản nào.
            incomplete = []
            for submission in selected:
                missing = SubmissionService.missing_required_fields(
                    submission.template_id,
                    parsed_data[submission.id],
                    db,
                    allow_missing_linked_path=True,
                    template_config=template_configs.get(submission.template_id, {}),
                )
                if missing:
                    incomplete.append({
                        "submission_id": submission.id,
                        "file": submission_file_label(parsed_data[submission.id], submission.id),
                        "missing": missing,
                    })
            if incomplete:
                incomplete.sort(key=lambda item: item["file"])
                lines = "\n".join(f"• {item['file']}: {', '.join(item['missing'])}" for item in incomplete)
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "missing_required_fields",
                        "message": (
                            f"Chưa nộp duyệt bản nào vì {len(incomplete)} bản còn thiếu trường bắt buộc:\n{lines}"
                        ),
                        "items": incomplete,
                    },
                )

            document_repository = DocumentRepository(db)
            documents = document_repository.map_by_ids({
                submission.assigned_document_id
                for submission in selected
                if submission.assigned_document_id is not None
            })
            resolved_documents = {
                submission.id: documents.get(submission.assigned_document_id)
                for submission in selected
            }
            document_metadata = document_repository.metadata_map({
                document.id
                for document in resolved_documents.values()
                if document is not None
            })
            if current_user["role"] != "admin":
                # TG15/R-API1: chỉ nộp cả hồ sơ; kiểm trước mọi thay đổi trên các bản trong lô.
                SubmissionService.ensure_whole_dossiers(
                    db, selected, current_user["id"], metadata=document_metadata
                )

            prepared_data: dict[int, dict] = {}
            for submission in selected:
                document = resolved_documents[submission.id]
                metadata = document_metadata.get(document.id) if document else None
                data_dict = SubmissionService._enrich_pdf_reference_from_context(
                    parsed_data[submission.id],
                    document,
                    metadata,
                )
                prepared_data[submission.id] = data_dict
                SubmissionService.sync_submission_metadata(
                    submission,
                    data_dict,
                    document,
                    db,
                    document_folder_path=(
                        metadata.get("folder_path") if metadata else None
                    ),
                )

            for template_id in template_ids:
                SubmissionService.lock_duplicate_scope(template_id, db)
            duplicate_candidates = submission_repository.exact_duplicate_candidates_by_scope(
                {
                    (submission.template_id, submission.folder_path_key)
                    for submission in selected
                },
                exclude_submission_ids={submission.id for submission in selected},
            )
            for submission in selected:
                duplicate_count = SubmissionService.exact_duplicate_count(
                    submission,
                    prepared_data[submission.id],
                    db,
                    template_config=template_configs.get(submission.template_id, {}),
                    candidates=duplicate_candidates.get(
                        (submission.template_id, submission.folder_path_key),
                        [],
                    ),
                )
                if duplicate_count:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "duplicate_submission",
                            "duplicate_count": duplicate_count,
                            "message": (
                                f"Hồ sơ {submission.id} trùng path và nội dung với "
                                f"{duplicate_count} báo cáo khác. Toàn bộ lô vẫn được giữ nguyên."
                            ),
                        },
                    )

            from server.services.review_workflow_service import ReviewWorkflowService
            ReviewWorkflowService.assign_submission_reviewers(
                selected,
                db,
                required=False,
            )
            quality_repository = SubmissionQualityRepository(db)
            quality_repository.prime_for_submissions(
                [submission.id for submission in selected]
            )
            quality_repository.prime_projects_for_documents({
                submission.assigned_document_id
                for submission in selected
                if submission.assigned_document_id is not None
            })

            submitted_at = datetime.now(timezone.utc).replace(tzinfo=None)
            for submission in selected:
                data_dict = prepared_data[submission.id]
                document = resolved_documents[submission.id]
                data_dict.pop("_wrong_sections", None)
                data_dict.pop("_wrong_fields", None)
                SubmissionQualityService.ensure_baseline(
                    submission,
                    data_dict,
                    db,
                )
                submission.data_json = json.dumps(data_dict, ensure_ascii=False)
                submission.status = "pending_review"
                user_id = current_user.get("id") if isinstance(current_user, dict) else getattr(current_user, "id", None)
                if user_id is not None:
                    submission.submitted_by_user_id = user_id
                submission.created_at = submitted_at
                if document:
                    document.status = "completed"

        db.commit()
        return len(selected)

    @staticmethod
    def folder_files_for_document(document: AssignedDocument | None, db: Session) -> list[dict]:
        if not document:
            return []
        repository = DocumentRepository(db)
        folder = repository.get_folder(document.id)
        if not folder or not folder.folder_group:
            return []
        rows = repository.list_folder_files(folder.folder_group)
        return [
            {
                "name": item.original_filename,
                "uuid": item.uuid_filename,
                "url": _pdf_url(item.uuid_filename),
                "relative_path": relative_path,
                "folder_group": folder.folder_group,
                "template_id": item.template_id,
                "submission_id": submission_id,
                "review_status": submission_status,
            }
            for item, relative_path, submission_id, submission_status in rows
        ]

    @staticmethod
    def resolve_document(data: dict, db: Session, owner_id: int, pending_only: bool = False) -> AssignedDocument | None:
        uuid_filename = data.get("_pdf_uuid")
        original_filename = data.get("_pdf_filename")
        if not uuid_filename and not original_filename:
            return None

        return DocumentRepository(db).resolve_reference(
            owner_id=owner_id,
            uuid_filename=uuid_filename,
            original_filename=original_filename,
            pending_only=pending_only,
        )

    @staticmethod
    def enrich_pdf_reference(
        data: dict,
        db: Session,
        owner_id: int,
        pending_only: bool = False,
    ):
        enriched = dict(data)
        document = SubmissionService.resolve_document(enriched, db, owner_id, pending_only)
        if document:
            enriched["_pdf_filename"] = document.original_filename
            enriched["_pdf_uuid"] = document.uuid_filename
            enriched["_pdf_url"] = _pdf_url(document.uuid_filename)
            relative_path, folder_group = DocumentRepository(db).get_path_and_folder(
                document.id
            )
            if relative_path:
                enriched["_pdf_relative_path"] = relative_path
            else:
                enriched.pop("_pdf_relative_path", None)
            if folder_group and folder_group != "__ROOT__":
                enriched["_folder_path"] = folder_group
            else:
                enriched.pop("_folder_path", None)
        elif enriched.get("_pdf_uuid"):
            if pending_only and SubmissionService._has_entered_document(db, owner_id, enriched["_pdf_uuid"]):
                raise HTTPException(status_code=409, detail=ENTERED_DOCUMENT_MESSAGE)
            raise HTTPException(status_code=400, detail="File đính kèm không thuộc người dùng")
        elif enriched.get("_pdf_filename"):
            raise HTTPException(status_code=400, detail="Không xác minh được file đính kèm")
        return enriched, document

    @staticmethod
    def _has_entered_document(db: Session, owner_id: int, uuid_filename: str) -> bool:
        """True khi file thuộc đúng người dùng và đã có hồ sơ nhập (trạng thái completed)."""
        existing = DocumentRepository(db).resolve_reference(
            owner_id=owner_id,
            uuid_filename=uuid_filename,
        )
        return existing is not None and existing.status == "completed"

    @staticmethod
    def _enrich_pdf_reference_from_context(
        data: dict,
        document: AssignedDocument | None,
        metadata: dict | None,
    ) -> dict:
        """Query-free enrichment from authoritative document metadata."""
        enriched = dict(data)
        if document:
            enriched["_pdf_filename"] = document.original_filename
            enriched["_pdf_uuid"] = document.uuid_filename
            enriched["_pdf_url"] = _pdf_url(document.uuid_filename)
            relative_path = (metadata or {}).get("relative_path")
            folder_group = (metadata or {}).get("folder_path")
            if relative_path:
                enriched["_pdf_relative_path"] = relative_path
            else:
                enriched.pop("_pdf_relative_path", None)
            if folder_group and folder_group != "__ROOT__":
                enriched["_folder_path"] = folder_group
            else:
                enriched.pop("_folder_path", None)
        elif enriched.get("_pdf_uuid"):
            raise HTTPException(status_code=400, detail="File đính kèm không thuộc người dùng")
        elif enriched.get("_pdf_filename"):
            raise HTTPException(status_code=400, detail="Không xác minh được file đính kèm")
        return enriched

    @staticmethod
    def _template_config(template: Template | None) -> dict:
        if not template or not template.config_json:
            return {}
        try:
            config = json.loads(template.config_json)
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
        return config if isinstance(config, dict) else {}

    @staticmethod
    def _copy_linked_path_field(template_id: int | None, db: Session) -> str | None:
        if not template_id:
            return None
        template = TemplateRepository(db).get(template_id)
        if not template or not template.config_json:
            return None
        try:
            config = json.loads(template.config_json)
        except (TypeError, ValueError, json.JSONDecodeError):
            return None
        linked_path_config = config.get("linked_pdf_path") or {}
        if linked_path_config.get("enabled") is not True:
            return None
        try:
            linked_path_col = int(linked_path_config.get("col"))
        except (TypeError, ValueError):
            return None
        return f"col_{linked_path_col - 1}" if linked_path_col > 0 else None

    @staticmethod
    def _normalize_copy_value(value):
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, list):
            return [SubmissionService._normalize_copy_value(item) for item in value]
        if isinstance(value, dict):
            return {
                key: SubmissionService._normalize_copy_value(value[key])
                for key in sorted(value)
            }
        return value

    @staticmethod
    def _copy_business_changed(
        source_data: dict,
        target_data: dict,
        ignored_path_field: str | None,
    ) -> bool:
        keys = {
            key
            for key in set(source_data) | set(target_data)
            if isinstance(key, str)
            and not key.startswith("_")
            and key != ignored_path_field
        }
        return any(
            SubmissionService._normalize_copy_value(source_data.get(key))
            != SubmissionService._normalize_copy_value(target_data.get(key))
            for key in keys
        )

    @staticmethod
    def validate_copy_submission(
        *,
        source_submission_id: int | None,
        target_data: dict,
        target_document: AssignedDocument | None,
        template_id: int | None,
        current_user: dict,
        db: Session,
    ) -> None:
        if source_submission_id is None:
            return

        source = SubmissionRepository(db).get(source_submission_id)
        if not source:
            raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo nguồn.")
        if (
            current_user["role"] != "admin"
            and not SubmissionRepository(db).is_active_input_assignee(
                source,
                current_user["id"],
            )
        ):
            raise HTTPException(status_code=403, detail="Bạn không có quyền nhân bản báo cáo này.")
        if target_document is None:
            raise HTTPException(
                status_code=409,
                detail={"code": "copy_scope_mismatch", "message": "Báo cáo nhân bản phải liên kết với một PDF chưa nhập."},
            )
        if source.template_id != template_id or target_document.template_id != template_id:
            raise HTTPException(
                status_code=409,
                detail={"code": "copy_scope_mismatch", "message": "PDF đích phải dùng cùng biểu mẫu với báo cáo nguồn."},
            )
        if source.assigned_document_id == target_document.id:
            raise HTTPException(
                status_code=409,
                detail={"code": "copy_scope_mismatch", "message": "PDF đích phải khác PDF của báo cáo nguồn."},
            )

        try:
            source_data = json.loads(source.data_json)
        except (TypeError, ValueError, json.JSONDecodeError):
            source_data = {}
        if not isinstance(source_data, dict):
            source_data = {}

        source_folder = normalize_folder_path(source.folder_path or source_data.get("_folder_path"))
        target_folder = normalize_folder_path(target_data.get("_folder_path"))
        if not source_folder or source_folder != target_folder:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "copy_scope_mismatch",
                    "message": "PDF đích phải thuộc cùng dự án và cùng cấp hồ sơ với báo cáo nguồn.",
                },
            )

        ignored_path_field = SubmissionService._copy_linked_path_field(template_id, db)
        if not SubmissionService._copy_business_changed(source_data, target_data, ignored_path_field):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "copy_unchanged",
                    "message": "Ngoài trường đường dẫn PDF, bạn phải sửa ít nhất một trường dữ liệu so với báo cáo nguồn.",
                },
            )

    @staticmethod
    def delete_submission(db: Session, sub_id: int, current_user: dict) -> None:
        submission_repository = SubmissionRepository(db)
        sub = submission_repository.get(sub_id)
        if not sub:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ.")

        if current_user["role"] != "admin":
            is_active_input = submission_repository.is_active_input_assignee(
                sub,
                current_user["id"],
            )
            if is_active_input and sub.status != "draft":
                raise HTTPException(status_code=409, detail="Nhân viên chỉ có thể xóa hồ sơ đang lưu nháp")
            if not is_active_input:
                raise HTTPException(status_code=403, detail="Bạn không có quyền xóa hồ sơ này")

        doc_id = sub.assigned_document_id
        ReviewRepository(db).delete_for_submissions([sub_id])
        submission_repository.delete(sub)
        db.flush()

        if doc_id:
            other_count = submission_repository.count_by_document_id(doc_id)
            if other_count == 0:
                document = DocumentRepository(db).get(doc_id)
                if document and document.status == "completed":
                    document.status = "pending"

        db.commit()

    @staticmethod
    def validate_required_fields(
        template_id: int | None,
        data: dict,
        db: Session,
        *,
        allow_missing_linked_path: bool = False,
        template_config: object = _CONTEXT_UNSET,
    ) -> None:
        missing = SubmissionService.missing_required_fields(
            template_id,
            data,
            db,
            allow_missing_linked_path=allow_missing_linked_path,
            template_config=template_config,
        )
        if missing:
            raise HTTPException(status_code=400, detail="Thiếu trường bắt buộc: " + ", ".join(missing))

    @staticmethod
    def missing_required_fields(
        template_id: int | None,
        data: dict,
        db: Session,
        *,
        allow_missing_linked_path: bool = False,
        template_config: object = _CONTEXT_UNSET,
    ) -> list[str]:
        """Các trường bắt buộc còn trống (col_N). Bản nhập của tệp bìa chỉ bắt buộc các trường bìa
        đang hiện trên biểu mẫu, không bắt buộc phần văn bản."""
        if not template_id:
            return []
        if template_config is _CONTEXT_UNSET:
            config = SubmissionService._template_config(
                TemplateRepository(db).get(template_id)
            )
        else:
            config = template_config if isinstance(template_config, dict) else {}
        if not config:
            return []
        required_cols = config.get("required_cols", [])
        if is_cover_pdf(data):
            hidden = {str(col) for col in config.get("hidden_cols", []) or []}
            required_cols = [
                col for col in (config.get("cover_cols", []) or [])
                if str(col) not in hidden
            ]
        linked_path_config = config.get("linked_pdf_path") or {}
        try:
            linked_path_col = int(linked_path_config.get("col")) if allow_missing_linked_path else None
        except (TypeError, ValueError):
            linked_path_col = None
        missing = []
        for col in required_cols if isinstance(required_cols, list) else []:
            try:
                col_number = int(col)
            except (TypeError, ValueError):
                continue
            if col_number < 1:
                continue
            field_name = f"col_{col_number - 1}"
            if linked_path_col is not None and col_number == linked_path_col:
                continue
            if not str(data.get(field_name, "") or "").strip():
                missing.append(field_name)
        return missing

    @staticmethod
    def _linked_report_path(
        template_id: int | None,
        data: dict,
        db: Session,
        *,
        template_config: object = _CONTEXT_UNSET,
    ) -> str:
        path_value = data.get("_pdf_relative_path")
        if not path_value and template_id:
            if template_config is _CONTEXT_UNSET:
                config = SubmissionService._template_config(
                    TemplateRepository(db).get(template_id)
                )
            else:
                config = template_config if isinstance(template_config, dict) else {}
            linked_path_config = config.get("linked_pdf_path") or {}
            try:
                linked_path_col = int(linked_path_config.get("col"))
            except (TypeError, ValueError):
                linked_path_col = 0
            if linked_path_col > 0:
                path_value = data.get(f"col_{linked_path_col - 1}")
        return normalize_folder_path(path_value)

    @staticmethod
    def _business_content(data: dict) -> dict:
        return {
            key: value
            for key, value in data.items()
            if isinstance(key, str) and not key.startswith("_")
        }

    @staticmethod
    def exact_duplicate_count(
        submission: Submission,
        data: dict,
        db: Session,
        *,
        template_config: object = _CONTEXT_UNSET,
        candidates: list[Submission] | None = None,
    ) -> int:
        if template_config is _CONTEXT_UNSET:
            template_config = SubmissionService._template_config(
                TemplateRepository(db).get(submission.template_id)
            ) if submission.template_id else {}
        report_path = SubmissionService._linked_report_path(
            submission.template_id,
            data,
            db,
            template_config=template_config,
        )
        if not report_path:
            return 0
        expected_content = SubmissionService._business_content(data)
        if candidates is None:
            candidates = SubmissionRepository(db).list_exact_duplicate_candidates(
                template_id=submission.template_id,
                folder_path_key_value=submission.folder_path_key,
                exclude_submission_id=submission.id,
            )
        duplicate_count = 0
        for candidate in candidates:
            try:
                candidate_data = json.loads(candidate.data_json)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(candidate_data, dict):
                continue
            if SubmissionService._linked_report_path(
                candidate.template_id,
                candidate_data,
                db,
                template_config=template_config,
            ) != report_path:
                continue
            if SubmissionService._business_content(candidate_data) == expected_content:
                duplicate_count += 1
        return duplicate_count

    @staticmethod
    def lock_duplicate_scope(template_id: int | None, db: Session) -> None:
        if template_id is None:
            return
        TemplateRepository(db).lock_for_update(template_id)

    @staticmethod
    def _fetch_submission_relations(submissions: list[Submission], db: Session) -> tuple[dict, dict, dict, dict, dict]:
        document_metadata = _load_submission_document_metadata(submissions, db)
        assignment_map = ReviewRepository(db).assignment_map(submissions)
        
        user_ids = {
            submission.created_by_user_id
            for submission in submissions
            if submission.created_by_user_id is not None
        } | {
            reviewer_id for reviewer_id in assignment_map.values()
            if reviewer_id is not None
        }
        lookup_repository = LookupRepository(db)
        user_map = lookup_repository.username_map(user_ids)
        
        template_ids = {
            submission.template_id
            for submission in submissions
            if submission.template_id is not None
        }
        template_map = lookup_repository.template_name_map(template_ids)
        
        quality_map = SubmissionQualityRepository(db).map_for_submissions(
            [submission.id for submission in submissions]
        )
        return document_metadata, assignment_map, user_map, template_map, quality_map

    @staticmethod
    def _build_submission_response(
        sub: Submission, index: int, current_page: int, page_size: int,
        document_metadata: dict, assignment_map: dict, user_map: dict, template_map: dict, quality_map: dict
    ) -> dict:
        data_dict = json.loads(sub.data_json)
        metadata = document_metadata.get(sub.assigned_document_id)
        if metadata:
            document = metadata["document"]
            data_dict["_pdf_filename"] = document.original_filename
            data_dict["_pdf_uuid"] = document.uuid_filename
            data_dict["_pdf_url"] = _pdf_url(document.uuid_filename)
            if metadata["relative_path"]:
                data_dict["_pdf_relative_path"] = metadata["relative_path"]
        submission_folder = normalize_folder_path(sub.folder_path)
        if not submission_folder:
            submission_folder = COMPLETED_WITHOUT_FOLDER
            
        template_name = template_map.get(sub.template_id, "Unknown") if sub.template_id else "Unknown"
        result_folder_path = "" if submission_folder == COMPLETED_WITHOUT_FOLDER else submission_folder
            
        quality = quality_map.get(sub.id)
        changed_field_count = int(getattr(quality, "changed_field_count", 0) or 0)
        is_error_report = bool(getattr(quality, "is_error_report", False))
        return {
            "id": sub.id,
            "serial_number": (current_page - 1) * page_size + index + 1,
            "created_at": (sub.created_at + timedelta(hours=7)).strftime("%Y-%m-%d %H:%M:%S") if sub.created_at else "",
            "template": template_name,
            "template_id": sub.template_id,
            "pdf_filename": data_dict.get("_pdf_filename", ""),
            "pdf_relative_path": data_dict.get("_pdf_relative_path", ""),
            "folder_path": result_folder_path,
            "folder_name": "Thư mục gốc" if result_folder_path == "__ROOT__" else result_folder_path.rstrip("/").rsplit("/", 1)[-1] if result_folder_path else "",
            "is_checked": sub.is_checked,
            "status": sub.status,
            "has_errors": bool(data_dict.get("_wrong_sections", [])),
            "quality": {
                "has_review_changes": changed_field_count > 0,
                "changed_field_count": changed_field_count,
                "visible_field_count": int(getattr(quality, "visible_field_count", 0) or 0),
                "is_error_report": is_error_report,
            },
            "creator_name": user_map.get(sub.created_by_user_id, "Unknown"),
            "reviewer_user_id": assignment_map.get(sub.id),
            "reviewer_name": user_map.get(assignment_map.get(sub.id), "Chưa phân công"),
            "reviewer_assigned": assignment_map.get(sub.id) is not None,
            "is_reviewer_assigned": assignment_map.get(sub.id) is not None,
        }

    @staticmethod
    def get_paginated_submissions_payload(
        db: Session,
        current_user: dict,
        template_id: int | None,
        start_date: str | None,
        end_date: str | None,
        status: str | None,
        folder_path: str | None,
        page: int,
        page_size: int,
        duplicate_only: bool = False,
        mine: bool = False,
        group_by_folder: bool = False,
    ) -> dict:
        repository = SubmissionRepository(db)
        # ``mine`` lets an admin who enters data (BA 3.3) list only the reports
        # of their own assignment, exactly like other input users.
        list_everything = current_user["role"] == "admin" and not mine
        folder_totals = None
        if group_by_folder and not list_everything:
            submissions, total, total_pages, current_page, first_item, folder_totals = (
                SubmissionService._paginate_input_user_by_folder(
                    db,
                    user_id=current_user["id"],
                    status=status,
                    template_id=template_id,
                    start_date=start_date,
                    end_date=end_date,
                    folder_path=folder_path,
                    page=page,
                    page_size=page_size,
                    duplicate_only=duplicate_only,
                )
            )
        elif list_everything:
            submissions, total, total_pages, current_page = repository.paginate(
                owner_id=None,
                status=status,
                template_id=template_id,
                start_date=start_date,
                end_date=end_date,
                folder_path=folder_path,
                page=page,
                page_size=page_size,
                duplicate_only=duplicate_only,
            )
        else:
            submissions, total, total_pages, current_page = (
                repository.paginate_for_input_user(
                    user_id=current_user["id"],
                    status=status,
                    template_id=template_id,
                    start_date=start_date,
                    end_date=end_date,
                    folder_path=folder_path,
                    page=page,
                    page_size=page_size,
                    duplicate_only=duplicate_only,
                )
            )

        document_metadata, assignment_map, user_map, template_map, quality_map = SubmissionService._fetch_submission_relations(submissions, db)
            
        results = [
            SubmissionService._build_submission_response(
                sub, index, current_page, page_size,
                document_metadata, assignment_map, user_map, template_map, quality_map
            )
            for index, sub in enumerate(submissions)
        ]

        unread_submission_ids = (
            SubmissionReviewHistoryRepository(db).unread_submission_ids(
                current_user["id"]
            )
            if not list_everything
            else set()
        )
        for result in results:
            result["quality"]["is_unread"] = result["id"] in unread_submission_ids
        # V1: tên dự án của từng bản nhập, để "Hồ sơ đã nhập" tách thư mục theo dự án
        # (hai dự án có cùng đường dẫn 2020/001/01 không bị gộp làm một).
        project_names = project_names_for_folders(db, [sub.folder_path for sub in submissions])
        for sub, result in zip(submissions, results):
            result["project_id"] = project_id_of_folder(sub.folder_path)
            result["project_name"] = project_names.get(sub.folder_path)
            
        if folder_totals is None:
            first_item = (current_page - 1) * page_size + 1 if total else 0
        payload = {
            "status": "ok",
            "data": results,
            "unread_review_count": len(unread_submission_ids),
            "pagination": {
                "page": current_page,
                "page_size": page_size,
                "total": total,
                "total_pages": total_pages,
                "from": first_item,
                "to": first_item + len(results) - 1 if results else 0,
            },
        }
        if folder_totals is not None:
            payload["folder_totals"] = folder_totals
        return payload

    @staticmethod
    def _paginate_input_user_by_folder(
        db: Session,
        *,
        user_id: int,
        status: str | None,
        template_id: int | None,
        start_date: str | None,
        end_date: str | None,
        folder_path: str | None,
        page: int,
        page_size: int,
        duplicate_only: bool = False,
    ):
        """SN5: trang "Hồ sơ đã nhập" chia trang theo thư mục hồ sơ, không cắt một thư mục ra hai trang.

        Mỗi trang gồm các thư mục trọn vẹn (mới nhập gần nhất trước), tối đa ``page_size`` bản nhập; một thư mục
        lớn hơn ``page_size`` chiếm riêng một trang. Kèm tổng số thật của từng thư mục trên trang.
        Khóa thư mục giống giao diện (submissionGroupOf): "<id dự án>::<thư mục chứa PDF>" hoặc chỉ thư mục.
        """
        repository = SubmissionRepository(db)
        rows = repository.list_input_user_rows(
            user_id=user_id,
            status=status,
            template_id=template_id,
            start_date=start_date,
            end_date=end_date,
            folder_path=folder_path,
            duplicate_only=duplicate_only,
        )
        metadata = DocumentRepository(db).metadata_map({
            document_id for _id, _status, _folder, document_id in rows if document_id is not None
        })
        paths: dict[int, str] = {}
        missing_path_ids = []
        for submission_id, _status, _folder, document_id in rows:
            relative_path = (metadata.get(document_id) or {}).get("relative_path")
            if relative_path:
                paths[submission_id] = str(relative_path)
            else:
                missing_path_ids.append(submission_id)
        for submission in repository.list_by_ids(missing_path_ids):
            try:
                data = json.loads(submission.data_json or "{}")
            except (TypeError, ValueError):
                data = {}
            paths[submission.id] = str((data if isinstance(data, dict) else {}).get("_pdf_relative_path") or "")

        groups: dict[str, dict] = {}
        for submission_id, submission_status, submission_folder, document_id in rows:
            key = submission_group_key(project_id_of_folder(submission_folder), paths.get(submission_id))
            group = groups.setdefault(key, {"ids": [], "documents": set(), "draft_ids": []})
            group["ids"].append(submission_id)
            if document_id is not None:
                group["documents"].add(document_id)
            if submission_status == "draft":
                group["draft_ids"].append(submission_id)

        pages: list[list[str]] = []
        size = 0
        for key, group in groups.items():
            count = len(group["ids"])
            if pages and size + count <= page_size:
                pages[-1].append(key)
                size += count
            else:
                pages.append([key])
                size = count
        total = len(rows)
        total_pages = max(1, len(pages))
        current_page = min(page, total_pages)
        page_keys = pages[current_page - 1] if pages else []
        before = sum(len(groups[key]["ids"]) for keys in pages[:current_page - 1] for key in keys)
        first_item = before + 1 if page_keys else 0
        page_ids = [submission_id for key in page_keys for submission_id in groups[key]["ids"]]
        by_id = {submission.id: submission for submission in repository.list_by_ids(page_ids)}
        submissions = [by_id[submission_id] for submission_id in page_ids if submission_id in by_id]
        folder_totals = {
            key: {
                "submissions": len(groups[key]["ids"]),
                "documents": len(groups[key]["documents"]),
                "drafts": len(groups[key]["draft_ids"]),
                "draft_ids": groups[key]["draft_ids"],
            }
            for key in page_keys
        }
        return submissions, total, total_pages, current_page, first_item, folder_totals

