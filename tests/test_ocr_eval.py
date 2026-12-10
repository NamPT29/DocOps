"""Script đo OCR (scripts/ocr_eval.py) và bộ văn bản giả lập (scripts/make_ocr_samples.py), lát OCR2."""
import csv
import json
import random
from pathlib import Path

import pytest

from server.services import document_ocr_service as ocr
from openpyxl import Workbook

from scripts import make_ocr_samples as samples
from scripts import ocr_eval as ev

ANSWER = {
    "file": "a.pdf", "typeName": "Quyết định", "code": "12/QĐ-UBND", "issuedDate": "05/01/2020",
    "organName": "ỦY BAN NHÂN DÂN TỈNH MẪU", "subject": "Về việc thử nghiệm",
}


def result(**fields):
    return {"method": "tesseract", "pipeline": "p1", "fields": fields, "field_confidence": {"code": 84}}


def test_normalize_compares_what_a_person_would_accept():
    assert ev.normalize("issuedDate", "5/1/2020") == "05/01/2020"
    assert ev.normalize("issuedDate", "05-01-2020") == "05/01/2020"
    assert ev.normalize("code", " 12 / QĐ-UBND ") == "12/qđ-ubnd"
    assert ev.normalize("organName", "ỦY BAN  NHÂN DÂN.") == "ủy ban nhân dân"
    assert ev.normalize("subject", "Về việc A") != ev.normalize("subject", "Về việc B")


def test_edit_distance_cer_and_percentile():
    assert ev.edit_distance("kitten", "sitting") == 3
    assert ev.edit_distance("", "abc") == 3
    assert ev.cer("abcd", "abxd") == 0.25
    assert ev.percentile(list(range(1, 21)), 50) == 10
    assert ev.percentile(list(range(1, 21)), 95) == 19
    assert ev.percentile([], 50) is None
    assert ev.percentile([1, 2, 3, 4], 95) == 4
    assert ev.percentile([5, 1, 3], 50) == 3, "sắp xếp trước khi lấy hạng"


def test_score_document_counts_correct_wrong_and_missing():
    answer = dict(ANSWER, subject="")  # ô đáp án trống: không tính
    rows = {row["field"]: row for row in ev.score_document(answer, result(
        typeName="QUYẾT ĐỊNH", code="12 / QĐ-UBND", issuedDate="5/1/2020", organName="",
    ))}
    assert set(rows) == {"typeName", "code", "issuedDate", "organName"}
    assert rows["typeName"]["outcome"] == "correct"
    assert rows["code"]["outcome"] == "correct" and rows["code"]["confidence"] == 84
    assert rows["issuedDate"]["outcome"] == "correct"
    assert rows["organName"]["outcome"] == "missing" and rows["organName"]["cer"] == 1.0

    wrong = ev.score_document(ANSWER, result(typeName="Báo cáo"))[0]
    assert (wrong["field"], wrong["outcome"]) == ("typeName", "wrong")


def write_answers_csv(path, rows, header=None):
    header = header or ["Tệp", "Nhóm", "Tên loại", "Số ký hiệu", "Ngày ban hành", "Cơ quan ban hành", "Trích yếu"]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def test_read_answers_from_csv_with_vietnamese_headers_and_xlsx(tmp_path):
    path = tmp_path / "dap_an.csv"
    write_answers_csv(path, [
        ["a.pdf", "sạch", "Quyết định", "12/QĐ-UBND", "05/01/2020", "UBND TỈNH MẪU", "Về việc A"],
        ["", "", "dòng không có tên file bị bỏ", "", "", "", ""],
    ])
    answers = ev.read_answers(path)
    assert answers == [{
        "file": "a.pdf", "group": "sạch", "typeName": "Quyết định", "code": "12/QĐ-UBND",
        "issuedDate": "05/01/2020", "organName": "UBND TỈNH MẪU", "subject": "Về việc A",
    }]

    book = Workbook()
    book.active.append(["file", "typeName", "Ngày ban hành (*)"])
    book.active.append(["b.pdf", "Báo cáo", None])
    book.save(tmp_path / "dap_an.xlsx")
    assert ev.read_answers(tmp_path / "dap_an.xlsx") == [{"file": "b.pdf", "typeName": "Báo cáo", "issuedDate": ""}]

    write_answers_csv(tmp_path / "thieu.csv", [["x"]], header=["Tên loại"])
    with pytest.raises(ValueError, match="thiếu cột file"):
        ev.read_answers(tmp_path / "thieu.csv")


