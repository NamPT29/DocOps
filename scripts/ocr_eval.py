"""Đo OCR gợi ý thông tin văn bản trên một bộ PDF có đáp án soát tay.

    python scripts/ocr_eval.py --pdf-dir D:\\ocr\\pdf --answers D:\\ocr\\dap_an.xlsx --out D:\\ocr\\ket_qua
    python scripts/ocr_eval.py ... --from-image      # bắt buộc nhận dạng ảnh (bỏ qua lớp chữ PDF)
    python scripts/ocr_eval.py ... --engine paddle   # đổi bộ đọc ảnh (OB2), mặc định tesseract

Bộ đọc ảnh (--engine): tesseract (sản phẩm đang dùng), paddle (PaddleOCR PP-OCRv5), paddle_vietocr (phát hiện dòng
PP-OCRv5 + nhận dạng VietOCR vgg_transformer bản ONNX, --vietocr-onnx), tesseract_vietocr (kết hợp: Tesseract như
server, VietOCR chỉ đọc lại dòng "Số:" và dòng "ngày … tháng … năm", --vietocr-onnx), surya (Surya OCR). Chỉ thay bước đọc ảnh vùng đầu trang và cột trái
(cùng vùng cắt, cùng độ phân giải); lớp chữ PDF, trích 5 trường, chấm điểm giữ nguyên code của server.
Thư viện của bộ đọc khác Tesseract chỉ import khi chọn, cài riêng: pip install -r requirements-ocr-bench.txt.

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
import os
import platform
import re
import sys
import time
import unicodedata
from contextlib import closing, contextmanager, nullcontext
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
ENGINES = ("tesseract", "paddle", "paddle_vietocr", "tesseract_vietocr", "surya")
ENGINE_LABELS = {
    "tesseract": "Tesseract (vie)",
    "paddle": "PaddleOCR PP-OCRv5 (PP-OCRv5_server_det + latin_PP-OCRv5_mobile_rec)",
    "paddle_vietocr": "PP-OCRv5_server_det + VietOCR vgg_transformer (ONNX)",
    "tesseract_vietocr": "Kết hợp: Tesseract (vie) đọc đầu trang, VietOCR vgg_transformer (ONNX) đọc lại dòng số và dòng ngày",
    "surya": "Surya OCR",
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
        f"- Bộ đọc ảnh: {ENGINE_LABELS.get(config.get('engine') or 'tesseract')}",
        "- Cách đọc: " + ("chỉ lấy kết quả đọc ảnh (--image-only)" if config.get("image_only") else
                          "đọc ảnh như server: lớp chữ yếu mà ảnh ít trường hơn thì giữ lớp chữ (--from-image)"
                          if config["from_image"] else "lớp chữ PDF trước, thiếu thì đọc ảnh"),
        f"- Pipeline: {config.get('pipeline') or '–'}",
        f"- Máy: {config.get('machine') or '–'}",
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
        f"- Thời gian mỗi văn bản (chỉ đọc trang 1, nên cũng là mỗi trang): p50 {_number(seconds['p50'])} s, p95 {_number(seconds['p95'])} s, "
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


# --- Bộ đọc ảnh khác Tesseract (OB2) ----------------------------------------------------


def lines_to_text(boxes, *, row_overlap=0.5) -> str:
    """Ghép các dòng chữ có tọa độ [(x0, y0, x1, y1, chữ)] thành văn bản như Tesseract đọc đầu trang.

    Hai đoạn cùng một hàng (chồng nhau theo chiều dọc quá ``row_overlap`` chiều cao đoạn thấp hơn) ghép thành một dòng
    theo thứ tự trái sang phải, như Tesseract ghép cột trái với quốc hiệu, ngày tháng cột phải (server đã tách lại bằng
    _left_part và PLACE_DATE); các hàng xếp từ trên xuống.
    """
    rows = []
    for box in sorted((box for box in boxes if str(box[4]).strip()), key=lambda box: (box[1], box[0])):
        x0, y0, x1, y1, _text = box
        for row in rows:
            top, bottom = max(y0, row["y0"]), min(y1, row["y1"])
            if bottom - top > row_overlap * min(y1 - y0, row["y1"] - row["y0"]):
                row["boxes"].append(box)
                row["y0"], row["y1"] = min(y0, row["y0"]), max(y1, row["y1"])
                break
        else:
            rows.append({"y0": y0, "y1": y1, "boxes": [box]})
    rows.sort(key=lambda row: row["y0"])
    return "\n".join(" ".join(str(box[4]).strip() for box in sorted(row["boxes"], key=lambda box: box[0]))
                     for row in rows)


def html_to_lines(html: str) -> list[str]:
    """Chữ của một khối Surya (HTML): <br>, thẻ khối thành xuống dòng, bỏ thẻ, giải mã &amp;..."""
    import html as html_module

    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d|tr)>", "\n", html or "")
    text = html_module.unescape(re.sub(r"<[^>]+>", " ", text))
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def _bgr(image):
    import numpy as np

    return np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])


def _paddle_reader(_options):
    from paddleocr import PaddleOCR

    engine = PaddleOCR(lang="vi", ocr_version="PP-OCRv5", use_doc_orientation_classify=False,
                       use_doc_unwarping=False, use_textline_orientation=False)

    def read(image):
        result = engine.predict(_bgr(image))[0]
        return lines_to_text([(*map(float, box), text) for box, text in zip(result["rec_boxes"], result["rec_texts"])])
    return read


VIETOCR_HEIGHT, VIETOCR_MIN_WIDTH, VIETOCR_MAX_WIDTH = 32, 32, 512  # config/base.yml của VietOCR
VIETOCR_SOS, VIETOCR_EOS, VIETOCR_SPECIAL = 1, 2, 4  # vietocr.model.vocab.Vocab: pad, sos, eos, mask rồi tới chữ
VIETOCR_MAX_LENGTH = 128  # vietocr.tool.translate.translate


def vietocr_input(image):
    """Ảnh một dòng chữ thành mảng (1, 3, 32, W) như vietocr.tool.translate.process_input (W làm tròn 10, 32–512)."""
    import numpy as np
    from PIL import Image

    width, height = image.size
    new_width = math.ceil(int(VIETOCR_HEIGHT * width / height) / 10) * 10
    new_width = min(max(new_width, VIETOCR_MIN_WIDTH), VIETOCR_MAX_WIDTH)
    resized = image.convert("RGB").resize((new_width, VIETOCR_HEIGHT), Image.LANCZOS)
    return (np.asarray(resized).transpose(2, 0, 1) / 255)[np.newaxis].astype(np.float32)


def vietocr_decode(encoder, decoder, vocab: str, image) -> str:
    """Giải mã tham lam (greedy) như translate() của VietOCR, trên mô hình vgg_transformer xuất ONNX."""
    import numpy as np

    memory = encoder.run(None, {"img": vietocr_input(image)})[0]
    tokens = [VIETOCR_SOS]
    for _step in range(VIETOCR_MAX_LENGTH):
        output = decoder.run(None, {"tgt": np.array(tokens, dtype=np.int64)[:, None], "memory": memory})[0]
        token = int(output[0, -1].argmax())
        if token == VIETOCR_EOS:
            break
        tokens.append(token)
    return "".join(vocab[token - VIETOCR_SPECIAL] for token in tokens[1:]
                   if VIETOCR_SPECIAL <= token < VIETOCR_SPECIAL + len(vocab))


def vietocr_line_reader(options):
    """Nạp VietOCR vgg_transformer bản ONNX (--vietocr-onnx), trả về ``read(ảnh một dòng) -> chữ``.

    Bản .pth chính thức tải ở vocr.vn (chứng chỉ HTTPS hết hạn khi đo 09/12/2026); người dùng chọn bản ONNX
    vemines/vietocr-onnx trên Hugging Face (vgg_encoder.onnx, vgg_decoder.onnx, vocab.json).
    """
    import onnxruntime

    model_dir = Path(options.vietocr_onnx or os.environ.get("VIETOCR_ONNX_DIR") or "")
    if not (model_dir / "vgg_decoder.onnx").is_file():
        raise ValueError("Cần --vietocr-onnx: thư mục có vgg_encoder.onnx, vgg_decoder.onnx, vocab.json.")
    session = {"providers": ["CPUExecutionProvider"]}
    encoder = onnxruntime.InferenceSession(str(model_dir / "vgg_encoder.onnx"), **session)
    decoder = onnxruntime.InferenceSession(str(model_dir / "vgg_decoder.onnx"), **session)
    vocab = json.loads((model_dir / "vocab.json").read_text(encoding="utf-8"))
    return lambda image: vietocr_decode(encoder, decoder, vocab, image)


def _paddle_vietocr_reader(options):
    """Phát hiện dòng PP-OCRv5_server_det, nhận dạng từng dòng VietOCR vgg_transformer (bản ONNX, --vietocr-onnx)."""
    from paddleocr import TextDetection

    read_line = vietocr_line_reader(options)
    detector = TextDetection(model_name="PP-OCRv5_server_det")

    def read(image):
        boxes = []
        for polygon in detector.predict(_bgr(image))[0]["dt_polys"]:
            xs, ys = [float(point[0]) for point in polygon], [float(point[1]) for point in polygon]
            pad = 0.1 * (max(ys) - min(ys))
            boxes.append((max(0, min(xs) - pad), max(0, min(ys) - pad),
                          min(image.width, max(xs) + pad), min(image.height, max(ys) + pad)))
        return lines_to_text([(*box, read_line(image.crop(box))) for box in boxes])
    return read


def _surya_reader(_options):
    from surya.recognition import RecognitionPredictor

    predictor = RecognitionPredictor()

    def read(image):
        page = predictor([image.convert("RGB")])[0]
        lines = []
        for block in sorted(page.blocks, key=lambda block: block.reading_order):
            if not block.skipped:
                lines += html_to_lines(block.html)
        return "\n".join(lines)
    return read


# --- Kết hợp Tesseract + VietOCR: chỉ đọc lại dòng số và dòng ngày -------------------------
#
# Tesseract vẫn đọc cả đầu trang và cột trái như server. Chữ in sẵn "Số:" và "ngày … tháng … năm" thường vẫn
# đọc được dù phần số viết tay chèn vào thì không, nên dùng chúng làm MỐC: lấy khung dòng Tesseract tìm thấy,
# cắt dòng đó (tách đoạn ở khoảng trống lớn giữa hai cột), cho VietOCR đọc lại rồi thay đúng dòng đó trong chữ
# Tesseract. Các dòng khác (tên loại, cơ quan, trích yếu) giữ nguyên chữ Tesseract; trích 5 trường vẫn là code
# server. Không thấy mốc thì giữ nguyên Tesseract (không chạy phát hiện dòng PP-OCRv5).

CODE_ANCHOR = re.compile(r"(?i)^\W{0,3}s[ốồổỗộoôóòỏõọ]\s*[:;.,]")
DATE_ANCHOR = re.compile(r"(?i)ng[àaáảãạ]y.*(th[áaàảãạ]ng|n[ăaắằẳẵặ]m)|th[áaàảãạ]ng.*n[ăaắằẳẵặ]m")
SEGMENT_GAP = 2.0  # khoảng trống > 2 lần chiều cao dòng giữa hai chữ: tách đoạn (cột trái / cột phải)
DATE_GROW_RIGHT = 4.0  # dòng ngày: nới sang phải 4 lần chiều cao dòng (năm viết tay sau chữ "năm" in sẵn)


def find_anchor(lines, pattern):
    """Dòng đầu tiên (theo thứ tự Tesseract) có chữ khớp mốc; lines: [{"text", "box", "words"}]."""
    return next((line for line in lines if pattern.search(line["text"] or "")), None)


def line_segments(line, *, width, height, grow_right=0.0, gap=SEGMENT_GAP):
    """Các khung cần đọc lại của một dòng: tách ở khoảng trống lớn giữa các chữ, đệm trên dưới, kẹp trong ảnh."""
    x0, y0, x1, y1 = line["box"]
    tall = max(1, y1 - y0)
    words = sorted(line.get("words") or [], key=lambda box: box[0])
    groups = []
    for box in words:
        if groups and box[0] - groups[-1][2] <= gap * tall:
            last = groups[-1]
            groups[-1] = (last[0], min(last[1], box[1]), max(last[2], box[2]), max(last[3], box[3]))
        else:
            groups.append(tuple(box))
    if not groups:
        groups = [(x0, y0, x1, y1)]
    pad_y, pad_x = 0.15 * tall, 0.3 * tall
    boxes = []
    for index, (gx0, gy0, gx1, gy1) in enumerate(groups):
        right = gx1 + pad_x + (grow_right * tall if index == len(groups) - 1 else 0)
        boxes.append((max(0, int(gx0 - pad_x)), max(0, int(min(gy0, y0) - pad_y)),
                      min(width, int(right)), min(height, int(max(gy1, y1) + pad_y))))
    return boxes


def substitute_line(raw: str, old: str, new: str) -> tuple[str, bool]:
    """Thay MỘT lần dòng chữ Tesseract ``old`` bằng ``new``; không thấy (hoặc new rỗng) thì giữ nguyên."""
    old, new = (old or "").strip(), " ".join((new or "").split())
    if not old or not new or old not in raw:
        return raw, False
    return raw.replace(old, new, 1), True


def reread_anchors(raw, lines, image, read_line, *, anchors):
    """Đọc lại bằng VietOCR các dòng mốc trong ``lines`` của ``image``; trả (chữ mới, tên các mốc đã thay)."""
    done, seen = [], set()
    for name, pattern, grow_right in anchors:
        line = find_anchor(lines, pattern)
        if not line or id(line) in seen:
            continue
        seen.add(id(line))
        boxes = line_segments(line, width=image.width, height=image.height, grow_right=grow_right)
        new = "  ".join(text for text in (read_line(image.crop(box)).strip() for box in boxes) if text)
        raw, replaced = substitute_line(raw, line["text"], new)
        if replaced:
            done.append(name)
    return raw, done


def tesseract_lines(engine) -> list[dict]:
    """Dòng chữ Tesseract vừa đọc: chữ, khung dòng, khung từng từ (gán từ vào dòng chứa tâm của từ)."""
    import tesserocr

    lines, words = [], []
    iterator = engine.GetIterator()
    if not iterator:
        return lines
    for item in tesserocr.iterate_level(iterator, tesserocr.RIL.TEXTLINE):
        box = item.BoundingBox(tesserocr.RIL.TEXTLINE)
        if box:
            lines.append({"text": (item.GetUTF8Text(tesserocr.RIL.TEXTLINE) or "").strip(), "box": box, "words": []})
    iterator = engine.GetIterator()
    for item in tesserocr.iterate_level(iterator, tesserocr.RIL.WORD):
        box = item.BoundingBox(tesserocr.RIL.WORD)
        if box:
            words.append(box)
    for box in words:
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        for line in lines:
            x0, y0, x1, y1 = line["box"]
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                line["words"].append(box)
                break
    return lines


HEADER_ANCHORS = (("ngày", DATE_ANCHOR, DATE_GROW_RIGHT), ("số", CODE_ANCHOR, 0.0))
LEFT_ANCHORS = (("số", CODE_ANCHOR, 0.0),)


@contextmanager
def tesseract_vietocr_reader(options, read_line=None):
    """Thay _ocr_page của server: Tesseract như server, rồi VietOCR đọc lại dòng số (cột trái, đầu trang) và dòng ngày."""
    import tesserocr

    from server.services import document_ocr_service as service

    read_line = read_line or vietocr_line_reader(options)
    last = {"anchors": []}

    def ocr_page(page, scale, header_crop, left_crop, word_scores):
        directory = service.model_directory().name
        with closing(page.render(scale=scale, crop=header_crop)) as bitmap:
            header_image = bitmap.to_pil()
        with tesserocr.PyTessBaseAPI(path=directory, lang="vie", psm=tesserocr.PSM.AUTO) as engine:
            raw, confidence = service._tesseract(engine, header_image, word_scores)
            header_lines = tesseract_lines(engine)
        with closing(page.render(scale=scale, crop=left_crop)) as bitmap:
            left_image = bitmap.to_pil()
        for psm in (tesserocr.PSM.AUTO, service.LEFT_PSM):  # như _ocr_page của server
            with tesserocr.PyTessBaseAPI(path=directory, lang="vie", psm=psm) as engine:
                left_raw, _left_confidence = service._tesseract(engine, left_image, word_scores)
                left_lines = tesseract_lines(engine)
            if service.first_code(left_raw):
                break
        raw, header_done = reread_anchors(raw, header_lines, header_image, read_line, anchors=HEADER_ANCHORS)
        left_raw, left_done = reread_anchors(left_raw, left_lines, left_image, read_line, anchors=LEFT_ANCHORS)
        last["anchors"] = sorted(set(header_done) | set(left_done))
        return raw, left_raw, confidence

    def recognize(path, *, from_image=False):
        last["anchors"] = []
        result = service.recognize_document(path, from_image=from_image)
        if result.get("method") == "tesseract":
            result["method"] = "tesseract_vietocr: " + (", ".join(last["anchors"]) or "không thấy mốc")
        return result

    original = service._ocr_page
    service._ocr_page = ocr_page
    try:
        yield recognize
    finally:
        service._ocr_page = original


READERS = {"paddle": _paddle_reader, "paddle_vietocr": _paddle_vietocr_reader, "surya": _surya_reader}


@contextmanager
def image_reader(read, engine="image"):
    """Thay bước đọc ảnh của server (_ocr_page) bằng ``read(ảnh PIL) -> chữ`` trong khối with.

    Cùng vùng cắt (đầu trang, cột trái) và cùng độ phân giải server render; cột trái đọc một lần.
    """
    from server.services import document_ocr_service as service

    def ocr_page(page, scale, header_crop, left_crop, _word_scores):
        with closing(page.render(scale=scale, crop=header_crop)) as bitmap:
            raw = read(bitmap.to_pil())
        with closing(page.render(scale=scale, crop=left_crop)) as bitmap:
            left_raw = read(bitmap.to_pil())
        return raw, left_raw, None

    def recognize(path, *, from_image=False):
        result = service.recognize_document(path, from_image=from_image)
        if result.get("method") == "tesseract":  # server ghi "tesseract" cho mọi lần đọc ảnh
            result["method"] = engine
        return result

    original = service._ocr_page
    service._ocr_page = ocr_page
    try:
        yield recognize
    finally:
        service._ocr_page = original


@contextmanager
def image_only():
    """--image-only: luôn lấy kết quả đọc ảnh.

    Server (recognize_document) dù --from-image vẫn giữ lớp chữ PDF khi lớp chữ "yếu" mà ảnh đọc được ít trường hơn
    (weak_layer, lát OCR5); để so sánh riêng bộ đọc ảnh thì tắt nhánh đó (weak_layer cần tesseract_available()).
    """
    from server.services import document_ocr_service as service

    original = service.tesseract_available
    service.tesseract_available = lambda: False
    try:
        yield
    finally:
        service.tesseract_available = original


def machine_description(engine: str) -> str:
    cpu = platform.processor() or platform.machine()
    try:
        cpu = next(line.split(":", 1)[1].strip() for line in open("/proc/cpuinfo", encoding="utf-8")
                   if line.startswith("model name"))
    except (OSError, StopIteration):
        pass
    threads = os.environ.get("OMP_NUM_THREADS") or os.environ.get("OMP_THREAD_LIMIT")
    return (f"{cpu}, {os.cpu_count()} luồng logic, CPU (không GPU)"
            + (f", giới hạn {threads} luồng" if threads else "") + f"; bộ đọc {engine}")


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
    parser.add_argument("--from-image", action="store_true", help="đọc ảnh như server (lớp chữ yếu vẫn có thể thắng)")
    parser.add_argument("--image-only", action="store_true",
                        help="luôn lấy kết quả đọc ảnh, không quay về lớp chữ PDF (so sánh riêng bộ đọc ảnh)")
    parser.add_argument("--limit", type=int, default=None, help="chỉ đo N PDF đầu (chạy thử)")
    parser.add_argument("--engine", choices=ENGINES, default="tesseract",
                        help="bộ đọc ảnh; khác tesseract cần pip install -r requirements-ocr-bench.txt")
    parser.add_argument("--vietocr-onnx", default=None,
                        help="thư mục mô hình VietOCR ONNX cho --engine paddle_vietocr, tesseract_vietocr "
                             "(hoặc biến VIETOCR_ONNX_DIR)")
    args = parser.parse_args(argv)
    try:
        out_dir = check_output_dir(args.out)
        answers = read_answers(args.answers)
    except (ValueError, OSError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 2
    args.from_image = args.from_image or args.image_only
    machine = machine_description(args.engine)  # trước khi nạp thư viện của bộ đọc (Paddle tự đặt OMP_NUM_THREADS)
    with image_only() if args.image_only else nullcontext():
        if args.engine == "tesseract":
            from server.services import document_ocr_service

            documents = evaluate(args.pdf_dir, answers, recognize=document_ocr_service.recognize_document,
                                 from_image=args.from_image, limit=args.limit)
        elif args.engine == "tesseract_vietocr":
            with tesseract_vietocr_reader(args) as recognize:
                documents = evaluate(args.pdf_dir, answers, recognize=recognize,
                                     from_image=args.from_image, limit=args.limit)
        else:
            with image_reader(READERS[args.engine](args), args.engine) as recognize:
                documents = evaluate(args.pdf_dir, answers, recognize=recognize,
                                     from_image=args.from_image, limit=args.limit)
    summary = summarize(documents)
    config = {
        "measured_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "from_image": args.from_image,
        "image_only": args.image_only,
        "engine": args.engine,
        "machine": machine,
        "pipeline": next((doc["pipeline"] for doc in documents if doc["pipeline"]), ""),
        "answers_file": args.answers.name,
    }
    write_outputs(out_dir, documents, summary, config)
    print(summary_markdown(summary, config))
    print(f"Đã ghi: {out_dir / 'tong_hop.md'}, {out_dir / 'chi_tiet.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
