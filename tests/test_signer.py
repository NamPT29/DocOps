"""OB8: gợi ý "Người ký" bằng OCR khối chữ ký, khớp với tên đã nhập trong dự án."""
from collections import Counter
from contextlib import contextmanager
import json
import sys
import types

import pytest

from server.models import AssignedDocument, Project, ProjectCase, ProjectDocumentAsset, ProjectReportUnit, Submission, Template, User
from server.services import document_ocr_service as ocr
from server.services import signer_service as sig

KNOWN = Counter({"Trịnh Đình Cần": 17, "Trinh Đình Cần": 4, "Trần Chí Liêm": 17, "Lê Ngọc Trọng": 45})


@pytest.mark.parametrize("line, name", [
    ('”>=z=>#Trinh Đình Cần', "Trinh Đình Cần"),
    ("\\“>\"`\\` „ GSZS. Lê Ngọc Trọng", "Lê Ngọc Trọng"),
    ("Trần Thị Trung Chiến", "Trần Thị Trung Chiến"),
    ("Hội đồng", ""),          # chữ thường: không phải họ tên
    ("TRƯỞNG BỘ Y TẾ", ""),     # in hoa: chức vụ
    ("Cần", ""),                # một chữ
])
def test_name_tail_takes_the_capitalised_words_at_the_end(line, name):
    assert sig.name_tail(line) == name


def test_signer_comes_after_the_title_line_not_from_the_body():
    text = "Ông Lê Văn Tám giữ chức Trưởng khoa\nVề việc Hà Nội\nKT. BỘ TRƯỞNG BỘ Y TẾ\nTHỨ TRƯỞNG\n/ X n SN\n. Trần Chí Liêm\n"
    assert sig.signer_from_text(text) == "Trần Chí Liêm"
    assert sig.signer_from_text("Nguyễn Văn An\nTrần Văn Bình") == "", "không có dòng chức vụ thì không đoán"


@pytest.mark.parametrize("raw, expected", [
    ("Trần Chi Liêm", "Trần Chí Liêm"),      # khác dấu
    ("Prịnh Đình Cân", "Trịnh Đình Cần"),    # 1 ký tự mỗi chữ; cách viết nhiều nhất thắng "Trinh"
    ("Ắnh Đình Cần", "Trịnh Đình Cần"),      # chữ đầu hỏng: khớp 2 chữ cuối
    ("Chí Liêm", "Trần Chí Liêm"),           # thiếu họ
    ("Trần Chí Lâm", None),                  # khác 2 ký tự ("Lâm"/"Liêm"): có thể người khác
    ("Lê Văn Tám", None),                    # người khác
    ("Hà Nội", None),
])
def test_snap_only_close_names(raw, expected):
    assert sig.snap_signer(raw, KNOWN) == expected


def test_snap_prefers_the_spelling_entered_most_often():
    known = Counter({"Trinh Đình Cần": 4, "Trịnh Đình Cần": 17})  # cách viết ít hơn đứng trước
    assert sig.snap_signer("Trịnh Đình Cân", known) == "Trịnh Đình Cần"


def test_snap_refuses_when_two_people_match_equally():
    known = Counter({"Nguyễn Đình Cần": 3, "Trịnh Đình Cần": 9})
    assert sig.snap_signer("Ắnh Đình Cần", known) is None
    assert sig.snap_signer("Trịnh Đình Cân", known) == "Trịnh Đình Cần", "khớp 3 chữ thắng khớp 2 chữ"


def test_choose_signer_falls_back_to_raw_only_with_three_words():
    assert sig.choose_signer(["Chí Liêm"], KNOWN) == ("Trần Chí Liêm", True)
    assert sig.choose_signer(["Lê Văn Tám"], KNOWN) == ("Lê Văn Tám", False)
    assert sig.choose_signer(["Hà Nội"], KNOWN) == ("", False)
    assert sig.choose_signer(["Chí Liêm"], Counter()) == ("", False), "dự án chưa có tên: tên 2 chữ không điền"
    assert sig.choose_signer([], KNOWN) == ("", False)


SCHEMA = [{"category": "Văn bản", "fields": [
    {"col_index": 5, "label": "Số của văn bản", "name": "col_5"},
    {"col_index": 10, "label": "Người ký", "name": "col_10"},
]}]