def test_evaluate_and_summarize(tmp_path):
    for name in ("a.pdf", "b.pdf", "c.pdf"):
        (tmp_path / name).write_bytes(b"%PDF")
    answers = [
        dict(ANSWER, file="a.pdf", group="sạch"),
        dict(ANSWER, file="b.pdf", group="mờ"),
        dict(ANSWER, file="c.pdf", group="mờ", subject=""),  # thiếu đáp án trích yếu
        dict(ANSWER, file="khong_co.pdf", group="mờ"),
    ]
    calls = []

    def recognize(path, *, from_image=False):
        calls.append((Path(path).name, from_image))  # Windows dùng dấu \\ trong đường dẫn
        if path.endswith("b.pdf"):
            return result(**dict(ANSWER, organName="SAI"))
        return result(**ANSWER)

    documents = ev.evaluate(tmp_path, answers, recognize=recognize, from_image=True)
    assert calls == [("a.pdf", True), ("b.pdf", True), ("c.pdf", True)]
    assert documents[3]["error"].startswith("FileNotFoundError")

    summary = ev.summarize(documents)
    assert summary["documents"] == 4 and summary["errors"] == 1
    assert summary["fields"]["organName"] == {
        "samples": 3, "correct": 2, "wrong": 1, "missing": 0, "accuracy": 0.6667,
        "mean_cer": round(ev.cer(ev.normalize("organName", ANSWER["organName"]), "sai") / 3, 4),
    }
    assert summary["fields"]["subject"]["samples"] == 2
    # "Đúng cả 5 trường" chỉ tính văn bản có đủ 5 đáp án: a đúng, b sai, c thiếu đáp án.
    assert (summary["documents_all_correct"], summary["documents_with_all_answers"]) == (1, 2)
    assert summary["all_correct_rate"] == 0.5
    assert summary["methods"] == {"tesseract": 3}
    assert set(summary["groups"]) == {"sạch", "mờ"}
    assert summary["groups"]["mờ"]["fields"]["organName"]["accuracy"] == 0.5
    assert summary["groups"]["sạch"]["all_correct_rate"] == 1.0

    out = tmp_path / "kq"
    ev.write_outputs(out, documents, summary, {"measured_at": "03/12/2026 09:00", "from_image": True, "pipeline": "p1"})
    markdown = (out / "tong_hop.md").read_text(encoding="utf-8")
    assert "| Cơ quan ban hành | 3 | 2 | 1 | 0 | 66,7% |" in markdown
    assert "Văn bản đúng cả 5 trường: 1/2 (50,0%)" in markdown
    assert "| mờ | 3 |" in markdown
    assert json.loads((out / "tong_hop.json").read_text(encoding="utf-8"))["summary"]["errors"] == 1
    detail = list(csv.DictReader((out / "chi_tiet.csv").open(encoding="utf-8-sig")))
    assert {row["outcome"] for row in detail} == {"correct", "wrong", "error"}


def test_results_are_not_written_into_the_repository(tmp_path):
    with pytest.raises(ValueError, match="nằm trong repo"):
        ev.check_output_dir(ev.REPO / "ket_qua_ocr")
    assert ev.check_output_dir(ev.REPO / "samples_local" / "ocr") == (ev.REPO / "samples_local" / "ocr").resolve()
    assert ev.check_output_dir(tmp_path) == tmp_path.resolve()
    assert ev.main(["--pdf-dir", str(tmp_path), "--answers", str(tmp_path / "x.csv"),
                    "--out", str(ev.REPO / "ket_qua_ocr")]) == 2


