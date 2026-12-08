"""Dựng dữ liệu demo giả lập để trình bày đồ án, trong một thư mục riêng.

    python scripts/demo_data.py seed  D:\\docops-demo     # dựng dữ liệu (chỉ chạy trên thư mục mới)
    python scripts/demo_data.py serve D:\\docops-demo     # chạy máy chủ trên dữ liệu demo

Mọi thứ nằm trong thư mục đã chọn: cơ sở dữ liệu SQLite, kho PDF, thư mục bàn giao. Không đụng tới cơ sở dữ liệu thật trong file .env.
Toàn bộ dữ liệu là giả lập, không có thông tin khách hàng: một cơ quan cấp Bộ giả (Bộ Mẫu, mã H99.12; khối Nhà nước),
văn bản hành chính tiếng Việt khớp mục lục (OCR đọc được), người ký "Nguyễn Văn A", "Trần Thị B".

Dựng sẵn: 3 tài khoản (admin, nva, nvb); dự án "DEMO – Đã bàn giao" (năm 2019, đã đóng gói và khóa) và
"DEMO – Phần lõi" (năm 2020, hộp 3 đã có PDF và mục lục, chưa giao bộ nào: nhân viên tự xin); bộ dữ liệu tải lên trong <thư mục>/bo_tai_len
(thư mục PDF năm 2021, mục lục đúng, mục lục cố ý sai, phiếu đáp án nhập liệu). Kịch bản: docs/plans/kich-ban-demo-hoi-dong.md.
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
# Một cơ quan GIẢ cấp Bộ cho mọi dữ liệu demo (khối Nhà nước; "Bộ Mẫu" không có thật, ghi rõ giả lập để không bị
# hiểu là tài liệu của một Bộ thật); mã cơ quan đúng dạng QC-02. Văn bản của Bộ: đầu văn bản một dòng tên Bộ,
# không có cơ quan chủ quản; ký hiệu {tên loại}-{tên Bộ viết tắt} (NĐ 30/2020/NĐ-CP).
FONDS_CODE = "01"
FONDS_NAME = "Bộ Mẫu (giả lập)"
ORGAN_CODE = "H99.12"
ORGAN_PARENT = None
ORGAN_NAME = "BỘ MẪU"
PLACE = "Hà Nội"
SIGNERS = {"director": ("Bộ trưởng", "Nguyễn Văn A"), "deputy": ("KT. Bộ trưởng - Thứ trưởng", "Trần Thị B")}
# Tên loại -> (ký hiệu, số đầu, người ký). Công văn: {tên Bộ}-{đơn vị soạn thảo} (VP: Văn phòng Bộ).
# Không dùng ký hiệu bắt đầu bằng S ngay sau "/" (231/SNV): OCR hay đọc S thành 5.
DOCUMENT_TYPES = {
    "Kế hoạch": ("KH-BM", 12, "director"), "Báo cáo": ("BC-BM", 45, "deputy"),
    "Thông báo": ("TB-BM", 30, "director"), "Tờ trình": ("TTr-BM", 8, "deputy"),
    "Quyết định": ("QĐ-BM", 102, "director"), "Biên bản": ("BB-BM", 5, "deputy"),
    "Công văn": ("BM-VP", 210, "director"),
}
# Hồ sơ số n dùng chủ đề thứ (n - 1) theo vòng: (tiêu đề hồ sơ, THBQ QC-13, [(tên loại, trích yếu)]).
# Công văn: trích yếu là phần sau "V/v". Trích yếu giống bộ đo OCR (scripts/make_ocr_samples.py).
THEMES = (
    ("Kế hoạch, báo cáo công tác văn thư, lưu trữ năm {year}", "02",
     (("Kế hoạch", "Công tác văn thư, lưu trữ năm {year}"),
      ("Báo cáo", "Kết quả kiểm tra công tác văn thư, lưu trữ năm {year}"))),
    ("Hồ sơ thành lập tổ công tác chỉnh lý tài liệu năm {year}", "01",
     (("Tờ trình", "Về việc thành lập tổ công tác chỉnh lý tài liệu"),
      ("Quyết định", "Về việc thành lập tổ công tác chỉnh lý tài liệu"))),
    ("Công văn trao đổi về số hóa tài liệu lưu trữ năm {year}", "02",
     (("Công văn", "đề nghị cung cấp mục lục chỉnh lý"),)),
    ("Hồ sơ phê duyệt kế hoạch số hóa tài liệu lưu trữ năm {year}", "01",
     (("Tờ trình", "Về việc phê duyệt kế hoạch số hóa tài liệu lưu trữ năm {year}"),
      ("Quyết định", "Về việc phê duyệt kế hoạch số hóa tài liệu lưu trữ năm {year}"))),
    ("Báo cáo tình hình thực hiện nhiệm vụ năm {year}", "02",
     (("Báo cáo", "Tình hình thực hiện nhiệm vụ quý 1 năm {year}"),
      ("Báo cáo", "Tình hình thực hiện nhiệm vụ quý 3 năm {year}"))),
    ("Hồ sơ bảo quản tài liệu giấy xuống cấp năm {year}", "01",
     (("Thông báo", "Phương án bảo quản tài liệu giấy xuống cấp tại kho lưu trữ"),)),
    ("Hồ sơ giao chỉ tiêu nhập liệu hồ sơ năm {year}", "02",
     (("Kế hoạch", "Về việc giao chỉ tiêu nhập liệu hồ sơ cho các đơn vị"),
      ("Biên bản", "Về việc giao chỉ tiêu nhập liệu hồ sơ cho các đơn vị"))),
    ("Công văn về kiểm tra chất lượng bản scan năm {year}", "02",
     (("Công văn", "phối hợp kiểm tra chất lượng bản scan"),)),
)
# Mỗi dự án một năm (thư mục <Năm>/<Hộp>/<Hồ sơ>, QC-16). {hộp: (số hồ sơ, ...)}.
# Số hồ sơ đánh LIÊN TỤC trong năm, không lặp lại ở hộp khác: mã hồ sơ là {Mã cơ quan}.{Năm}.{Số hồ sơ} (QC-03),
# không có số hộp; mục lục trùng số bị chặn lúc Xem trước (lát N1).
DEMO_YEAR = 2020
CORE_BOXES = {
    1: (1, 2, 3),   # hộp 1: chưa tải PDF (bộ tải lên: bo_tai_len/DEMO_LOI)
    2: (4, 5, 6),   # hộp 2: chưa tải PDF
    3: (7, 8),      # hộp 3: đã tải PDF, đã có mục lục, chưa giao (XH9: Nhân viên A, B tự xin)
}
HANDOVER_YEAR = 2019
HANDOVER_BOXES = {1: (1,)}
# Bộ tải lên để demo tạo dự án mới từ thư mục PDF + mục lục.
KIT_DIR = "bo_tai_len"
KIT_ROOT = "PHONG_BO_MAU"
KIT_YEAR = 2021
KIT_BOXES = {1: (1, 2), 2: (3,)}
KIT_CORE_BOX = 1                              # bộ cập nhật PDF cho hộp 1 của "DEMO – Phần lõi"
ANSWER_HEADER = (
    "File PDF", "Tiêu đề hồ sơ", "Thời gian bắt đầu", "Thời gian kết thúc", "Số tờ",
    "Tên cơ quan, tổ chức ban hành văn bản", "Số của văn bản", "Ký hiệu của văn bản",
    "Ngày ký (Ngày, tháng, năm văn bản)", "Thể loại văn bản", "Trích yếu nội dung", "Người ký",
)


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


def ascii_text(text: str) -> str:
    """Bỏ dấu tiếng Việt cho PDF dự phòng (font Helvetica không có dấu)."""
    import unicodedata

    text = text.replace("đ", "d").replace("Đ", "D")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def dossier_content(year: int, number: int) -> dict:
    """Hồ sơ số `number` năm `year` của cơ quan giả: tiêu đề, THBQ, thời gian và các văn bản (đáp án nhập liệu).

    Văn bản đều trong năm của hồ sơ, ngày tăng dần; số văn bản không trùng trong năm.
    """
    title, maintenance, documents = THEMES[(number - 1) % len(THEMES)]
    items = []
    for index, (type_name, subject) in enumerate(documents):
        notation, first_number, signer = DOCUMENT_TYPES[type_name]
        month = min(12, ((number - 1) * 3) % 10 + 1 + index * 2)
        day = (7 * number + 11 * index) % 25 + 2
        doc_number = first_number + 7 * number + index
        signer_title, signer_name = SIGNERS[signer]
        items.append({
            "typeName": type_name, "number": str(doc_number), "notation": notation,
            "code": f"{doc_number}/{notation}", "issuedDate": f"{day:02d}/{month:02d}/{year}",
            "organName": ORGAN_NAME, "subject": subject.format(year=year),
            "signer_title": signer_title, "signer": signer_name, "day": day, "month": month, "year": year,
        })
    return {
        "title": title.format(year=year), "maintenance": maintenance, "sheets": len(items),
        "start": items[0]["issuedDate"], "end": items[-1]["issuedDate"], "documents": items,
    }


def document_path(year: int, box: int, dossier: int, index: int) -> str:
    """<Năm>/<Hộp>/<Hồ sơ>/<STT>.pdf, bù số 0 như thư mục scan thật (1997/001/01/01.pdf)."""
    return f"{year}/{box:03d}/{dossier:02d}/{index:02d}.pdf"


def box_documents(year: int, boxes: dict) -> list:
    """[(đường dẫn tương đối, hồ sơ, văn bản)] của các hộp, theo thứ tự thư mục."""
    result = []
    for box, dossiers in boxes.items():
        for dossier in dossiers:
            content = dossier_content(year, dossier)
            for index, document in enumerate(content["documents"], start=1):
                result.append((document_path(year, box, dossier, index), content, document))
    return result


_FONTS = []


def document_pdf(document: dict) -> bytes:
    """Một trang A4: ảnh văn bản tiếng Việt (OCR đọc được) nếu máy có Pillow và font, không thì chữ không dấu."""
    try:
        from scripts import make_ocr_samples as samples

        if not _FONTS:
            _FONTS.append(samples.find_fonts())
        doc = {
            "file": document["code"], "variant": "sach", "parent": ORGAN_PARENT, "organ": ORGAN_NAME,
            "code_on_date_row": True,
            "place": PLACE, "day": document["day"], "month": document["month"], "year": document["year"],
            "answer": {key: document[key] for key in ("typeName", "code", "issuedDate", "organName", "subject")},
            "signer": {"title": document["signer_title"], "name": document["signer"]},
        }
        buffer = io.BytesIO()
        samples.render(doc, _FONTS[0]).convert("RGB").save(buffer, "PDF", resolution=samples.DPI)
        return buffer.getvalue()
    except (ImportError, FileNotFoundError, OSError):
        return pdf_page_bytes([ascii_text(line) for line in (
            f"{ORGAN_NAME} - So: {document['code']}", f"{PLACE}, ngay {document['issuedDate']}",
            document["typeName"].upper(), document["subject"], f"{document['signer_title']}: {document['signer']}",
            "DU LIEU GIA LAP - KHONG PHAI VAN BAN THAT",
        )])


def has_vietnamese_pdf() -> bool:
    try:
        from scripts import make_ocr_samples as samples

        import PIL  # noqa: F401
        samples.find_fonts()
        return True
    except (ImportError, FileNotFoundError, OSError):
        return False


def catalog_bytes(boxes: dict, year: int, *, overrides=None) -> bytes:
    """Mục lục QC-16 khớp thư mục. overrides: {số hồ sơ: {tên cột: giá trị}} để dựng file có lỗi."""
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Muc_luc"
    sheet.append(CATALOG_HEADER)
    stt = 0
    for box, dossiers in boxes.items():
        for dossier in dossiers:
            stt += 1
            content = dossier_content(year, dossier)
            row = dict(zip(CATALOG_HEADER, (
                stt, FONDS_CODE, FONDS_NAME, "1", year, box, dossier, content["title"],
                content["start"], content["end"], content["maintenance"], content["sheets"],
            )))
            row.update((overrides or {}).get(dossier, {}))
            sheet.append([row[name] for name in CATALOG_HEADER])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def answer_row(path: str, content: dict, document: dict) -> dict:
    """Giá trị đúng của từng ô biểu mẫu Mau_Ho_So_Van_Ban.xlsx cho một PDF (theo nhãn cột).

    Ký hiệu giữ dấu "/" đầu theo quy tắc nhập liệu, như OCR điền (document_ocr_service.split_code).
    """
    return dict(zip(ANSWER_HEADER, (
        path, content["title"], content["start"], content["end"], str(content["sheets"]),
        document["organName"], document["number"], "/" + document["notation"], document["issuedDate"],
        document["typeName"], document["subject"], document["signer"],
    )))


def answer_sheet_bytes(sections) -> bytes:
    """Phiếu đáp án nhập liệu: mỗi sheet một bộ (tên sheet, [(đường dẫn, hồ sơ, văn bản)])."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    book = Workbook()
    book.remove(book.active)
    for title, documents in sections:
        sheet = book.create_sheet(title)
        sheet.append(ANSWER_HEADER)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for path, content, document in documents:
            row = answer_row(path, content, document)
            sheet.append([row[name] for name in ANSWER_HEADER])
        for column, width in zip("ABCDEFGHIJKL", (22, 48, 14, 14, 7, 22, 9, 12, 14, 12, 60, 16)):
            sheet.column_dimensions[column].width = width
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


