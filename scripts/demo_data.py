"""Dựng dữ liệu demo giả lập để trình bày đồ án, trong một thư mục riêng.

    python scripts/demo_data.py seed  D:\\docops-demo     # dựng dữ liệu (chỉ chạy trên thư mục mới)
    python scripts/demo_data.py serve D:\\docops-demo     # chạy máy chủ trên dữ liệu demo

Mọi thứ nằm trong thư mục đã chọn: cơ sở dữ liệu SQLite, kho PDF, thư mục bàn giao. Không đụng tới cơ sở dữ liệu thật trong file .env.
Toàn bộ dữ liệu là giả lập, không có thông tin khách hàng.
"""
import argparse
import getpass
import hashlib
import io
import json
import os
import shutil
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TEMPLATE_FILE = "Mau_Ho_So_Van_Ban.xlsx"
# Mẫu biểu mẫu lấy từ docs/standards (có trong Git); templates/ bị .gitignore nên máy mới không có.
TEMPLATE_SOURCE = REPO / "docs" / "standards" / TEMPLATE_FILE
USERS = (
    ("admin", "Quản trị demo", "admin"),
    ("nva", "Nhân viên A", "user"),
    ("nvb", "Nhân viên B", "user"),
)
CATALOG_HEADER = (
    "STT", "Mã phông", "Tên phông", "Mục lục số", "Năm", "Hộp số", "Hồ sơ số", "Tiêu đề hồ sơ",
    "Thời gian bắt đầu", "Thời gian kết thúc", "Thời hạn bảo quản", "Số tờ",
)
# Mọi hộp demo nằm trong thư mục năm 2020 (<Năm>/<Hộp>/<Hồ sơ>, QC-16).
DEMO_YEAR = 2020
# {hộp: {số hồ sơ: số tờ}}. Số hồ sơ đánh LIÊN TỤC trong năm, không lặp lại ở hộp khác:
# mã hồ sơ là {Mã cơ quan}.{Năm}.{Số hồ sơ} (QC-03), không có số hộp, nên số lặp lại thì trùng mã và không đóng gói được.
CORE_BOXES = {
    1: {1: 2, 2: 2, 3: 3},   # hộp 1: có mục lục, chờ tải PDF (bộ tải lên: bo_tai_len/DEMO_LOI)
    2: {4: 2, 5: 2, 6: 2},   # hộp 2: có mục lục, chờ tải PDF
    3: {7: 2, 8: 2},         # hộp 3: đã tải PDF, đã giao nhập liệu cho Nhân viên A
}
HANDOVER_BOXES = {1: {1: 2}}
# Bộ tải lên để demo tạo dự án mới từ thư mục PDF + mục lục (kịch bản bước 3–13).
KIT_DIR = "bo_tai_len"
KIT_ROOT = "PHONG_DEMO"
KIT_YEAR = 2021
KIT_BOXES = {1: {1: 2, 2: 1}, 2: {3: 1}}      # {hộp: {số hồ sơ: số văn bản}}
KIT_CORE_BOX = 1                              # bộ cập nhật PDF cho hộp 1 của "DEMO – Phần lõi"


def configure_environment(root: Path) -> None:
    folders = {
        "PDF_STORAGE_PATH": "kho_pdf",
        "TEMPLATE_STORAGE_PATH": "templates",
        "DOCUMENT_SOURCE_ROOT": "nguon_pdf",
        "HANDOVER_DIR": "ban_giao",
        "EXPORT_WORK_DIR": "xuat",
        "LOG_DIR": "logs",
    }
    for key, name in folders.items():
        path = root / name
        path.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(path)
    os.environ["DATABASE_URL"] = f"sqlite:///{(root / 'demo.sqlite3').as_posix()}"
    os.environ["APP_ENV"] = "development"
    os.environ["REDIS_URL"] = ""
    os.environ.setdefault("SECRET_KEY", hashlib.sha256(str(root).encode()).hexdigest())
    sys.path.insert(0, str(REPO))
    os.chdir(REPO)