def test_synthetic_documents_are_fake_and_reproducible():
    first = [samples.make_document(random.Random(7), index) for index in range(1, 10)]
    again = [samples.make_document(random.Random(7), index) for index in range(1, 10)]
    assert first == again, "cùng seed thì cùng bộ"
    organs = {organ for _parent, organ, _abbr in samples.ORGANS}
    for doc in first:
        answer = doc["answer"]
        assert answer["organName"] in organs
        assert answer["code"].split("/")[0].isdigit()
        assert ev.normalize("issuedDate", answer["issuedDate"]) == answer["issuedDate"]
        assert doc["variant"] in samples.VARIANTS
    assert samples.main(["--out", str(ev.REPO / "gia_lap")]) == 2, "không tạo bộ giả lập trong repo"


def test_synthetic_page_renders_when_pillow_is_installed():
    pytest.importorskip("PIL")
    try:
        fonts = samples.find_fonts()
    except FileNotFoundError:
        pytest.skip("không có font tiếng Việt")
    doc = samples.make_document(random.Random(1), 2)
    image = samples.render(doc, fonts)
    assert image.size == samples.PAGE


def test_old_style_documents_are_fake_reproducible_and_pre_2000():
    """--kieu cu (lát OCR5): văn bản kiểu cũ đánh máy, đáp án dùng cùng chuẩn với ocr_eval."""
    def batch(seed):
        rng = random.Random(seed)  # như main(): một bộ sinh số cho cả bộ
        return [samples.make_old_document(rng, index) for index in range(1, 30)]

    first = batch(3)
    assert first == batch(3), "cùng seed thì cùng bộ"
    assert first != batch(4)
    organs = {organ for organ, _departments in samples.OLD_ORGANS}
    types = set()
    for doc in first:
        answer = doc["answer"]
        types.add(answer["typeName"])
        assert doc["file"].startswith("vbcu_") and doc["variant"] in samples.OLD_VARIANTS
        assert answer["organName"] in organs
        assert 1985 <= int(answer["issuedDate"][-4:]) <= 1999
        assert ev.normalize("issuedDate", answer["issuedDate"]) == answer["issuedDate"]
        number, department = answer["code"].split("/")
        assert number == doc["number_text"] and department
        if answer["typeName"] == "Quyết định":
            assert answer["subject"] in samples.OLD_DECISION_SUBJECTS and not doc["subject_inline"]
    assert types == {"Công văn", "Quyết định"}
    assert samples.main(["--kieu", "cu", "--out", str(ev.REPO / "gia_lap")]) == 2, "không tạo trong repo"


def test_old_style_page_renders_when_pillow_and_a_typewriter_font_exist():
    pytest.importorskip("PIL")
    try:
        font = samples.find_typewriter_font()
    except FileNotFoundError:
        pytest.skip("không có font đơn cách tiếng Việt")
    for index in range(1, 4):  # đủ ba kiểu giấy: sạch, ố vàng, mờ
        doc = samples.make_old_document(random.Random(1), index)
        image = samples.render_old(doc, font)
        assert image.size == samples.PAGE
        assert image.convert("L").getextrema()[0] < 120, "có chữ đậm trên nền"


# --- OB2: --engine (bộ đọc ảnh khác Tesseract), dữ liệu giả ------------------------------


def test_lines_to_text_joins_rows_left_to_right_top_to_bottom():
    boxes = [
        (300, 52, 560, 70, "Hà Nội, ngày 5 tháng 1 năm 2020"),
        (10, 50, 120, 72, "Số: 12/QĐ-BM"),
        (10, 10, 100, 30, "BỘ MẪU"),
        (290, 8, 600, 28, "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"),
        (200, 100, 320, 120, "QUYẾT ĐỊNH"),
        (200, 125, 330, 140, "   "),
        (180, 130, 360, 150, "Về việc thử nghiệm"),
    ]
    assert ev.lines_to_text(boxes).splitlines() == [
        "BỘ MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM",
        "Số: 12/QĐ-BM Hà Nội, ngày 5 tháng 1 năm 2020",
        "QUYẾT ĐỊNH",
        "Về việc thử nghiệm",
    ]
    # Chồng nhau ít (dòng sát nhau) thì vẫn là hai hàng.
    assert ev.lines_to_text([(0, 0, 50, 20, "a"), (60, 15, 90, 35, "b")]) == "a\nb"
    assert ev.lines_to_text([]) == ""


