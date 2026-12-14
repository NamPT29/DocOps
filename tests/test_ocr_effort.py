"""Đo OCR giảm công gõ (scripts/ocr_effort_eval.py), lát OB9."""
import csv
import json

import pytest

from scripts import ocr_effort_eval as ef


@pytest.mark.parametrize("field, expected, got, result", [
    ("subject", "Về việc cử cán bộ", "Về việc cử cán bộ", (17, 0, "dung")),
    ("subject", "Về việc cử cán bộ", "", (17, 17, "trong")),
    ("subject", "Về việc cử cán bộ", "Vê việc cứ cán bộ", (17, 2, "sua")),
    ("organName", "BỘ Y TẾ", "bộ y tế", (7, 0, "dung")),
    ("issuedDate", "04/01/2005", "4/1/2005", (10, 0, "dung")),
    ("code", "01/QĐ-BYT", "01 / QĐ-BYT", (9, 0, "dung")),
])
def test_keystrokes_per_cell(field, expected, got, result):
    assert ef.keystrokes(field, expected, got) == result


def test_a_wrong_cell_never_costs_more_than_typing_it_again():
    assert ef.keystrokes("code", "02/QĐ", "xxxxxxxxxxxxxxxx") == (5, 5, "sua")


def test_summary_counts_cells_and_saving_and_skips_cells_without_answer():
    rows = [
        ("subject", "abcdefghij", "abcdefghij"),   # 10 -> 0
        ("subject", "abcdefghij", "abcdefghiX"),   # 10 -> 1
        ("code", "12/QĐ", ""),                     # 5 -> 5
        ("code", "", "12/QĐ"),                     # không có đáp án: bỏ qua
    ]
    summary = ef.summarize(rows)
    subject, code, total = summary["fields"]["subject"], summary["fields"]["code"], summary["total"]
    assert (subject["cells"], subject["dung"], subject["sua"], subject["before"], subject["after"]) == (2, 1, 1, 20, 1)
    assert (code["cells"], code["trong"], code["before"], code["after"], code["saved"]) == (1, 1, 5, 5, 0.0)
    assert (total["cells"], total["before"], total["after"]) == (3, 25, 6)
    assert total["saved"] == pytest.approx(1 - 6 / 25)


def test_reads_detail_csv_without_error_rows_and_signer_json(tmp_path):
    detail = tmp_path / "chi_tiet.csv"
    with detail.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file", "method", "seconds", "field", "expected", "got", "outcome", "cer", "confidence", "error"])
        writer.writerow(["a.pdf", "m", 1, "typeName", "Quyết định", "Quyết định", "correct", 0, "", ""])
        writer.writerow(["b.pdf", "", 1, "", "", "", "error", "", "", "hỏng"])
    signer = tmp_path / "kq.json"
    signer.write_text(json.dumps({"rows": [{"expected": "Lê Văn Bình", "got": ""}]}), encoding="utf-8")
    assert ef.read_field_rows(detail) == [("typeName", "Quyết định", "Quyết định")]
    assert ef.read_signer_rows(signer) == [("signer", "Lê Văn Bình", "")]


def test_main_prints_and_writes_the_table(tmp_path, capsys):
    detail = tmp_path / "chi_tiet.csv"
    detail.write_text("field,expected,got,outcome\nsubject,abcd,abcX,wrong\n", encoding="utf-8")
    signer = tmp_path / "kq.json"
    signer.write_text(json.dumps({"rows": [{"expected": "Lê Văn Bình", "got": "Lê Văn Bình"}]}), encoding="utf-8")
    out = tmp_path / "bang.md"
    assert ef.main([str(detail), "--signer", str(signer), "--out", str(out)]) == 0
    table = out.read_text(encoding="utf-8")
    assert table == capsys.readouterr().out
    assert "| Trích yếu | 1 | 0 | 1 | 0 | 4 | 1 | 75,0% |" in table
    assert "| Người ký | 1 | 1 | 0 | 0 | 11 | 0 | 100,0% |" in table
    assert "| Tổng | 2 | 1 | 1 | 0 | 15 | 1 | 93,3% |" in table