KIT_GUIDE = r"""BỘ DỮ LIỆU DEMO (GIẢ LẬP, KHÔNG PHẢI TÀI LIỆU THẬT)

Cơ quan giả: {fonds}. Mã cơ quan dùng khi demo: {organ_code}.
Kịch bản đầy đủ: docs/plans/kich-ban-demo-hoi-dong.md trong mã nguồn.

1. {root}\  Thư mục PDF theo QC-16 <Năm>\<Hộp>\<Hồ sơ>\<STT>.pdf, năm {year}:
{listing}
2. muc_luc_{root}.xlsx      Mục lục đúng, khớp thư mục trên (số hồ sơ đánh liên tục trong năm).
3. muc_luc_CO_LOI.xlsx      Mục lục sai để cho xem hệ thống tự bắt lỗi khi bấm "Xem trước":
                            dòng 3 ngày kết thúc 31/02 không có thật; dòng 4 đánh lại số hồ sơ từ 1 ở hộp 2.
4. dap_an_nhap_lieu.xlsx    Đáp án từng ô của biểu mẫu cho mỗi PDF. "Gợi ý thông tin văn bản" tự điền
                            cơ quan, số, ký hiệu, ngày ký, thể loại, trích yếu; người nhập điền thêm Người ký.
5. DEMO_LOI\               PDF cho hộp 1 năm {core_year} của dự án dựng sẵn "DEMO – Phần lõi"
                            (bấm dự án > PDF của dự án > Tải thêm / cập nhật PDF > chọn thư mục này).

Các bước chính:
- Dự án > Thêm dự án > chọn thư mục {root} > Biểu mẫu {template} > Người nhập: Nhân viên A,
  Người kiểm tra: Nhân viên B > Tạo dự án và tải PDF.
- Bấm vào dự án mới > Cài đặt dự án > Mã cơ quan {organ_code} > Lưu cài đặt.
- Bấm vào dự án > Mục lục hồ sơ > chọn muc_luc_CO_LOI.xlsx > Xem trước (thấy 2 lỗi) > chọn muc_luc_{root}.xlsx >
  Xem trước > Xác nhận ghi.
- Không giao việc: Nhân viên A bấm "Xin hồ sơ mới" (mỗi lần 1 bộ hồ sơ, nộp duyệt xong mới xin tiếp);
  Nhân viên B, tab "Việc của tôi", bấm "Xin hồ sơ để kiểm" (bộ đã nhập xong), kiểm, chốt Check nhập rồi xin tiếp.
"""