def test_html_to_lines_reads_surya_block_html():
    html = "<p>BỘ MẪU<br/>Số: 12/QĐ-BM</p><p>Về việc A &amp; B</p>"
    assert ev.html_to_lines(html) == ["BỘ MẪU", "Số: 12/QĐ-BM", "Về việc A & B"]
    assert ev.html_to_lines("") == []


def _blank_pdf(path):
    image_module = pytest.importorskip("PIL.Image")
    image_module.new("RGB", (595, 842), "white").save(path, "PDF")


HEADER_TEXT = ("BỘ MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
               "Số: 12/QĐ-BM Hà Nội, ngày 5 tháng 1 năm 2020\nQUYẾT ĐỊNH\nVề việc thử nghiệm\nCăn cứ Luật mẫu")
LEFT_TEXT = "BỘ MẪU\nSố: 13/QĐ-BM"


def test_image_reader_swaps_only_the_image_reader_and_keeps_server_extraction(tmp_path):
    pytest.importorskip("pypdfium2")
    from server.services import document_ocr_service as service

    pdf = tmp_path / "a.pdf"
    _blank_pdf(pdf)
    sizes = []

    def read(image):
        sizes.append(image.size)
        return LEFT_TEXT if len(sizes) == 2 else HEADER_TEXT

    original = service._ocr_page
    with ev.image_reader(read, "paddle") as recognize:
        assert service._ocr_page is not original
        result = recognize(str(pdf))  # PDF không có lớp chữ: đọc ảnh như server
    assert service._ocr_page is original, "trả lại bộ đọc Tesseract sau khi đo"
    assert result["method"] == "paddle"
    assert result["fields"]["typeName"] == "Quyết định"
    assert result["fields"]["issuedDate"] == "05/01/2020"
    assert result["fields"]["organName"] == "BỘ MẪU"
    assert result["fields"]["subject"] == "Về việc thử nghiệm"
    assert result["fields"]["code"] == "13/QĐ-BM", "số ký hiệu ưu tiên cột trái (merge_left_column của server)"
    header, left = sizes
    assert left[0] < header[0] and left[1] < header[1], "cột trái cắt hẹp và thấp hơn đầu trang, cùng độ phân giải"


def test_engine_option_defaults_to_tesseract_and_rejects_unknown(tmp_path, monkeypatch, capsys):
    pytest.importorskip("pypdfium2")
    from server.services import document_ocr_service as service

    (tmp_path / "a.pdf").write_bytes(b"%PDF")
    write_answers_csv(tmp_path / "d.csv", [["a.pdf", "", "Quyết định", "", "", "", ""]])
    seen = []
    monkeypatch.setattr(service, "recognize_document",
                        lambda path, *, from_image=False: seen.append("tesseract") or result(typeName="Quyết định"))
    monkeypatch.setitem(ev.READERS, "paddle", lambda _options: (lambda image: seen.append("paddle") or ""))
    args = ["--pdf-dir", str(tmp_path), "--answers", str(tmp_path / "d.csv"), "--out", str(tmp_path / "kq")]
    assert ev.main(args) == 0 and seen == ["tesseract"]
    config = json.loads((tmp_path / "kq" / "tong_hop.json").read_text(encoding="utf-8"))["config"]
    assert config["engine"] == "tesseract" and "luồng logic" in config["machine"]
    assert "Bộ đọc ảnh: Tesseract (vie)" in (tmp_path / "kq" / "tong_hop.md").read_text(encoding="utf-8")

    seen.clear()
    assert ev.main(args + ["--engine", "paddle"]) == 0
    assert seen == ["tesseract"], "--engine chỉ thay _ocr_page; recognize_document (đã giả) vẫn là của server"
    assert json.loads((tmp_path / "kq" / "tong_hop.json").read_text(encoding="utf-8"))["config"]["engine"] == "paddle"
    with pytest.raises(SystemExit):
        ev.main(args + ["--engine", "khong_co"])
    capsys.readouterr()


