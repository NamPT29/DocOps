import json
from urllib.parse import quote

from fastapi import HTTPException

from server.models import (
    AssignedDocument,
    AssignedDocumentFolder,
    AssignedDocumentPath,
    AssignedDocumentReviewAssignment,
)
from server.repositories.project_repository import ProjectRepository
from server.repositories.project_workspace_repository import ProjectWorkspaceRepository
from server.repositories.template_repository import TemplateRepository
from server.services.dossier_assignment_service import dossier_folder_key, dossier_users_for_sync


def _project_folder_group(project_id, case_key):
    normalized_case_key = str(case_key or "__ROOT__").replace("\\", "/").strip("/")
    return f"project/{project_id}/{normalized_case_key or '__ROOT__'}"


def project_id_of_folder(folder_path):
    """Số dự án trong đường dẫn thư mục "project/<id>/<hộp>" của dự án; None nếu không phải thư mục dự án."""
    parts = str(folder_path or "").replace("\\", "/").strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "project" and parts[1].isdigit():
        return int(parts[1])
    return None


def project_names_for_folders(db, folder_paths):
    """{đường dẫn: tên dự án} cho các thư mục thuộc dự án (V1: cây thư mục hiện tên dự án, không hiện "project/3")."""
    ids = {project_id_of_folder(path) for path in folder_paths}
    ids.discard(None)
    names = ProjectRepository(db).names_by_ids(ids)
    result = {}
    for path in folder_paths:
        name = names.get(project_id_of_folder(path))
        if name:
            result[path] = name
    return result


def _document_workflow_status(asset_status, submission_statuses):
    if asset_status != "active":
        return asset_status
    return "completed" if submission_statuses else "pending"


def sync_project_assets_to_documents(db, *, project_id):
    repository = ProjectWorkspaceRepository(db)
    project = repository.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    rows = repository.list_assets_with_cases(project_id)
    # XH2: ai nhập / ai kiểm một PDF lấy theo bộ hồ sơ chứa PDF (dossier_assignments), không theo cột của hộp.
    folder_key_by_asset = {
        asset.id: dossier_folder_key(asset.relative_path, case_row.case_key)
        for asset, case_row in rows
    }
    folder_keys_by_case = {}
    for asset, case_row in rows:
        if asset.status == "active":
            folder_keys_by_case.setdefault(case_row.id, set()).add(folder_key_by_asset[asset.id])
    dossier_users = dossier_users_for_sync(
        db,
        project_id=project_id,
        cases_by_id={case_row.id: case_row for _asset, case_row in rows},
        folder_keys_by_case=folder_keys_by_case,
    )
    linked_document_ids = {
        asset.assigned_document_id
        for asset, _case_row in rows
        if asset.assigned_document_id is not None
    }
    statuses_by_document = repository.submission_statuses_by_document(linked_document_ids)
    documents_by_id = repository.documents_by_ids(linked_document_ids)
    paths_by_document = repository.document_paths_by_ids(linked_document_ids)
    folders_by_document = repository.document_folders_by_ids(linked_document_ids)
    review_assignments_by_document = (
        repository.document_review_assignments_by_ids(linked_document_ids)
    )
    created = 0
    updated = 0

    for asset, case_row in rows:
        folder_key = folder_key_by_asset[asset.id]
        input_user_id = dossier_users.get((case_row.id, folder_key, "input"))
        reviewer_user_id = dossier_users.get((case_row.id, folder_key, "reviewer"))
        document = documents_by_id.get(asset.assigned_document_id)
        if asset.assigned_document_id is not None and document is None:
            asset.assigned_document_id = None

        if document is None and asset.status == "active":
            document = repository.add_document(
                AssignedDocument(
                    original_filename=asset.original_filename,
                    uuid_filename=asset.storage_filename,
                    assigned_to_user_id=input_user_id,
                    template_id=project.template_id,
                    status="pending",
                )
            )
            db.flush()
            asset.assigned_document_id = document.id
            statuses_by_document[document.id] = []
            documents_by_id[document.id] = document
            created += 1

        if document is None:
            continue

        document.original_filename = asset.original_filename
        document.uuid_filename = asset.storage_filename
        document.assigned_to_user_id = input_user_id
        document.template_id = project.template_id
        document.status = _document_workflow_status(
            asset.status,
            statuses_by_document.get(document.id, []),
        )

        path = paths_by_document.get(document.id)
        if path:
            path.relative_path = asset.relative_path
        else:
            path = repository.add_document_path(
                AssignedDocumentPath(
                    document_id=document.id,
                    relative_path=asset.relative_path,
                    upload_id=f"project-asset-{asset.id}",
                )
            )
            paths_by_document[document.id] = path

        folder_group = _project_folder_group(project.id, case_row.case_key)
        folder = folders_by_document.get(document.id)
        if folder:
            folder.folder_group = folder_group
        else:
            folder = repository.add_document_folder(
                AssignedDocumentFolder(
                    document_id=document.id,
                    folder_group=folder_group,
                )
            )
            folders_by_document[document.id] = folder

        review_assignment = review_assignments_by_document.get(document.id)
        if reviewer_user_id is None:
            if review_assignment:
                repository.delete_document_review_assignment(review_assignment)
                review_assignments_by_document.pop(document.id, None)
        elif review_assignment:
            review_assignment.reviewer_user_id = reviewer_user_id
        else:
            review_assignment = repository.add_document_review_assignment(
                AssignedDocumentReviewAssignment(
                    document_id=document.id,
                    reviewer_user_id=reviewer_user_id,
                )
            )
            review_assignments_by_document[document.id] = review_assignment
        updated += 1

    db.flush()
    return {"created_documents": created, "updated_documents": updated}