def write_upload_kit(root: Path) -> dict:
    """Bộ dữ liệu demo đặt sẵn trong <thư mục demo>/bo_tai_len (không cần xếp tay); xem KIT_GUIDE."""
    kit = root / KIT_DIR
    kit_documents = box_documents(KIT_YEAR, KIT_BOXES)
    update_documents = box_documents(DEMO_YEAR, {KIT_CORE_BOX: CORE_BOXES[KIT_CORE_BOX]})
    for top, documents in ((KIT_ROOT, kit_documents), ("DEMO_LOI", update_documents)):
        for path, _content, document in documents:
            target = kit / top / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(document_pdf(document))
    (kit / f"muc_luc_{KIT_ROOT}.xlsx").write_bytes(catalog_bytes(KIT_BOXES, KIT_YEAR))
    first_box, second_box = list(KIT_BOXES)[:2]
    (kit / "muc_luc_CO_LOI.xlsx").write_bytes(catalog_bytes(KIT_BOXES, KIT_YEAR, overrides={
        KIT_BOXES[first_box][-1]: {"Thời gian kết thúc": f"31/02/{KIT_YEAR}"},
        KIT_BOXES[second_box][0]: {"Hồ sơ số": 1},
    }))
    (kit / "dap_an_nhap_lieu.xlsx").write_bytes(answer_sheet_bytes((
        (KIT_ROOT[:31], kit_documents), ("DEMO_LOI", update_documents),
    )))
    listing = "\n".join(
        f"     {path.replace('/', chr(92))}  {content['title']} | {document['typeName']} {document['code']}"
        for path, content, document in kit_documents
    )
    (kit / "HUONG_DAN.txt").write_text(KIT_GUIDE.format(
        fonds=FONDS_NAME, organ_code=ORGAN_CODE, root=KIT_ROOT, year=KIT_YEAR, listing=listing,
        core_year=DEMO_YEAR, template=TEMPLATE_FILE,
    ), encoding="utf-8")
    return {"upload_kit": str(kit), "vietnamese_pdf": has_vietnamese_pdf(),
            "files": len(kit_documents) + len(update_documents)}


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
    from server.services.dossier_assignment_service import (
        list_project_dossiers, request_input_dossier, request_review_dossier,
    )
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
        db.add(ProjectPolicy(project_id=project.id, organ_code=ORGAN_CODE))
        db.commit()
        workflow.configure_workflow(
            db, project_id=project.id, enabled_stage_keys=list(workflow.engine.STAGES_BY_KEY),
            actor_user_id=admin.id,
        )
        return project

    def import_catalog(project, boxes, year):
        """Mục lục chỉ nhận hộp đã có PDF (lát X1): gọi sau khi tải PDF của các hộp này."""
        content = catalog_bytes(boxes, year)
        today = date.today()
        token = catalog.preview_catalog(db, project_id=project.id, file_name="muc_luc.xlsx",
                                        content=content, today=today)["plan_token"]
        catalog.import_catalog(db, project_id=project.id, file_name="muc_luc.xlsx", content=content,
                               plan_token=token, actor_user_id=admin.id, today=today)
        cases = db.query(ProjectCase).filter_by(project_id=project.id).order_by(ProjectCase.id).all()
        return dict(zip(boxes, cases))

    def move(project, stage, action, who="admin"):
        # XH8 (D5): Chuẩn hóa, Bàn giao làm theo cả dự án.
        workflow.transition_project_stage(db, project_id=project.id, stage_key=stage, action=action,
                                          actor=actor[who])

    def upload_pdfs(project, year, box, dossiers):
        files = {path: document_pdf(document) for path, _content, document in box_documents(year, {box: dossiers})}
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
    upload_pdfs(core, DEMO_YEAR, 3, CORE_BOXES[3])
    import_catalog(core, {3: CORE_BOXES[3]}, DEMO_YEAR)
    # XH9: không giao sẵn; Nhân viên A bấm "Xin hồ sơ mới", Nhân viên B bấm "Xin hồ sơ để kiểm" khi có bộ nhập xong.

    # Dự án 2: một hộp đi hết 4 bước, đã đóng gói và khóa bàn giao.
    done = new_project("DEMO – Đã bàn giao", "DEMO_BANGIAO")
    upload_pdfs(done, HANDOVER_YEAR, 1, HANDOVER_BOXES[1])
    import_catalog(done, HANDOVER_BOXES, HANDOVER_YEAR)
    # XH9: đi đúng luồng tự xin: Nhân viên A xin bộ để nhập, nộp xong; Nhân viên B xin bộ đó để kiểm.
    request_input_dossier(db, project_id=done.id, user_id=nva.id)
    # Nhập đúng theo đáp án (theo nhãn ô của biểu mẫu) để metadata và biên bản bàn giao có nội dung như thật.
    schema = json.loads(done.form_schema_json_snapshot or "[]")
    labels = {f["name"]: f.get("label", "") for group in schema for f in group.get("fields", [])}
    answers = {path: answer_row(path, content, document)
               for path, content, document in box_documents(HANDOVER_YEAR, HANDOVER_BOXES)}
    for asset in db.query(ProjectDocumentAsset).filter_by(project_id=done.id).order_by(ProjectDocumentAsset.id):
        answer = answers.get(asset.relative_path, {})
        values = {name: answer.get(label, "Dữ liệu giả lập") for name, label in labels.items()}
        values["_pdf_uuid"] = asset.storage_filename
        request = submissions.SubmitRequest(template_id=done.template_id, data=values)
        submissions.api_submit(request, actor["nva"], db)
        sid = db.query(Submission).order_by(Submission.id.desc()).first().id
        lease = submissions.api_claim_submission_view(sid, current_user=actor["nva"], db=db)["lease_token"]
        request.status = "pending_review"
        submissions.api_update_submission(sid, request, lease, actor["nva"], db)
        submissions.api_release_submission_view(sid, current_user=actor["nva"], db=db)
    request_review_dossier(db, project_id=done.id, user_id=nvb.id)
    for sid, in db.query(Submission.id).filter_by(status="pending_review").order_by(Submission.id).all():
        lease = submissions.api_claim_submission_view(sid, current_user=actor["nvb"], db=db)["lease_token"]
        submissions.api_confirm_submission_review(sid, submissions.ReviewContentRequest(data={}), lease,
                                                  actor["nvb"], db)
    # XH5: người kiểm tra chốt Check nhập từng bộ hồ sơ của hộp.
    for dossier in list_project_dossiers(db, project_id=done.id)["dossiers"]:
        qc.finalize_dossier_entry_qc(db, project_id=done.id, case_id=dossier["case_id"],
                                     folder_key=dossier["folder_key"], actor=actor["nvb"])
        # XC1: chốt xong, Nhân viên A xác nhận cả bộ (file chờ người nhập xác nhận sang hoàn thành).
        qc.acknowledge_dossier_entry_qc(db, project_id=done.id, case_id=dossier["case_id"],
                                        folder_key=dossier["folder_key"], actor=actor["nva"])
    for stage in ("normalization", "handover"):
        move(done, stage, "start")
        move(done, stage, "complete")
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