def pdf_page_bytes(lines) -> bytes:
    """Một trang A4 có vài dòng chữ ASCII."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    ops = ["BT /F1 14 Tf 72 770 Td"]
    for index, line in enumerate(lines):
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(("" if index == 0 else "0 -22 Td ") + f"({safe}) Tj")
    ops.append("ET")
    stream = DecodedStreamObject()
    stream.set_data("\n".join(ops).encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def dossier_files(box, dossier, sheets):
    """Mỗi tờ một file PDF một trang. Trả {tên file: bytes}."""
    return {
        f"{sheet}.pdf": pdf_page_bytes(
            [f"VAN BAN GIA LAP - HOP {box} - HO SO {dossier} - TO {sheet}",
             "So: 12/CV-DEMO", "Ngay 20 thang 03 nam 2020",
             "Noi dung minh hoa, khong phai du lieu that."],
        )
        for sheet in range(1, sheets + 1)
    }


def catalog_bytes(boxes, fonds_name, year=DEMO_YEAR) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Muc_luc"
    sheet.append(CATALOG_HEADER)
    stt = 0
    for box, dossiers in boxes.items():
        for dossier, sheets in dossiers.items():
            stt += 1
            sheet.append([stt, "01", fonds_name, "1", year, box, dossier,
                          f"Hồ sơ {dossier} hộp {box} (dữ liệu giả lập)",
                          f"05/01/{year}", f"28/12/{year}", "01", sheets])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def vietnamese_pdfs(count: int, seed: int):
    """count PDF ảnh văn bản hành chính tiếng Việt giả lập (OCR đọc được), hoặc None nếu máy thiếu Pillow/font."""
    try:
        from scripts import make_ocr_samples as samples

        fonts = samples.find_fonts()
        import random

        rng = random.Random(seed)
        result = []
        for index in range(1, count + 1):
            buffer = io.BytesIO()
            samples.render(samples.make_document(rng, index), fonts).convert("RGB").save(
                buffer, "PDF", resolution=samples.DPI)
            result.append(buffer.getvalue())
        return result
    except (ImportError, FileNotFoundError, OSError):
        return None


def write_upload_kit(root: Path) -> dict:
    """Bộ file để tải lên khi demo, đặt sẵn trong <thư mục demo>/bo_tai_len (không cần xếp tay).

    - PHONG_DEMO/<Năm>/<Hộp>/<Hồ sơ>/*.pdf + muc_luc_PHONG_DEMO.xlsx: tạo dự án mới rồi nhập mục lục.
    - DEMO_LOI/2020/1/<Hồ sơ>/1.pdf: "Thêm / cập nhật PDF" cho hộp 1 của dự án "DEMO – Phần lõi".
    """
    kit = root / KIT_DIR
    plan = [(KIT_ROOT, KIT_YEAR, box, dossier, number)
            for box, dossiers in KIT_BOXES.items() for dossier, docs in dossiers.items()
            for number in range(1, docs + 1)]
    plan += [("DEMO_LOI", DEMO_YEAR, KIT_CORE_BOX, dossier, 1) for dossier in CORE_BOXES[KIT_CORE_BOX]]
    images = vietnamese_pdfs(len(plan), seed=3)
    for index, (top, year, box, dossier, number) in enumerate(plan):
        folder = kit / top / str(year) / str(box) / str(dossier)
        folder.mkdir(parents=True, exist_ok=True)
        content = images[index] if images else pdf_page_bytes(
            [f"VAN BAN GIA LAP - HOP {box} - HO SO {dossier} - VAN BAN {number}",
             "Noi dung minh hoa, khong phai du lieu that."])
        (folder / f"{number}.pdf").write_bytes(content)
    sheets = {box: {dossier: docs + 1 for dossier, docs in dossiers.items()} for box, dossiers in KIT_BOXES.items()}
    (kit / f"muc_luc_{KIT_ROOT}.xlsx").write_bytes(catalog_bytes(sheets, "Phông demo", year=KIT_YEAR))
    (kit / "HUONG_DAN.txt").write_text(
        "Bộ file tải lên khi demo (dữ liệu giả lập).\n"
        f"1. Tạo dự án mới: Dự án > Thêm dự án > chọn thư mục {KIT_ROOT}; sau đó Thao tác > Mục lục chỉnh lý > "
        f"chọn muc_luc_{KIT_ROOT}.xlsx.\n"
        "2. Cập nhật PDF cho dự án có sẵn: dòng \"DEMO – Phần lõi\" > Thao tác > Thêm / cập nhật PDF > chọn thư mục DEMO_LOI.\n",
        encoding="utf-8",
    )
    return {"upload_kit": str(kit), "vietnamese_pdf": bool(images), "files": len(plan)}


def seed(root: Path, password: str) -> dict:
    configure_environment(root)
    from sqlalchemy.orm import sessionmaker
    from server.database import engine
    from server.migration_runner import upgrade_database
    from server.models import (
        ProjectCase, ProjectDocumentAsset, ProjectPolicy, Submission, Template, User,
    )
    from server.routers import submissions
    from server.routers.auth import hash_password
    from server.services import arrangement_catalog_service as catalog
    from server.services import entry_qc_service as qc
    from server.services import handover_package_service as package
    from server.services import project_upload_service as upload
    from server.services import workflow_service as workflow
    from server.services.handover_lock_service import lock_project
    from server.services.project_assignment_service import assign_case_input
    from server.services.project_service import create_project

    upgrade_database(engine, base_dir=REPO, adopt_existing=True)
    factory = sessionmaker(bind=engine)
    db = factory()
    if db.query(User).count():
        raise SystemExit("Thư mục này đã có dữ liệu demo. Chọn một thư mục mới.")

    users = {}
    for username, full_name, role in USERS:
        user = User(username=username, full_name=full_name, role=role,
                    account_type="staff", password=hash_password(password))
        db.add(user)
        users[username] = user
    template_dir = Path(os.environ["TEMPLATE_STORAGE_PATH"])
    shutil.copy2(TEMPLATE_SOURCE, template_dir / TEMPLATE_FILE)
    template = Template(name=TEMPLATE_FILE, filename=TEMPLATE_FILE, is_active=True)
    db.add(template)
    db.commit()
    admin, nva, nvb = users["admin"], users["nva"], users["nvb"]
    actor = {u.username: dict(id=u.id, username=u.username, full_name=u.full_name,
                              role=u.role, session_id=f"demo-{u.username}") for u in users.values()}

    def new_project(name, root_folder):
        project = create_project(
            db, name=name, root_folder_name=root_folder, template_id=template.id,
            start_date=None, end_date=None, case_level=2, report_mode="pdf", report_level=None,
            input_user_ids=[nva.id], reviewer_user_ids=[nvb.id], created_by_user_id=admin.id,
        )
        db.add(ProjectPolicy(project_id=project.id, organ_code="DEMO"))
        db.commit()
        workflow.configure_workflow(
            db, project_id=project.id, enabled_stage_keys=list(workflow.engine.STAGES_BY_KEY),
            actor_user_id=admin.id,
        )
        return project

    def import_catalog(project, boxes):
        content = catalog_bytes(boxes, project.name)
        today = date.today()
        token = catalog.preview_catalog(db, project_id=project.id, file_name="muc_luc.xlsx",
                                        content=content, today=today)["plan_token"]
        catalog.import_catalog(db, project_id=project.id, file_name="muc_luc.xlsx", content=content,
                               plan_token=token, actor_user_id=admin.id, today=today)
        cases = db.query(ProjectCase).filter_by(project_id=project.id).order_by(ProjectCase.id).all()
        return dict(zip(boxes, cases))

    def move(project, case, stage, action, who="admin"):
        workflow.transition_case_stage(db, project_id=project.id, case_id=case.id,
                                       stage_key=stage, action=action, actor=actor[who])

    def upload_pdfs(project, box, dossiers):
        files = {}
        for dossier, sheets in dossiers.items():
            for name, content in dossier_files(box, dossier, sheets).items():
                files[f"{DEMO_YEAR}/{box}/{dossier}/{name}"] = content
        items = [{"relative_path": path, "size": len(content), "sha256": hashlib.sha256(content).hexdigest(),
                  "last_modified": "1787247000000"} for path, content in files.items()]
        session = upload.create_or_resume_upload_session(
            db, project_id=project.id, created_by_user_id=admin.id,
            client_session_key=f"demo-{project.id}-{box}", raw_items=items)
        by_path = {f["relative_path"]: f["file_id"] for f in session["files"]}
        for path, content in files.items():
            upload.write_upload_chunk(db, session_id=session["id"], file_id=by_path[path], offset=0, chunk=content)
        upload.finalize_upload_session(db, session_id=session["id"])

    # Dự án 1: phần lõi, các hộp dừng ở những bước khác nhau.
    core = new_project("DEMO – Phần lõi", "DEMO_LOI")
    core_cases = import_catalog(core, CORE_BOXES)
    upload_pdfs(core, 3, CORE_BOXES[3])
    assign_case_input(db, project_id=core.id, case_id=core_cases[3].id, user_id=nva.id, actor_user_id=admin.id)

    # Dự án 2: một hộp đi hết 4 bước, đã đóng gói và khóa bàn giao.
    done = new_project("DEMO – Đã bàn giao", "DEMO_BANGIAO")
    done_case = import_catalog(done, HANDOVER_BOXES)[1]
    upload_pdfs(done, 1, HANDOVER_BOXES[1])
    assign_case_input(db, project_id=done.id, case_id=done_case.id, user_id=nva.id, actor_user_id=admin.id)
    schema = json.loads(done.form_schema_json_snapshot or "[]")
    fields = [f["name"] for group in schema for f in group.get("fields", [])]
    sample = {"col_0": "Hồ sơ 1 hộp 1 (dữ liệu giả lập)", "col_1": "05/01/2020", "col_2": "28/12/2020",
              "col_3": "2", "col_4": "UBND XÃ DEMO", "col_5": "12", "col_6": "CV-DEMO",
              "col_7": "20/03/2020", "col_8": "Công văn", "col_9": "Văn bản giả lập để trình diễn",
              "col_10": "Người ký giả lập"}
    for asset in db.query(ProjectDocumentAsset).filter_by(project_id=done.id).order_by(ProjectDocumentAsset.id):
        values = {name: sample.get(name, "Dữ liệu giả lập") for name in fields}
        values["_pdf_uuid"] = asset.storage_filename
        request = submissions.SubmitRequest(template_id=done.template_id, data=values)
        submissions.api_submit(request, actor["nva"], db)
        sid = db.query(Submission).order_by(Submission.id.desc()).first().id
        lease = submissions.api_claim_submission_view(sid, current_user=actor["nva"], db=db)["lease_token"]
        request.status = "pending_review"
        submissions.api_update_submission(sid, request, lease, actor["nva"], db)
        submissions.api_release_submission_view(sid, current_user=actor["nva"], db=db)
        lease = submissions.api_claim_submission_view(sid, current_user=actor["nvb"], db=db)["lease_token"]
        submissions.api_confirm_submission_review(sid, submissions.ReviewContentRequest(data={}), lease,
                                                  actor["nvb"], db)
    qc.finalize_round1(db, done.id, done_case.id, actor["admin"])
    for stage in ("normalization", "handover"):
        move(done, done_case, stage, "start")
        move(done, done_case, stage, "complete")
    package.start_package(db, project_id=done.id, current_user=actor["admin"],
                          session_factory=factory, runner=package.run_package)
    lock_project(db, project_id=done.id, note="Đã bàn giao (demo)", actor=actor["admin"])
    result = {"core_project": core.id, "handover_project": done.id}
    db.close()
    result.update(write_upload_kit(root))
    return result


def serve(root: Path) -> None:
    if not (root / "demo.sqlite3").is_file():
        raise SystemExit("Chưa có dữ liệu demo trong thư mục này. Chạy lệnh seed trước.")
    configure_environment(root)
    import uvicorn
    from server.database import engine
    from server.migration_runner import upgrade_database

    upgrade_database(engine, base_dir=REPO, adopt_existing=True)
    print("Máy chủ demo: http://127.0.0.1:8000  (Ctrl+C để dừng)")
    uvicorn.run("server.main:app", host="127.0.0.1", port=8000)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("seed", "serve"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    root = args.directory.resolve()
    if args.command == "serve":
        serve(root)
        return 0
    if root.exists() and any(root.iterdir()):
        parser.error("Thư mục demo phải mới hoặc rỗng.")
    password = os.environ.get("DOCOPS_DEMO_PASSWORD") or getpass.getpass("Mật khẩu cho 3 tài khoản demo (từ 12 ký tự): ")
    if len(password) < 12:
        parser.error("Mật khẩu phải có ít nhất 12 ký tự.")
    root.mkdir(parents=True, exist_ok=True)
    result = seed(root, password)
    print("Đã dựng dữ liệu demo:", json.dumps(result))
    print("Tài khoản: admin, nva (Nhân viên A), nvb (Nhân viên B); cùng mật khẩu vừa nhập.")
    print(f"Bộ file tải lên khi demo: {result['upload_kit']} (đọc HUONG_DAN.txt trong đó).")
    if not result["vietnamese_pdf"]:
        print("Lưu ý: máy chưa có Pillow/font tiếng Việt nên PDF tải lên là chữ không dấu, OCR gợi ý kém. "
              "Cài: pip install -r requirements-ocr.txt rồi dựng lại trong thư mục mới.")
    print(f"Chạy máy chủ: python scripts/demo_data.py serve \"{root}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