def get_project_workspace(db, *, project_id, current_user):
    repository = ProjectWorkspaceRepository(db)
    project = repository.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    if (
        current_user.get("role") != "admin"
        and not repository.user_is_active_member(project_id, current_user["id"])
    ):
        raise HTTPException(status_code=403, detail="Bạn không thuộc dự án này")

    try:
        schema = json.loads(project.form_schema_json_snapshot or "[]")
    except (TypeError, ValueError):
        schema = []
    try:
        config = json.loads(project.template_config_json_snapshot or "{}")
    except (TypeError, ValueError):
        config = {}
    if not isinstance(config, dict):
        config = {}

    template = TemplateRepository(db).get(project.template_id)
    if template:
        try:
            current_template_config = json.loads(template.config_json or "{}")
        except (TypeError, ValueError):
            current_template_config = {}
        if isinstance(current_template_config, dict):
            # Keep the project snapshot as a fallback, but always let the
            # template's current configuration win. Backend validation also
            # reads the current template, so the workspace must use the same
            # required/hidden/readonly/path rules.
            config.update(current_template_config)

    rows = repository.list_input_workspace_assets(project.id, current_user["id"])
    document_ids = {
        document.id
        for _asset, _case_row, _report, document in rows
        if document is not None
    }
    submission_statuses = repository.submission_statuses_by_document(document_ids)
    submission_ids = repository.latest_submission_ids_by_document(document_ids)
    files = []
    for asset, case_row, report, document in rows:
        files.append({
            "name": asset.original_filename,
            "url": f"/api/files/{quote(asset.storage_filename, safe='')}",
            "uuid": asset.storage_filename,
            "relative_path": asset.relative_path,
            "folder_group": _project_folder_group(project.id, case_row.case_key),
            "case_id": case_row.id,
            "case_name": case_row.display_name,
            "report_unit_id": report.id,
            "report_name": report.display_name,
            "template_id": project.template_id,
            "template_name": project.template_name_snapshot,
            "entered": bool(
                document is not None
                and submission_statuses.get(document.id)
            ),
            "submission_id": submission_ids.get(document.id) if document is not None else None,
        })

    return {
        "project": {
            "id": project.id,
            "name": project.name,
            "template_id": project.template_id,
            "template_name": project.template_name_snapshot,
        },
        "schema": schema,
        "config": config,
        "files": files,
    }