@pytest.fixture()
def project_docs(db):
    admin = User(username="admin", password="x", role="admin")
    template = Template(name="T", filename="t.xlsx")
    db.add_all([admin, template])
    db.flush()
    projects = []
    for name in ("A", "B"):
        project = Project(name=name, root_folder_name=name, template_id=template.id, template_name_snapshot="T",
                          template_filename_snapshot="t.xlsx",
                          form_schema_json_snapshot=json.dumps(SCHEMA, ensure_ascii=False), case_level=2,
                          report_mode="pdf", created_by_user_id=admin.id, status="new")
        db.add(project)
        db.flush()
        case_row = ProjectCase(project_id=project.id, case_key="001", display_name="001")
        db.add(case_row)
        db.flush()
        report = ProjectReportUnit(project_id=project.id, case_id=case_row.id, report_key="001", display_name="001")
        db.add(report)
        db.flush()
        projects.append((project, case_row, report))
    count = [0]

    def doc(index, *saved, status="active"):
        project, case_row, report = projects[index]
        count[0] += 1
        document = AssignedDocument(original_filename=f"{count[0]}.pdf", uuid_filename=f"u-{count[0]}.pdf")
        db.add(document)
        db.flush()
        for data in saved:
            db.add(Submission(template_id=template.id, assigned_document_id=document.id, status="completed",
                              data_json=json.dumps(data, ensure_ascii=False)))
            db.flush()
        db.add(ProjectDocumentAsset(
            project_id=project.id, case_id=case_row.id, report_unit_id=report.id, assigned_document_id=document.id,
            relative_path=f"001/{count[0]}.pdf", normalized_relative_path=f"001/{count[0]}.pdf",
            original_filename=f"{count[0]}.pdf", storage_filename=f"s-{count[0]}", content_sha256="0" * 64,
            byte_size=1, status=status))
        return document

    current = doc(0)
    doc(0, {"col_10": "Trần Chi Liêm"}, {"col_10": " Trần  Chí Liêm "})  # bản lưu mới nhất thắng
    doc(0, {"col_10": "Trần Chí Liêm"})
    doc(0, {"col_10": "Trần Chi Liêm"})
    doc(0, {"col_10": "Lê Ngọc Trọng"}, status="replaced")  # file đã thay: bỏ
    doc(0, {"col_5": "12"})
    doc(1, {"col_10": "Nguyễn Thị Xuyên"})                    # dự án khác: bỏ
    db.commit()
    return current


def test_known_signers_count_latest_saves_in_the_same_project(db, project_docs):
    assert sig.known_signers(db, document_id=project_docs.id) == Counter({"Trần Chí Liêm": 2, "Trần Chi Liêm": 1})
    assert sig.known_signers(db, document_id=None) == Counter()


def test_signer_for_document_snaps_to_the_most_entered_spelling(db, project_docs):
    assert sig.signer_for_document(db, uuid_filename=project_docs.uuid_filename, candidates=["Tfẩn Chí Liêm"]) \
        == ("Trần Chí Liêm", True)
    assert sig.signer_for_document(db, uuid_filename="khong-co.pdf", candidates=["Lê Văn Tám"]) == ("Lê Văn Tám", False)
    assert sig.signer_for_document(db, uuid_filename=project_docs.uuid_filename, candidates=[]) == ("", False)


# --- Đọc vùng chữ ký trong PDF (pypdfium2, tesserocr giả) ---

@contextmanager
def _closable(value):
    yield value


class _Page:
    def __init__(self, layer_text="", calls=None, index=0):
        self.layer_text, self.calls, self.index = layer_text, calls, index

    def get_width(self):
        return 600.0

    def get_height(self):
        return 800.0

    def get_textpage(self):
        page = self

        class Layer:
            def get_text_bounded(self, left, bottom, right, top):
                page.calls["bounded"].append((page.index, left, bottom, right, top))
                return page.layer_text

            def close(self):
                pass

        return Layer()

    def render(self, scale, crop):
        self.calls["render"].append((self.index, round(scale, 3), crop))
        page = self

        class Bitmap:
            def to_pil(self):
                return page.index

            def close(self):
                pass

        return Bitmap()

    def close(self):
        pass


@pytest.fixture()
def fake_tess(monkeypatch):
    calls = {"bounded": [], "render": [], "read": [], "ended": 0, "texts": {}}

    class Engine:
        def __init__(self, *, path, lang, psm):
            self.psm = psm

        def SetImage(self, image):
            self.page = image

        def GetUTF8Text(self):
            calls["read"].append((self.page, self.psm))
            text = calls["texts"].get((self.page, self.psm), "")
            if isinstance(text, Exception):
                raise text
            return text

        def End(self):
            calls["ended"] += 1

    monkeypatch.setitem(sys.modules, "tesserocr", types.SimpleNamespace(PyTessBaseAPI=Engine))
    monkeypatch.setattr(ocr, "model_directory", lambda: types.SimpleNamespace(name="model"))
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    return calls