def test_vietocr_input_matches_vietocr_preprocessing():
    image_module = pytest.importorskip("PIL.Image")
    pytest.importorskip("numpy")
    line = ev.vietocr_input(image_module.new("RGB", (205, 20), (255, 0, 0)))
    assert line.shape == (1, 3, 32, 330), "cao 32, rộng 205*32/20=328 làm tròn lên bội 10"
    assert line.dtype.name == "float32" and line[0, 0].max() == 1.0 and line[0, 1].max() == 0.0
    assert ev.vietocr_input(image_module.new("RGB", (5, 40))).shape[3] == 32, "hẹp nhất 32"
    assert ev.vietocr_input(image_module.new("RGB", (4000, 32))).shape[3] == 512, "rộng nhất 512"


def test_vietocr_decode_is_greedy_until_end_token():
    image_module = pytest.importorskip("PIL.Image")
    np = pytest.importorskip("numpy")
    vocab = "aBđ"
    script = [4 + 2, 4 + 0, 4 + 1, 2, 4 + 0]  # đ, a, B, <eos>, (không đọc tới)
    calls = []

    class Encoder:
        def run(self, _outputs, feeds):
            assert feeds["img"].shape[:3] == (1, 3, 32)
            return [np.zeros((4, 1, 256), dtype=np.float32)]

    class Decoder:
        def run(self, _outputs, feeds):
            tgt = feeds["tgt"]
            calls.append(tgt[:, 0].tolist())
            assert tgt.shape[1] == 1 and tgt.dtype == np.int64
            logits = np.zeros((1, tgt.shape[0], 4 + len(vocab)), dtype=np.float32)
            logits[0, -1, script[tgt.shape[0] - 1]] = 1.0
            return [logits]

    assert ev.vietocr_decode(Encoder(), Decoder(), vocab, image_module.new("RGB", (64, 32))) == "đaB"
    assert calls[0] == [ev.VIETOCR_SOS] and calls[-1] == [ev.VIETOCR_SOS, 6, 4, 5]


def test_image_only_turns_off_the_text_layer_fallback(tmp_path, monkeypatch):
    pytest.importorskip("pypdfium2")
    from server.services import document_ocr_service as service

    original = service.tesseract_available
    with ev.image_only():
        assert service.tesseract_available() is False, "weak_layer của server luôn False: lấy kết quả đọc ảnh"
    assert service.tesseract_available is original

    (tmp_path / "a.pdf").write_bytes(b"%PDF")
    write_answers_csv(tmp_path / "d.csv", [["a.pdf", "", "Quyết định", "", "", "", ""]])
    seen = []

    def recognize(path, *, from_image=False):
        seen.append((from_image, service.tesseract_available()))
        return result(typeName="Quyết định")

    monkeypatch.setattr(service, "recognize_document", recognize)
    args = ["--pdf-dir", str(tmp_path), "--answers", str(tmp_path / "d.csv"), "--out", str(tmp_path / "kq")]
    assert ev.main(args + ["--image-only"]) == 0
    assert seen == [(True, False)]
    assert "chỉ lấy kết quả đọc ảnh" in (tmp_path / "kq" / "tong_hop.md").read_text(encoding="utf-8")
    seen.clear()
    assert ev.main(args + ["--from-image"]) == 0
    assert seen == [(True, original())], "--from-image giữ nguyên cách server chọn"


# --- Kết hợp Tesseract + VietOCR (chỉ đọc lại dòng số và dòng ngày), dữ liệu giả ---------------------


def _line(text, box, words=()):
    return {"text": text, "box": box, "words": list(words)}


