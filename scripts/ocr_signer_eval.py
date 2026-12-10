"""Đo gợi ý "Người ký" (lát OB8) trên PDF thật có đáp án.

Đáp án: file Excel xuất từ dự án (sheet "Văn bản"; dòng tiêu đề có "Tên file" và "Người ký").
Khớp tên mô phỏng đúng cách máy chủ chạy: đi theo thứ tự file, tên đã "nhập" là đáp án của các file trước đó
(như người nhập lưu lần lượt). Đúng = trùng nguyên văn; "đúng bỏ dấu" = trùng khi bỏ dấu, không phân biệt hoa thường
(đáp án có thể viết khác dấu: "Trinh Đình Cần").

    python scripts/ocr_signer_eval.py <thư mục PDF> <đáp án .xlsx> [--from-image] [--out kết_quả.json]
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.services.signer_service import choose_signer, plain  # noqa: E402


def read_answers(path: Path) -> list[tuple[str, str]]:
    import openpyxl

    workbook = openpyxl.load_workbook(path, read_only=True)
    sheet = workbook["Văn bản"] if "Văn bản" in workbook.sheetnames else workbook.worksheets[0]
    rows = list(sheet.iter_rows(values_only=True))
    for index, row in enumerate(rows):
        labels = [str(value or "").strip() for value in row]
        if "Tên file" in labels and "Người ký" in labels:
            file_col, signer_col = labels.index("Tên file"), labels.index("Người ký")
            return [(str(r[file_col]).strip(), str(r[signer_col] or "").strip())
                    for r in rows[index + 1:] if r[file_col]]
    raise SystemExit("Không thấy dòng tiêu đề có 'Tên file' và 'Người ký'")


def evaluate(pdf_dir: Path, answers, *, from_image=False, read=None) -> dict:
    import pypdfium2 as pdfium

    from server.services.document_ocr_service import PDF_LOCK, read_signer_candidates

    read = read or read_signer_candidates
    known, rows = Counter(), []
    for filename, expected in answers:
        start = time.perf_counter()
        with PDF_LOCK, pdfium.PdfDocument(str(pdf_dir / filename)) as document:
            candidates = read(document, from_image=from_image)
        seconds = time.perf_counter() - start
        raw, _ = choose_signer(candidates, Counter())
        got, matched = choose_signer(candidates, known)
        rows.append({"file": filename, "expected": expected, "candidates": candidates, "raw": raw,
                     "got": got, "matched": matched, "seconds": round(seconds, 3)})
        if expected:
            known[expected] += 1
    return summarize(rows)


def summarize(rows) -> dict:
    def count(key, loose=False):
        return sum(1 for row in rows if row[key] and (
            plain(row[key]) == plain(row["expected"]) if loose else row[key] == row["expected"]))

    times = sorted(row["seconds"] for row in rows)
    return {
        "documents": len(rows),
        "raw_exact": count("raw"), "raw_loose": count("raw", True),
        "exact": count("got"), "loose": count("got", True),
        "filled": sum(1 for row in rows if row["got"]),
        "wrong": [row for row in rows if row["got"] and plain(row["got"]) != plain(row["expected"])],
        "empty": sum(1 for row in rows if not row["got"]),
        "p50": times[len(times) // 2] if times else None,
        "p95": times[min(len(times) - 1, int(len(times) * 0.95))] if times else None,
        "rows": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf_dir", type=Path)
    parser.add_argument("answers", type=Path)
    parser.add_argument("--from-image", action="store_true", help="bỏ qua lớp chữ PDF, luôn đọc ảnh")
    parser.add_argument("--out", type=Path, help="ghi chi tiết từng file (JSON)")
    args = parser.parse_args(argv)
    summary = evaluate(args.pdf_dir, read_answers(args.answers), from_image=args.from_image)
    total = summary["documents"]
    print(f"Văn bản: {total}")
    print(f"Không khớp tên: đúng {summary['raw_exact']}/{total}, đúng bỏ dấu {summary['raw_loose']}/{total}")
    print(f"Có khớp tên:    đúng {summary['exact']}/{total}, đúng bỏ dấu {summary['loose']}/{total}; "
          f"điền {summary['filled']}, để trống {summary['empty']}, điền sai {len(summary['wrong'])}")
    for row in summary["wrong"]:
        print(f"  sai: {row['file']}: '{row['got']}' (đáp án '{row['expected']}')")
    print(f"Thời gian đọc người ký: p50 {summary['p50']:.2f} s, p95 {summary['p95']:.2f} s")
    if args.out:
        args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
