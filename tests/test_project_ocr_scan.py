"""Quét OCR trước cả dự án (DEMO-OCR): chỉ PDF chưa nhập, dừng / chạy lại, người nhập dùng ngay kết quả đã quét."""
import hashlib
import json

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

from server.database import get_utc_now
from server.models import (
    AssignedDocument,
    DossierAssignment,
    Project,
    ProjectCase,
    ProjectDocumentAsset,
    ProjectPolicy,
    ProjectReportUnit,
    Submission,
    Template,
    User,
)
from server.repositories.dossier_assignment_repository import DossierAssignmentRepository
from server.routers import projects, submissions
from server.routers.auth import get_admin_user
from server.routers.project_access import get_project_input_member
from server.services import document_ocr_service, project_ocr_scan_service as scan, signer_service
from server.services.dossier_assignment_service import project_dossiers

ADMIN = {"id": 1, "username": "admin", "full_name": "Admin", "role": "admin", "session_id": "s"}


@pytest.fixture()
def world(db, tmp_path, monkeypatch):
    storage = tmp_path / "kho"
    storage.mkdir()
    monkeypatch.setenv("PDF_STORAGE_PATH", str(storage))
    monkeypatch.setenv("OCR_SCAN_DIR", str(tmp_path / "ocr_scan"))
    monkeypatch.setattr(submissions, "PDF_STORAGE_PATH", str(storage))
    monkeypatch.setattr(submissions, "enforce_heavy_api_rate_limit", lambda *_a, **_k: None)
    monkeypatch.setattr(scan, "PAUSE_SECONDS", 0)
    monkeypatch.setattr(scan, "engine_key", lambda: state["engine"])
    monkeypatch.setattr(signer_service, "signer_for_document", lambda _db, **_k: ("", False))
    admin = User(username="admin", password="x", role="admin")
    template = Template(name="T", filename="t.xlsx")
    db.add_all([admin, template])
    db.flush()
    project = Project(name="DA", root_folder_name="Goc", template_id=template.id, template_name_snapshot="T",
                      template_filename_snapshot="t.xlsx", form_schema_json_snapshot="[]", case_level=2,
                      report_mode="pdf", created_by_user_id=admin.id, status="new")
    db.add(project)
    db.flush()
    case_row = ProjectCase(project_id=project.id, case_key="2006/0001", display_name="0001")
    db.add(case_row)
    db.flush()
    report = ProjectReportUnit(project_id=project.id, case_id=case_row.id, report_key="2006/0001", display_name="0001")
    db.add_all([report, ProjectPolicy(project_id=project.id, organ_code="H01")])
    db.flush()
    assets = {}
    for name in ("BIA.pdf", "1.pdf", "2.pdf", "3.pdf", "da_nhap.pdf"):
        content = b"%PDF-1.4 " + name.encode()
        (storage / f"u-{name}").write_bytes(content)
        document = AssignedDocument(original_filename=name, uuid_filename=f"u-{name}", assigned_to_user_id=admin.id)
        db.add(document)
        db.flush()
        assets[name] = ProjectDocumentAsset(
            project_id=project.id, case_id=case_row.id, report_unit_id=report.id, assigned_document_id=document.id,
            relative_path=f"2006/0001/{name}", normalized_relative_path=f"2006/0001/{name}".casefold(),
            original_filename=name, storage_filename=f"u-{name}", byte_size=len(content), status="active",
            content_sha256=hashlib.sha256(content).hexdigest())
        db.add(assets[name])
        if name == "da_nhap.pdf":
            db.add(Submission(template_id=template.id, assigned_document_id=document.id, status="draft", data_json="{}"))
    db.commit()

    state = {"db": db, "id": project.id, "assets": assets, "read": [], "engine": "v4", "storage": storage, "factory": sessionmaker(bind=db.get_bind()),
             "on_read": lambda name: None}

    def fake_ocr(path, *, from_image=False, signer=False):
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        state["read"].append((name, from_image, signer))
        state["on_read"](name)
        return {"pipeline": "p", "method": "tesseract", "seconds": 0.1, "raw": "TOÀN VĂN", "page_confidence": None,
                "fields": {"code": f"so-{name}"}, "field_confidence": {}, "signer_candidates": []}

    monkeypatch.setattr(document_ocr_service, "recognize_document", fake_ocr)
    return state


def run(world):
    scan.start_scan(world["db"], project_id=world["id"], current_user=ADMIN, session_factory=world["factory"],
                    runner=scan.run_scan)
    return scan.read_scan(world["id"])