def test_anchors_find_code_and_date_lines_even_without_handwritten_digits():
    lines = [_line("BỘ MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", (0, 0, 900, 30)),
             _line("Số: /QĐ-BM", (40, 60, 300, 90)),
             _line("Hà Nội, ngày tháng năm", (500, 60, 900, 90)),
             _line("QUYẾT ĐỊNH", (300, 120, 600, 150))]
    assert ocr.find_anchor(lines, ocr.CODE_ANCHOR)["text"] == "Số: /QĐ-BM"
    assert ocr.find_anchor(lines, ocr.DATE_ANCHOR)["text"] == "Hà Nội, ngày tháng năm"
    assert ocr.find_anchor([_line("Sổ tay hướng dẫn", (0, 0, 9, 9))], ocr.CODE_ANCHOR) is None, "chữ 'Số' phải có dấu ':'"
    assert ocr.find_anchor([_line("ngày làm việc", (0, 0, 9, 9))], ocr.DATE_ANCHOR) is None


def test_line_segments_split_columns_pad_and_grow_the_last_segment_right():
    line = _line("Số: 12/QĐ-BM Hà Nội, ngày 5 tháng 1 năm", (40, 100, 1500, 130),
                 [(40, 100, 90, 130), (100, 100, 300, 130), (900, 100, 1000, 130), (1010, 100, 1500, 130)])
    boxes = ocr.line_segments(line, width=1600, height=400, grow_right=4.0)
    assert len(boxes) == 2, "khoảng trống 600px > 2 lần cao dòng (30px): tách cột trái / cột phải"
    assert boxes[0] == (31, 95, 309, 134), "đệm 0,3 cao dòng hai bên, 0,15 trên dưới"
    assert boxes[1][0] == 891 and boxes[1][2] == 1600, "đoạn cuối nới sang phải 4 lần cao dòng, kẹp trong ảnh"
    no_words = ocr.line_segments(_line("x", (10, 10, 50, 30)), width=60, height=40)
    assert no_words == [(4, 7, 56, 33)], "không có khung từ thì đọc cả khung dòng"


def test_substitute_line_replaces_once_and_keeps_text_when_nothing_to_replace():
    raw = "BỘ MẪU\nSố: /QĐ-BM\nSố: /QĐ-BM"
    assert ocr.substitute_line(raw, "Số: /QĐ-BM", " Số:  12/QĐ-BM ") == ("BỘ MẪU\nSố: 12/QĐ-BM\nSố: /QĐ-BM", True)
    assert ocr.substitute_line(raw, "Số: /QĐ-BM", "  ") == (raw, False), "VietOCR đọc rỗng thì giữ chữ Tesseract"
    assert ocr.substitute_line(raw, "không có", "x") == (raw, False)


def test_reread_anchors_reads_only_anchor_lines_and_a_shared_line_once():
    pytest.importorskip("PIL")
    from PIL import Image

    image = Image.new("RGB", (1600, 400), "white")
    shared = _line("Số: /QĐ-BM Hà Nội, ngày tháng năm", (40, 100, 1500, 130),
                   [(40, 100, 300, 130), (900, 100, 1500, 130)])
    lines = [_line("BỘ MẪU", (40, 20, 300, 50)), shared, _line("QUYẾT ĐỊNH", (500, 200, 900, 240))]
    raw = "BỘ MẪU\nSố: /QĐ-BM Hà Nội, ngày tháng năm\nQUYẾT ĐỊNH"
    reads = iter(["Số: 12/QĐ-BM", "Hà Nội, ngày 5 tháng 1 năm 2020"])
    calls = []

    def read_line(crop):
        calls.append(crop.size)
        return next(reads)

    new, done = ocr.reread_anchors(raw, lines, image, read_line, anchors=ocr.HEADER_ANCHORS)
    assert new == "BỘ MẪU\nSố: 12/QĐ-BM Hà Nội, ngày 5 tháng 1 năm 2020\nQUYẾT ĐỊNH"
    assert done == ["ngày"], "dòng chung cho cả hai mốc chỉ đọc lại một lần"
    assert len(calls) == 2, "hai đoạn (cột trái, cột phải) của dòng đó, không đọc các dòng khác"


