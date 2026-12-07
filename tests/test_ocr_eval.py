"""Script đo OCR (scripts/ocr_eval.py) và bộ văn bản giả lập (scripts/make_ocr_samples.py), lát OCR2."""
import csv
import json
import random
from pathlib import Path

import pytest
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