def add_dossier(world, folder, names, holder=None):
    """Thêm một bộ hồ sơ vào hộp; ``holder``: người nhập đang giữ."""
    db, first = world["db"], world["assets"]["1.pdf"]
    for name in names:
        document = AssignedDocument(original_filename=name, uuid_filename=f"u-{folder}-{name}",
                                    assigned_to_user_id=holder)
        db.add(document)
        db.flush()
        path = f"2006/0001/{folder}/{name}"
        db.add(ProjectDocumentAsset(
            project_id=world["id"], case_id=first.case_id, report_unit_id=first.report_unit_id,
            assigned_document_id=document.id, relative_path=path, normalized_relative_path=path.casefold(),
            original_filename=name, storage_filename=f"u-{folder}-{name}", byte_size=1, status="active",
            content_sha256=hashlib.sha256(path.encode()).hexdigest()))
    if holder:
        give(world, folder, holder)
    db.commit()


def give(world, folder, user_id):
    """Giao bộ hồ sơ cho người nhập như "Xin hồ sơ mới" (dòng phân công + văn bản đứng tên người đó)."""
    db = world["db"]
    now = get_utc_now()
    asset = db.query(ProjectDocumentAsset).filter(ProjectDocumentAsset.relative_path.like(f"2006/0001/{folder}/%")).first()
    dossier = next(item for key, item in project_dossiers(DossierAssignmentRepository(db).active_assets(world["id"])).items()
                   if asset.assigned_document_id in item["all_document_ids"])
    db.add(DossierAssignment(project_id=world["id"], case_id=dossier["case_id"], folder_key=dossier["folder_key"],
                             role="input", user_id=user_id, assigned_at=now))
    db.query(AssignedDocument).filter(AssignedDocument.id.in_(dossier["all_document_ids"])).update(
        {"assigned_to_user_id": user_id})
    db.commit()


def suggest(world, name, from_image=False):
    return submissions.api_recognize_document(f"u-{name}", from_image=from_image, current_user=ADMIN, db=world["db"])["data"]


def test_scan_reads_only_pdfs_not_entered_and_creates_no_submission(world):
    before = world["db"].query(Submission).count()
    job = run(world)
    assert [name for name, _image, _signer in world["read"]] == ["u-1.pdf", "u-2.pdf", "u-3.pdf"], "bỏ bìa và file đã nhập"
    assert all(signer for _name, _image, signer in world["read"])
    assert (job["state"], job["files_total"], job["files_done"], job["files_read"], job["error_count"]) == ("done", 3, 3, 3, 0)
    assert world["db"].query(Submission).count() == before
    saved = "".join(path.read_text(encoding="utf-8") for path in scan.scan_dir().rglob("*.json"))
    assert "TOÀN VĂN" not in saved, "không lưu toàn văn trang đầu"


def test_suggestion_uses_the_scan_but_reread_from_image_does_not(world):
    run(world)
    world["read"].clear()
    data = suggest(world, "2.pdf")
    assert data["fields"]["code"] == "so-u-2.pdf" and world["read"] == [], "có sẵn thì không đọc lại"
    assert data["read_mode"] == "text_layer" and "raw" not in data
    suggest(world, "2.pdf", from_image=True)
    assert world["read"] == [("u-2.pdf", True, True)]


def test_replaced_pdf_or_other_engine_or_other_mode_is_read_again(world):
    run(world)
    world["read"].clear()
    world["assets"]["1.pdf"].content_sha256 = "f" * 64
    world["db"].commit()
    suggest(world, "1.pdf")
    assert [name for name, *_ in world["read"]] == ["u-1.pdf"], "PDF đã thay nội dung"

    world["read"].clear()
    world["db"].query(ProjectPolicy).update({"ocr_read_mode": "image"})
    world["db"].commit()
    suggest(world, "2.pdf")
    assert world["read"] == [("u-2.pdf", True, True)], "đổi cách đọc"

    world["read"].clear()
    world["engine"] = "v4+vietocr"
    world["db"].query(ProjectPolicy).update({"ocr_read_mode": "text_layer"})
    world["db"].commit()
    suggest(world, "3.pdf")
    assert [name for name, *_ in world["read"]] == ["u-3.pdf"], "đổi bộ đọc"


def test_someone_without_access_gets_403_even_when_scanned(world):
    run(world)
    other = {**ADMIN, "id": 99, "username": "nv", "role": "user"}
    with pytest.raises(HTTPException) as refused:
        submissions.api_recognize_document("u-1.pdf", from_image=False, current_user=other, db=world["db"])
    assert refused.value.status_code == 403


