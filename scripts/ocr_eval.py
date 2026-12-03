"""Đo OCR gợi ý thông tin văn bản trên một bộ PDF có đáp án soát tay.

    python scripts/ocr_eval.py --pdf-dir D:\\ocr\\pdf --answers D:\\ocr\\dap_an.xlsx --out D:\\ocr\\ket_qua
    python scripts/ocr_eval.py ... --from-image      # bắt buộc nhận dạng ảnh (bỏ qua lớp chữ PDF)

Đầu vào
- --pdf-dir: thư mục chứa các PDF cần đo.
- --answers: file đáp án .csv (UTF-8) hoặc .xlsx, mỗi dòng một PDF. Cột (tên tiếng Anh hoặc tiếng Việt):
  file/Tệp, typeName/Tên loại, code/Số ký hiệu, issuedDate/Ngày ban hành, organName/Cơ quan ban hành,
  subject/Trích yếu. Ô đáp án để trống thì trường đó không tính cho PDF đó.
  Cột tùy chọn group/Nhóm (hoặc variant): nhóm để tách kết quả, ví dụ "scan đẹp", "scan mờ", "có dấu đỏ".

Đầu ra (trong --out)
- chi_tiet.csv: từng PDF, từng trường: đáp án, kết quả OCR, đúng/sai, CER, điểm tin cậy, cách đọc.
- tong_hop.json, tong_hop.md: tỉ lệ đúng theo trường, tỉ lệ văn bản đúng cả 5 trường, thời gian p50/p95.

Dữ liệu thật của khách hàng: để PDF và kết quả ở samples_local/ hoặc ngoài repo; chi_tiet.csv có nội dung
văn bản nên KHÔNG commit, KHÔNG gửi ra ngoài. Chỉ tong_hop.md (số tổng hợp) được đưa vào báo cáo.
Cần cài: pip install -r requirements-ocr.txt (pypdfium2, tesserocr, Pillow).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

FIELDS = ("typeName", "code", "issuedDate", "organName", "subject")
FIELD_LABELS = {
    "typeName": "Tên loại",
    "code": "Số, ký hiệu",
    "issuedDate": "Ngày ban hành",
    "organName": "Cơ quan ban hành",
    "subject": "Trích yếu",
}
COLUMN_ALIASES = {
    "file": ("file", "tệp", "tep", "tên file", "ten file"),
    "typeName": ("typename", "tên loại", "ten loai", "tên loại văn bản"),
    "code": ("code", "số ký hiệu", "so ky hieu", "số, ký hiệu", "số và ký hiệu"),
    "issuedDate": ("issueddate", "ngày ban hành", "ngay ban hanh", "ngày ký"),
    "organName": ("organname", "cơ quan ban hành", "co quan ban hanh"),
    "subject": ("subject", "trích yếu", "trich yeu", "trích yếu nội dung"),
    "group": ("group", "nhóm", "nhom", "variant"),
}
_DATE = re.compile(r"^\s*(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4})\s*$")


# --- So khớp và độ đo ----------------------------------------------------------------


def _nfc(value) -> str:
    return unicodedata.normalize("NFC", str(value or ""))


def normalize(field: str, value) -> str:
    """Chuẩn hóa trước khi so: không phân biệt hoa thường, khoảng trắng thừa, dấu câu ở hai đầu."""
    text = " ".join(_nfc(value).casefold().split()).strip(" .,;:")
    if field == "code":
        return re.sub(r"\s+", "", text)
    if field == "issuedDate":
        match = _DATE.match(text)
        if match:
            day, month, year = (int(part) for part in match.groups())
            return f"{day:02d}/{month:02d}/{year:04d}"
    return text


def edit_distance(a: str, b: str) -> int:
    """Số phép thêm, xóa, thay ký tự tối thiểu (Levenshtein)."""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        current = [i]
        for j, char_b in enumerate(b, start=1):
            current.append(min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + (char_a != char_b),
            ))
        previous = current
    return previous[-1]


def cer(expected: str, got: str) -> float:
    """Tỉ lệ lỗi ký tự trên chuỗi đã chuẩn hóa; đáp án rỗng thì không tính."""
    if not expected:
        return math.nan
    return edit_distance(expected, got) / len(expected)


def percentile(values, q: float) -> float | None:
    """Phân vị theo hạng gần nhất (nearest-rank): p50 = trung vị, p95."""
    ordered = sorted(values)
    if not ordered:
        return None
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def score_document(answer: dict, result: dict) -> list[dict]:
    """Một dòng mỗi trường có đáp án: correct / wrong / missing."""
    fields = result.get("fields") or {}
    confidence = result.get("field_confidence") or {}
    rows = []
    for field in FIELDS:
        expected = normalize(field, answer.get(field, ""))
        if not expected:
            continue
        got = normalize(field, fields.get(field, ""))
        if not got:
            outcome = "missing"
        elif got == expected:
            outcome = "correct"
        else:
            outcome = "wrong"
        rows.append({
            "field": field,
            "expected": _nfc(answer.get(field, "")).strip(),
            "got": _nfc(fields.get(field, "")).strip(),
            "outcome": outcome,
            "cer": round(cer(expected, got), 4),
            "confidence": confidence.get(field),
        })
    return rows


def summarize(documents: list[dict], *, by_group=True) -> dict:
    """documents: [{"file", "group", "method", "seconds", "rows", "error"}]."""
    per_field = {}
    for field in FIELDS:
        rows = [row for doc in documents for row in doc["rows"] if row["field"] == field]
        counts = {outcome: sum(1 for row in rows if row["outcome"] == outcome)
                  for outcome in ("correct", "wrong", "missing")}
        cers = [row["cer"] for row in rows if not math.isnan(row["cer"])]
        per_field[field] = {
            "samples": len(rows),
            **counts,
            "accuracy": round(counts["correct"] / len(rows), 4) if rows else None,
            "mean_cer": round(sum(cers) / len(cers), 4) if cers else None,
        }
    scored = [doc for doc in documents if not doc.get("error")]
    complete = [doc for doc in scored if len(doc["rows"]) == len(FIELDS)]
    all_right = sum(1 for doc in complete if all(row["outcome"] == "correct" for row in doc["rows"]))
    seconds = [doc["seconds"] for doc in scored]
    methods = {}
    for doc in scored:
        methods[doc["method"]] = methods.get(doc["method"], 0) + 1
    return {
        "documents": len(documents),
        "errors": sum(1 for doc in documents if doc.get("error")),
        "fields": per_field,
        "documents_with_all_answers": len(complete),
        "documents_all_correct": all_right,
        "all_correct_rate": round(all_right / len(complete), 4) if complete else None,
        "seconds": {
            "p50": percentile(seconds, 50),
            "p95": percentile(seconds, 95),
            "mean": round(sum(seconds) / len(seconds), 3) if seconds else None,
        },
        "methods": methods,
        "groups": {
            group: summarize([doc for doc in documents if doc.get("group") == group], by_group=False)
            for group in sorted({doc.get("group") for doc in documents if doc.get("group")})
        } if by_group else {},
    }


def _percent(value) -> str:
    return "–" if value is None else f"{value * 100:.1f}%".replace(".", ",")


def _number(value, digits=3) -> str:
    return "–" if value is None else f"{value:.{digits}f}".replace(".", ",")


def summary_markdown(summary: dict, config: dict) -> str:
    lines = [
        "# Kết quả đo OCR gợi ý thông tin văn bản",
        "",
        f"- Thời điểm đo: {config['measured_at']}",
        f"- Bộ dữ liệu: {summary['documents']} PDF ({summary['errors']} PDF lỗi khi đọc)",
        f"- Cách đọc: {'bắt buộc nhận dạng ảnh (Tesseract)' if config['from_image'] else 'lớp chữ PDF trước, không có thì Tesseract'}",
        f"- Pipeline: {config.get('pipeline') or '–'}",
        "",
        "| Trường | Số mẫu | Đúng | Sai | Bỏ trống | Tỉ lệ đúng | CER trung bình |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for field in FIELDS:
        item = summary["fields"][field]
        lines.append(
            f"| {FIELD_LABELS[field]} | {item['samples']} | {item['correct']} | {item['wrong']} | "
            f"{item['missing']} | {_percent(item['accuracy'])} | {_percent(item['mean_cer'])} |"
        )
    seconds = summary["seconds"]
    lines += [
        "",
        f"- Văn bản đúng cả 5 trường: {summary['documents_all_correct']}/{summary['documents_with_all_answers']} "
        f"({_percent(summary['all_correct_rate'])})",
        f"- Thời gian mỗi văn bản: p50 {_number(seconds['p50'])} s, p95 {_number(seconds['p95'])} s, "
        f"trung bình {_number(seconds['mean'])} s",
        "- Số PDF theo cách đọc: " + (", ".join(f"{key} {value}" for key, value in sorted(summary["methods"].items())) or "–"),
        "",
    ]
    if summary.get("groups"):
        lines += [
            "Theo nhóm:",
            "",
            "| Nhóm | Số PDF | " + " | ".join(FIELD_LABELS[field] for field in FIELDS) + " | Đúng cả 5 trường | p50 (s) |",
            "|---|---:|" + "---:|" * (len(FIELDS) + 2),
        ]
        for group, item in summary["groups"].items():
            lines.append(
                f"| {group} | {item['documents']} | "
                + " | ".join(_percent(item["fields"][field]["accuracy"]) for field in FIELDS)
                + f" | {_percent(item['all_correct_rate'])} | {_number(item['seconds']['p50'])} |"
            )
        lines.append("")
    lines += [
        "So khớp sau khi chuẩn hóa: không phân biệt hoa thường, bỏ khoảng trắng thừa và dấu câu ở hai đầu; "
        "số ký hiệu bỏ mọi khoảng trắng; ngày đưa về dd/mm/yyyy. CER = số ký tự cần sửa / số ký tự đáp án.",
        "",
    ]
    return "\n".join(lines)


# --- Đọc đáp án ----------------------------------------------------------------------


def _canonical_column(header) -> str | None:
    key = " ".join(_nfc(header).casefold().replace("(*)", "").split())
    for column, aliases in COLUMN_ALIASES.items():
        if key in aliases:
            return column
    return None


def read_answers(path: Path) -> list[dict]:
    path = Path(path)
    if path.suffix.casefold() == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = [list(row) for row in workbook.worksheets[0].iter_rows(values_only=True)]
        finally:
            workbook.close()
    else:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
    if not rows:
        raise ValueError("File đáp án rỗng.")
    columns = [_canonical_column(header) for header in rows[0]]
    if "file" not in columns:
        raise ValueError("File đáp án thiếu cột file (hoặc Tệp).")
    answers = []
    for raw in rows[1:]:
        item = {column: ("" if value is None else str(value).strip())
                for column, value in zip(columns, raw) if column}
        if item.get("file"):
            answers.append(item)
    return answers


# --- Chạy đo -------------------------------------------------------------------------


def evaluate(pdf_dir: Path, answers: list[dict], *, recognize, from_image=False, limit=None) -> list[dict]:
    documents = []
    for answer in answers[:limit] if limit else answers:
        path = Path(pdf_dir) / answer["file"]
        started = time.perf_counter()
        try:
            if not path.is_file():
                raise FileNotFoundError(f"Không thấy {answer['file']}")
            result = recognize(str(path), from_image=from_image)
            error = ""
        except Exception as exc:  # một PDF lỗi không làm dừng cả lượt đo
            result, error = {}, f"{type(exc).__name__}: {exc}"
        documents.append({
            "file": answer["file"],
            "group": answer.get("group", ""),
            "method": result.get("method", ""),
            "seconds": round(time.perf_counter() - started, 3),
            "rows": [] if error else score_document(answer, result),
            "error": error,
            "pipeline": result.get("pipeline", ""),
        })
    return documents


def write_outputs(out_dir: Path, documents: list[dict], summary: dict, config: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "chi_tiet.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file", "method", "seconds", "field", "expected", "got", "outcome", "cer", "confidence", "error"])
        for doc in documents:
            if doc["error"]:
                writer.writerow([doc["file"], "", doc["seconds"], "", "", "", "error", "", "", doc["error"]])
            for row in doc["rows"]:
                writer.writerow([doc["file"], doc["method"], doc["seconds"], row["field"], row["expected"],
                                 row["got"], row["outcome"], row["cer"], row["confidence"], ""])
    (out_dir / "tong_hop.json").write_text(
        json.dumps({"config": config, "summary": summary}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "tong_hop.md").write_text(summary_markdown(summary, config), encoding="utf-8")


def check_output_dir(out_dir: Path) -> Path:
    """Không ghi kết quả (có nội dung văn bản) vào repo, trừ samples_local/ đã loại khỏi Git."""
    resolved = Path(out_dir).resolve()
    allowed = (REPO / "samples_local").resolve()
    if resolved.is_relative_to(REPO.resolve()) and not resolved.is_relative_to(allowed):
        raise ValueError("Thư mục kết quả nằm trong repo: hãy dùng thư mục ngoài repo hoặc samples_local/.")
    return resolved


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Đo OCR gợi ý thông tin văn bản trên PDF có đáp án.")
    parser.add_argument("--pdf-dir", required=True, type=Path)
    parser.add_argument("--answers", required=True, type=Path, help=".csv (UTF-8) hoặc .xlsx")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--from-image", action="store_true", help="bỏ qua lớp chữ PDF, luôn dùng Tesseract")
    parser.add_argument("--limit", type=int, default=None, help="chỉ đo N PDF đầu (chạy thử)")
    args = parser.parse_args(argv)
    try:
        out_dir = check_output_dir(args.out)
        answers = read_answers(args.answers)
    except (ValueError, OSError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 2
    from server.services.document_ocr_service import recognize_document

    documents = evaluate(args.pdf_dir, answers, recognize=recognize_document,
                         from_image=args.from_image, limit=args.limit)
    summary = summarize(documents)
    config = {
        "measured_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "from_image": args.from_image,
        "pipeline": next((doc["pipeline"] for doc in documents if doc["pipeline"]), ""),
        "answers_file": args.answers.name,
    }
    write_outputs(out_dir, documents, summary, config)
    print(summary_markdown(summary, config))
    print(f"Đã ghi: {out_dir / 'tong_hop.md'}, {out_dir / 'chi_tiet.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