def test_server_vietocr_rereads_anchor_lines_and_keeps_server_extraction(tmp_path):
    pytest.importorskip("tesserocr")
    pytest.importorskip("pypdfium2")
    try:
        fonts = samples.find_fonts()
    except FileNotFoundError:
        pytest.skip("không có font tiếng Việt")
    from server.services import document_ocr_service as service

    doc = samples.make_document(random.Random(3), 1)
    pdf = tmp_path / "a.pdf"
    samples.render(doc, fonts).save(pdf, "PDF", resolution=150)
    with ev.image_only(), ev.server_vietocr(lambda _crop: ""):
        plain = service.recognize_document(str(pdf), from_image=True)
    assert plain["method"] == "tesseract+vietocr" and plain["reread"] == [], "VietOCR đọc rỗng: không thay dòng nào"
    with ev.image_only(), ev.server_vietocr(None):
        tesseract_only = service.recognize_document(str(pdf), from_image=True)
    assert tesseract_only["method"] == "tesseract" and tesseract_only["pipeline"] == service.PIPELINE_VERSION
    expected = tesseract_only["fields"]
    assert plain["fields"] == expected, "không thay dòng nào thì kết quả trùng Tesseract của server"

    day, month, year = doc["answer"]["issuedDate"].split("/")
    fixed = f"Hà Nội, ngày {int(day) % 28 + 1} tháng {month} năm {year}"
    from server.services import vietocr_service

    original = vietocr_service.line_reader
    with ev.image_only(), ev.server_vietocr(lambda _crop: fixed):
        result = service.recognize_document(str(pdf), from_image=True)
    assert vietocr_service.line_reader is original, "trả lại bộ đọc VietOCR của server sau khi đo"
    assert "ngày" in result["reread"] and result["pipeline"] == service.PIPELINE_VERSION + "+vietocr"
    assert result["fields"]["issuedDate"] == f"{int(day) % 28 + 1:02d}/{month}/{year}", "ngày lấy từ dòng VietOCR"
    assert result["fields"]["typeName"] == expected["typeName"], "dòng khác giữ chữ Tesseract"


def test_vietocr_is_off_without_model_dir_and_falls_back_when_the_model_is_broken(tmp_path, monkeypatch, caplog):
    from server.services import vietocr_service

    vietocr_service.line_reader.cache_clear()
    monkeypatch.delenv(vietocr_service.ENV_DIR, raising=False)
    with caplog.at_level("WARNING"):
        assert vietocr_service.line_reader() is None, "chưa cấu hình thì OCR chỉ dùng Tesseract"
    assert "VietOCR" not in caplog.text, "chưa cấu hình là bình thường, không cảnh báo, không thử nạp"
    vietocr_service.line_reader.cache_clear()
    monkeypatch.setenv(vietocr_service.ENV_DIR, str(tmp_path))
    with caplog.at_level("WARNING"):
        assert vietocr_service.line_reader() is None, "thiếu file mô hình: không làm hỏng OCR"
    assert "Không nạp được VietOCR" in caplog.text
    vietocr_service.line_reader.cache_clear()


def test_line_segments_drop_boxes_outside_the_image():
    line = _line("Số:", (600, 10, 640, 30), [(600, 10, 640, 30)])
    assert ocr.line_segments(line, width=595, height=40) == [], "khung nằm ngoài ảnh thì không cắt (PIL báo lỗi)"


def test_a_vietocr_failure_keeps_the_tesseract_result(tmp_path, caplog):
    pytest.importorskip("tesserocr")
    pytest.importorskip("pypdfium2")
    try:
        fonts = samples.find_fonts()
    except FileNotFoundError:
        pytest.skip("không có font tiếng Việt")
    from server.services import document_ocr_service as service

    pdf = tmp_path / "a.pdf"
    samples.render(samples.make_document(random.Random(3), 1), fonts).save(pdf, "PDF", resolution=150)
    with ev.image_only(), ev.server_vietocr(None):
        expected = service.recognize_document(str(pdf), from_image=True)

    def broken(_crop):
        raise ValueError("mô hình hỏng")

    with ev.image_only(), ev.server_vietocr(broken), caplog.at_level("WARNING"):
        result = service.recognize_document(str(pdf), from_image=True)
    assert result["fields"] == expected["fields"] and result["method"] == "tesseract", "lỗi VietOCR: giữ Tesseract"
    assert "giữ kết quả Tesseract" in caplog.text and "mô hình hỏng" in caplog.text