def test_stop_then_run_again_skips_files_already_read(world):
    world["on_read"] = lambda name: scan.stop_scan(world["id"]) if name == "u-1.pdf" else None
    job = run(world)
    assert (job["state"], job["files_done"]) == ("stopped", 1)
    world["on_read"] = lambda name: None
    job = run(world)
    assert [name for name, *_ in world["read"]] == ["u-1.pdf", "u-2.pdf", "u-3.pdf"], "file đã đọc không đọc lại"
    assert (job["state"], job["files_reused"], job["files_read"]) == ("done", 1, 2)
    with pytest.raises(HTTPException) as idle:
        scan.stop_scan(world["id"])
    assert idle.value.status_code == 409


def test_one_bad_pdf_does_not_stop_the_scan(world):
    def broken(name):
        if name == "u-2.pdf":
            raise ValueError("bad pdf")

    world["on_read"] = broken
    job = run(world)
    assert (job["state"], job["files_done"], job["files_read"], job["error_count"]) == ("done", 3, 2, 1)
    assert job["errors"] == ["2006/0001/2.pdf"]


def test_missing_ocr_library_is_reported_and_lock_released(world):
    def missing(_name):
        raise ImportError("tesserocr")

    world["on_read"] = missing
    assert run(world)["message"] == "Máy chủ chưa cài bộ nhận dạng OCR"
    world["on_read"] = lambda name: None
    assert run(world)["state"] == "done", "khóa đã nhả nên chạy lại được"


def test_second_start_is_refused_while_running(world):
    seen = []

    def start_again(_name):
        with pytest.raises(HTTPException) as busy:
            scan.start_scan(world["db"], project_id=world["id"], current_user=ADMIN, session_factory=world["factory"],
                    runner=scan.run_scan)
        seen.append((busy.value.status_code, busy.value.detail))

    world["on_read"] = start_again
    assert run(world)["state"] == "done"
    assert seen == [(409, scan.BUSY_MESSAGE)] * 3


def test_nothing_to_scan_and_unknown_project(world):
    for asset in world["assets"].values():
        asset.status = "deleted"
    world["db"].commit()
    with pytest.raises(HTTPException) as empty:
        run(world)
    assert (empty.value.status_code, empty.value.detail) == (409, scan.EMPTY_MESSAGE)
    with pytest.raises(HTTPException) as unknown:
        scan.start_scan(world["db"], project_id=999, current_user=ADMIN, session_factory=world["factory"],
                    runner=scan.run_scan)
    assert unknown.value.status_code == 404


def test_restart_marks_dead_scan_and_delete_removes_results(world, monkeypatch):
    run(world)
    path = scan.scan_dir() / f"project_{world['id']}.json"
    path.write_text(json.dumps({**scan.read_scan(world["id"]), "state": "running", "pid": 123}), encoding="utf-8")
    monkeypatch.setattr(scan, "_process_is_running", lambda _pid: False)
    assert scan.fail_stale_scans() == 1
    assert scan.read_scan(world["id"])["state"] == "error"
    monkeypatch.setattr(projects, "delete_project", lambda _db, *, project_id: {"id": project_id})
    projects.api_delete_project(world["id"], current_user=ADMIN, db=world["db"])
    assert not list(scan.scan_dir().rglob("*.json")), "xóa dự án thì xóa cả kết quả quét"


def test_routes_are_admin_only_and_start_in_background(world, monkeypatch):
    routes = [route for route in projects.router.routes if route.path.endswith("/ocr-scan")]
    assert sorted(method for route in routes for method in route.methods) == ["DELETE", "GET", "POST"]
    assert all(get_admin_user in [d.call for d in route.dependant.dependencies] for route in routes)
    started = []
    monkeypatch.setattr(scan.threading.Thread, "start", lambda self: started.append(self.name))
    data = projects.api_start_project_ocr_scan(world["id"], current_user=ADMIN, db=world["db"])["data"]
    assert data["state"] == "queued" and started == [f"ocr-scan-{world['id']}"]
    assert projects.api_get_project_ocr_scan(world["id"], current_user=ADMIN)["data"]["files_total"] == 3
    projects.api_stop_project_ocr_scan(world["id"], current_user=ADMIN)
    assert (scan.scan_dir() / f"project_{world['id']}.stop").exists()


def test_scan_follows_the_order_dossiers_are_handed_out(world):
    """Bộ được giao trước phải quét trước: 2 đứng trước 10 (xếp theo chữ thì ngược lại)."""
    add_dossier(world, "10", ["1.pdf"])
    add_dossier(world, "2", ["10.pdf", "9.pdf"])
    run(world)
    order = [name for name, *_ in world["read"] if name.count("-") == 2]
    assert order == ["u-2-9.pdf", "u-2-10.pdf", "u-10-1.pdf"]