def test_text_layer_signer_needs_no_image(fake_tess):
    pages = [_Page("KT. BỘ TRƯỞNG\nTHỨ TRƯỞNG\nTrần Chí Liêm", fake_tess, 0)]
    assert ocr.read_signer_candidates(pages) == ["Trần Chí Liêm"]
    assert fake_tess["bounded"] == [(0, 600 * 0.45, 0, 600.0, 800 * 0.55)], "trang 1: nửa dưới, bên phải"
    assert fake_tess["render"] == []


def test_image_tries_block_then_sparse_then_next_page_at_full_height(fake_tess):
    pages = [_Page("", fake_tess, i) for i in range(5)]
    fake_tess["texts"] = {(1, 11): "BỘ TRƯỞNG\nLê Ngọc Trọng"}
    assert ocr.read_signer_candidates(pages, from_image=True) == ["Lê Ngọc Trọng"]
    assert fake_tess["bounded"] == [], "đọc ảnh thì bỏ qua lớp chữ"
    assert fake_tess["read"] == [(0, 6), (0, 11), (1, 6), (1, 11)]
    scale = round(250 / 72, 3)
    assert fake_tess["render"] == [(0, scale, (600 * 0.45, 0, 0, 800 * 0.45)), (1, scale, (600 * 0.45, 0, 0, 0))]
    assert fake_tess["ended"] == 2, "đóng mọi bộ Tesseract đã mở"


def test_only_three_pages_are_read(fake_tess):
    pages = [_Page("", fake_tess, i) for i in range(10)]
    assert ocr.read_signer_candidates(pages) == []
    assert [page for page, *_ in fake_tess["render"]] == [0, 1, 2]


def test_a_reading_error_gives_no_signer_but_does_not_fail(fake_tess, caplog):
    pages = [_Page("", fake_tess, 0)]
    fake_tess["texts"] = {(0, 6): RuntimeError("No text returned")}
    with caplog.at_level("WARNING"):
        assert ocr.read_signer_candidates(pages) == []
    assert "OCR người ký lỗi" in caplog.text and fake_tess["ended"] == 1


@pytest.mark.parametrize("line", ["Phó Trưởng Ban", "Tp Hồ Chí Minh", "Thành phố Hồ Chí Minh", "Nguyễn Văn Hà Nội"])
def test_titles_and_places_are_not_names(line):
    assert sig.name_tail(line) == ""


def test_signer_eval_simulates_names_entered_before_each_file(tmp_path, monkeypatch):
    import openpyxl

    monkeypatch.syspath_prepend("scripts")
    import ocr_signer_eval as ev

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Văn bản"
    sheet.append(["Thông tin văn bản", None])
    sheet.append(["Người ký", "Tên file"])
    for name, file in [("Trần Chí Liêm", "1.pdf"), ("Trần Chi Liêm", "2.pdf"), ("Lê Văn Tám", "3.pdf")]:
        sheet.append([name, file])
    book.save(tmp_path / "dap_an.xlsx")
    answers = ev.read_answers(tmp_path / "dap_an.xlsx")
    assert answers == [("1.pdf", "Trần Chí Liêm"), ("2.pdf", "Trần Chi Liêm"), ("3.pdf", "Lê Văn Tám")]
    for name in ("1.pdf", "2.pdf", "3.pdf"):
        (tmp_path / name).write_bytes(b"")
    reads = {"1.pdf": ["Chí Liêm"], "2.pdf": ["Chí Liêm"], "3.pdf": ["Hà Nội"]}
    order = iter(["1.pdf", "2.pdf", "3.pdf"])

    class Doc:
        def __enter__(self):
            return next(order)

        def __exit__(self, *exc):
            return False

    monkeypatch.setitem(sys.modules, "pypdfium2", types.SimpleNamespace(PdfDocument=lambda _path: Doc()))
    summary = ev.evaluate(tmp_path, answers, read=lambda name, from_image=False: reads[name])
    got = [(row["file"], row["got"], row["matched"]) for row in summary["rows"]]
    assert got == [("1.pdf", "", False), ("2.pdf", "Trần Chí Liêm", True), ("3.pdf", "", False)], \
        "file đầu chưa có tên đã nhập; file sau khớp với đáp án các file trước"
    assert (summary["exact"], summary["loose"], summary["empty"]) == (0, 1, 2)
