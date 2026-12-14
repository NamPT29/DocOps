"""Đo OCR giảm bao nhiêu công gõ khi nhập liệu (lát OB9), từ kết quả đo đã có.

Đầu vào: chi_tiet.csv của scripts/ocr_eval.py (5 trường) và, nếu có, JSON của scripts/ocr_signer_eval.py
(trường Người ký). Không chạy lại OCR.

Cách tính (mỗi ô, trên chuỗi đã chuẩn hóa như ocr_eval: không phân biệt hoa thường, bỏ khoảng trắng thừa):
- Không có OCR: gõ toàn bộ đáp án = số ký tự đáp án.
- Có OCR: ô trống thì gõ toàn bộ; ô đúng thì không gõ gì; ô sai thì sửa = số phép thêm, xóa, thay ký tự
  (Levenshtein), nhưng không quá gõ lại từ đầu (xóa ô coi như một thao tác, không tính).
Đây là số ký tự phải gõ, không phải thời gian: chưa tính thời gian đọc PDF và soát lại ô OCR điền sẵn.

    python scripts/ocr_effort_eval.py <chi_tiet.csv> [--signer kq.json] [--out tong_hop.md]
"""

import argparse
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.ocr_eval import edit_distance, normalize  # noqa: E402

LABELS = {
    "typeName": "Tên loại",
    "code": "Số, ký hiệu",
    "issuedDate": "Ngày ban hành",
    "organName": "Cơ quan ban hành",
    "subject": "Trích yếu",
    "signer": "Người ký",
}


def keystrokes(field: str, expected, got) -> tuple[int, int, str]:
    """(ký tự phải gõ khi không có OCR, khi có OCR, loại ô: dung / sua / trong)."""
    want, have = normalize(field, expected), normalize(field, got)
    if not have:
        return len(want), len(want), "trong"
    if have == want:
        return len(want), 0, "dung"
    return len(want), min(edit_distance(want, have), len(want)), "sua"


def read_field_rows(path: Path) -> list[tuple[str, str, str]]:
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return [(row["field"], row["expected"], row["got"]) for row in csv.DictReader(handle)
                if row.get("outcome") != "error" and row.get("field")]


def read_signer_rows(path: Path) -> list[tuple[str, str, str]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [("signer", row["expected"], row["got"]) for row in data["rows"]]


def summarize(rows) -> dict:
    fields: dict[str, dict] = {}
    for field, expected, got in rows:
        before, after, kind = keystrokes(field, expected, got)
        if not before:
            continue
        stat = fields.setdefault(field, {"cells": 0, "dung": 0, "sua": 0, "trong": 0, "before": 0, "after": 0})
        stat["cells"] += 1
        stat[kind] += 1
        stat["before"] += before
        stat["after"] += after
    total = {key: sum(stat[key] for stat in fields.values())
             for key in ("cells", "dung", "sua", "trong", "before", "after")}
    for stat in [*fields.values(), total]:
        stat["saved"] = 1 - stat["after"] / stat["before"] if stat["before"] else 0.0
    return {"fields": fields, "total": total}


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%".replace(".", ",")


def to_markdown(summary: dict) -> str:
    lines = ["| Trường | Số ô | Ô đúng (không gõ) | Ô phải sửa | Ô trống (gõ hết) | Ký tự gõ khi không có OCR "
             "| Ký tự gõ khi có OCR | Giảm |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    order = [field for field in LABELS if field in summary["fields"]]
    for name, stat in [*((LABELS[f], summary["fields"][f]) for f in order), ("Tổng", summary["total"])]:
        lines.append(f"| {name} | {stat['cells']} | {stat['dung']} | {stat['sua']} | {stat['trong']} "
                     f"| {stat['before']} | {stat['after']} | {_pct(stat['saved'])} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("detail_csv", type=Path)
    parser.add_argument("--signer", type=Path, help="JSON của scripts/ocr_signer_eval.py --out")
    parser.add_argument("--out", type=Path, help="ghi bảng Markdown")
    args = parser.parse_args(argv)
    rows = read_field_rows(args.detail_csv)
    if args.signer:
        rows += read_signer_rows(args.signer)
    table = to_markdown(summarize(rows))
    print(table, end="")
    if args.out:
        args.out.write_text(table, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