def test_assigned_dossier_is_not_scanned(world):
    add_dossier(world, "2", ["1.pdf"], holder=7)
    add_dossier(world, "3", ["1.pdf"])
    job = run(world)
    names = [name for name, *_ in world["read"]]
    assert "u-2-1.pdf" not in names and "u-3-1.pdf" in names
    assert job["files_total"] == 4


def test_dossier_taken_while_scanning_is_skipped_from_then_on(world):
    add_dossier(world, "2", ["1.pdf", "2.pdf", "3.pdf"])
    add_dossier(world, "3", ["1.pdf"])
    world["on_read"] = lambda name: give(world, "2", 7) if name == "u-2-1.pdf" else None
    job = run(world)
    names = [name for name, *_ in world["read"]]
    assert "u-2-1.pdf" in names and "u-2-2.pdf" not in names and "u-2-3.pdf" not in names
    assert names[-1] == "u-3-1.pdf", "bộ chưa giao vẫn quét tiếp"
    assert (job["state"], job["files_assigned"], job["files_done"]) == ("done", 2, job["files_total"])


def test_every_dossier_assigned_or_entered_reports_no_more_dossiers(world):
    for name in ("1.pdf", "2.pdf", "3.pdf"):
        world["assets"][name].status = "deleted"
    add_dossier(world, "2", ["1.pdf"], holder=7)
    with pytest.raises(HTTPException) as empty:
        run(world)
    assert empty.value.status_code == 409
    assert "hết hồ sơ để quét" in empty.value.detail
    assert world["read"] == []


def test_holder_receives_what_was_scanned_before_the_dossier_was_taken(world):
    """Lỗi người dùng gặp: quét dở rồi dừng, nhân viên nhận bộ mà không thấy file nào đã quét."""
    add_dossier(world, "2", ["1.pdf", "2.pdf"])
    world["on_read"] = lambda name: scan.stop_scan(world["id"]) if name == "u-2-1.pdf" else None
    assert run(world)["state"] == "stopped"
    give(world, "2", 7)
    data = scan.suggestions_for_user(world["db"], project_id=world["id"], user_id=7)
    assert data["files_total"] == 2 and list(data["suggestions"]) == ["u-2-1.pdf"]
    item = data["suggestions"]["u-2-1.pdf"]
    assert item["fields"] == {"code": "so-u-2-1.pdf", "signer": ""} and item["method"] == "tesseract"
    assert scan.suggestions_for_user(world["db"], project_id=world["id"], user_id=8) == {"files_total": 0, "suggestions": {}}

    document = world["db"].query(AssignedDocument).filter_by(uuid_filename="u-2-1.pdf").one()
    world["db"].add(Submission(assigned_document_id=document.id, status="draft", data_json="{}",
                               template_id=world["db"].query(Template).first().id))
    world["db"].commit()
    data = scan.suggestions_for_user(world["db"], project_id=world["id"], user_id=7)
    assert data == {"files_total": 1, "suggestions": {}}, "file đã nhập không gợi ý lại"


def test_suggestions_match_signers_already_entered(world):
    from collections import Counter

    import server.services.signer_service as signers

    add_dossier(world, "2", ["1.pdf"])
    original = document_ocr_service.recognize_document
    document_ocr_service.recognize_document = lambda *a, **k: {**original(*a, **k), "signer_candidates": ["Chi Liêm"]}
    try:
        run(world)
    finally:
        document_ocr_service.recognize_document = original
    give(world, "2", 7)
    known, signers.known_signers = signers.known_signers, lambda _db, *, document_id: Counter({"Trần Chí Liêm": 3})
    try:
        data = scan.suggestions_for_user(world["db"], project_id=world["id"], user_id=7)
    finally:
        signers.known_signers = known
    assert data["suggestions"]["u-2-1.pdf"]["fields"]["signer"] == "Trần Chí Liêm"


def test_suggestion_route_is_for_input_members_and_their_own_files(world):
    route = next(r for r in projects.router.routes if r.path.endswith("/ocr-scan/suggestions"))
    assert get_project_input_member in [d.call for d in route.dependant.dependencies]
    add_dossier(world, "2", ["1.pdf"])
    run(world)
    give(world, "2", 7)
    mine = projects.api_get_my_ocr_scan_suggestions(world["id"], current_user={**ADMIN, "id": 7, "role": "user"}, db=world["db"])
    assert list(mine["data"]["suggestions"]) == ["u-2-1.pdf"]
