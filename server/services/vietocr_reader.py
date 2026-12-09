"""Bộ đọc ảnh học sâu cho OCR gợi ý thông tin văn bản (lát AI1): dò dòng PP-OCRv5 + nhận dạng VietOCR.

Hai mạng nơ-ron chạy bằng onnxruntime trên CPU, không cần PaddlePaddle hay PyTorch:
1. Dò dòng chữ (text detection): PP-OCRv5_server_det (mạng DB, Differentiable Binarization) cho bản đồ xác suất
   "điểm ảnh thuộc chữ"; ngưỡng hóa rồi lấy hình chữ nhật bao từng vùng (hậu xử lý DB của PaddleOCR).
2. Nhận dạng từng dòng (text recognition): VietOCR vgg_transformer (CNN VGG19 trích đặc trưng + Transformer giải mã),
   huấn luyện cho tiếng Việt có dấu; giải mã tham lam từng ký tự, xác suất ký tự dùng làm điểm tin cậy.

Đây đúng là cặp mô hình đã đo ở lát OB2 trên 111 văn bản thật (docs/ket-qua-ocr-sohoaocr.md): đúng cả 5 trường
21,6% so với 0% của Tesseract. Mô hình tải bằng scripts/download_ocr_models.py (ghim phiên bản, kiểm SHA-256).
Module này không import FastAPI hay CSDL; document_ocr_service chọn bộ đọc.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from threading import Lock

MODEL_FILES = ("det.onnx", "vgg_encoder.onnx", "vgg_encoder.onnx.data", "vgg_decoder.onnx", "vocab.json")

# Tiền xử lý / hậu xử lý dò dòng: giá trị trong inference.yml của PP-OCRv5_server_det (PaddleOCR 3.x).
DET_MEAN = (0.485, 0.456, 0.406)
DET_STD = (0.229, 0.224, 0.225)
# Cạnh dài ảnh đưa vào mạng dò dòng tối đa 960 điểm ảnh (giá trị mặc định limit_side_len của PaddleOCR 2.x): ảnh
# đầu trang 200 DPI rộng ~1650 nên dò nhanh hơn ~3 lần; cắt dòng để nhận dạng vẫn dùng ảnh gốc (lát AI1).
DET_MIN_SIDE, DET_MAX_SIDE, DET_STRIDE = 64, 960, 32
DET_THRESH = 0.3  # điểm ảnh có xác suất chữ > 0.3 là chữ
DET_BOX_THRESH = 0.6  # vùng có xác suất trung bình < 0.6 bị bỏ (nhiễu, vết bẩn)
DET_UNCLIP_RATIO = 1.5  # nới vùng chữ (mạng DB dự đoán vùng co lại)
DET_MAX_CANDIDATES = 1000
DET_MIN_SIZE = 3
# Nới thêm 10% chiều cao dòng mỗi phía trước khi nhận dạng (như lát OB2 trên dữ liệu thật). Chọn trên bộ giả lập
# riêng (15 văn bản mới + 15 kiểu cũ, khác bộ báo cáo): nới 0% / 5% / 10% cho 38 / 46 / 48 ô đúng (cơ quan + trích yếu).
LINE_PAD = 0.1

# VietOCR (vietocr/config/base.yml, vietocr.model.vocab.Vocab, vietocr.tool.translate).
VIETOCR_HEIGHT, VIETOCR_MIN_WIDTH, VIETOCR_MAX_WIDTH = 32, 32, 512
VIETOCR_SOS, VIETOCR_EOS, VIETOCR_SPECIAL = 1, 2, 4  # pad, sos, eos, mask rồi tới chữ
VIETOCR_MAX_LENGTH = 128


def models_present(model_dir) -> bool:
    directory = Path(model_dir)
    return all((directory / name).is_file() for name in MODEL_FILES)


def lines_to_text(boxes, *, row_tolerance=0.5, paragraph_gap=None) -> str:
    """Ghép các dòng chữ có tọa độ [(x0, y0, x1, y1, chữ)] thành văn bản như Tesseract đọc đầu trang.

    Hai đoạn cùng một hàng (tâm theo chiều dọc lệch nhau dưới ``row_tolerance`` chiều cao đoạn thấp hơn, so với đoạn
    đầu hàng) ghép thành một dòng theo thứ tự trái sang phải, như Tesseract ghép cột trái với quốc hiệu, ngày tháng cột
    phải (document_ocr_service đã tách lại bằng _left_part và PLACE_DATE); các hàng xếp từ trên xuống. So tâm, không so
    phần chồng nhau: hộp của bộ dò dòng đã nới rộng nên hai dòng liền nhau chồng lên nhau nhiều (lát AI1).

    ``paragraph_gap``: khoảng trống giữa hai hàng lớn hơn ngần ấy lần chiều cao hàng (trung vị) thì chèn một dòng
    trống, đánh dấu hết một khối, như hết trích yếu cột trái trước phần nội dung (lát AI1e). Hai dòng của cùng một
    khối có khoảng trống âm vì hộp đã nới rộng.
    """
    rows = []
    for box in sorted((box for box in boxes if str(box[4]).strip()), key=lambda box: (box[1], box[0])):
        x0, y0, x1, y1, _text = box
        for row in rows:
            if abs((y0 + y1) - (row["y0"] + row["y1"])) / 2 < row_tolerance * min(y1 - y0, row["y1"] - row["y0"]):
                row["boxes"].append(box)  # so với đoạn đầu hàng, không nới hàng: tránh hai hàng cột trái dính
                break                     # vào một hàng qua đoạn cột phải cao hơn (lát AI1)
        else:
            rows.append({"y0": y0, "y1": y1, "boxes": [box]})
    rows.sort(key=lambda row: row["y0"])
    texts = [" ".join(str(box[4]).strip() for box in sorted(row["boxes"], key=lambda box: box[0])) for row in rows]
    if paragraph_gap is None or len(rows) < 2:
        return "\n".join(texts)
    heights = sorted(row["y1"] - row["y0"] for row in rows)
    limit = paragraph_gap * heights[len(heights) // 2]
    lines = [texts[0]]
    for previous, row, text in zip(rows, rows[1:], texts[1:]):
        if row["y0"] - previous["y1"] > limit:
            lines.append("")
        lines.append(text)
    return "\n".join(lines)


# --- Dò dòng (PP-OCRv5 det) -------------------------------------------------------------------------------------


def det_input(image):
    """Ảnh PIL thành tensor (1, 3, H, W) của mạng dò dòng; H, W bội số 32. Trả kèm tỉ lệ (sx, sy) về ảnh gốc."""
    import cv2
    import numpy as np

    bgr = np.asarray(image.convert("RGB"), dtype=np.float32)[:, :, ::-1]  # PaddleOCR đọc ảnh BGR
    height, width = bgr.shape[:2]
    ratio = 1.0
    if min(height, width) < DET_MIN_SIDE:
        ratio = DET_MIN_SIDE / min(height, width)
    if max(height, width) * ratio > DET_MAX_SIDE:
        ratio = DET_MAX_SIDE / max(height, width)
    new_h = max(DET_STRIDE, int(round(height * ratio / DET_STRIDE)) * DET_STRIDE)
    new_w = max(DET_STRIDE, int(round(width * ratio / DET_STRIDE)) * DET_STRIDE)
    resized = cv2.resize(bgr, (new_w, new_h))
    normalized = (resized / 255.0 - np.array(DET_MEAN, dtype=np.float32)) / np.array(DET_STD, dtype=np.float32)
    tensor = normalized.transpose(2, 0, 1)[np.newaxis].astype(np.float32)
    return tensor, (width / new_w, height / new_h)


def boxes_from_probability(probability, scale=(1.0, 1.0), image_size=None):
    """Hậu xử lý DB: bản đồ xác suất (H, W) thành hộp dòng chữ [(x0, y0, x1, y1)] trên ảnh gốc.

    Ngưỡng hóa (DET_THRESH) -> đường bao từng vùng -> hình chữ nhật xoay nhỏ nhất; bỏ vùng nhỏ hoặc xác suất trung
    bình thấp (DET_BOX_THRESH); nới cạnh thêm d = diện tích * 1,5 / chu vi; đổi sang hộp thẳng trên ảnh gốc, nới
    thêm LINE_PAD chiều cao. Dòng văn bản hành chính gần như nằm ngang nên hộp thẳng là đủ để cắt dòng.
    """
    import cv2
    import numpy as np

    probability = np.asarray(probability, dtype=np.float32)
    bitmap = (probability > DET_THRESH).astype(np.uint8)
    contours, _hierarchy = cv2.findContours(bitmap, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    scale_x, scale_y = scale
    limit_w, limit_h = image_size or (probability.shape[1] * scale_x, probability.shape[0] * scale_y)
    boxes = []
    for contour in contours[:DET_MAX_CANDIDATES]:
        (center, (width, height), angle) = cv2.minAreaRect(contour)
        if min(width, height) < DET_MIN_SIZE:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        mask = np.zeros((h, w), dtype=np.uint8)
        points = cv2.boxPoints((center, (width, height), angle)) - np.array([x, y], dtype=np.float32)
        cv2.fillPoly(mask, [np.round(points).astype(np.int32)], 1)
        if mask.any() and float(cv2.mean(probability[y:y + h, x:x + w], mask)[0]) < DET_BOX_THRESH:
            continue
        distance = width * height * DET_UNCLIP_RATIO / (2 * (width + height))
        width, height = width + 2 * distance, height + 2 * distance
        if min(width, height) < DET_MIN_SIZE + 2:
            continue
        corners = cv2.boxPoints((center, (width, height), angle))
        xs, ys = corners[:, 0] * scale_x, corners[:, 1] * scale_y
        pad = LINE_PAD * (float(ys.max()) - float(ys.min()))
        boxes.append((
            max(0.0, float(xs.min()) - pad), max(0.0, float(ys.min()) - pad),
            min(float(limit_w), float(xs.max()) + pad), min(float(limit_h), float(ys.max()) + pad),
        ))
    return boxes


# --- Nhận dạng dòng (VietOCR) -------------------------------------------------------------------------------------


def vietocr_input(image):
    """Ảnh một dòng chữ thành mảng (1, 3, 32, W) như vietocr.tool.translate.process_input (W làm tròn 10, 32–512)."""
    import numpy as np
    from PIL import Image

    width, height = image.size
    new_width = math.ceil(int(VIETOCR_HEIGHT * width / height) / 10) * 10
    new_width = min(max(new_width, VIETOCR_MIN_WIDTH), VIETOCR_MAX_WIDTH)
    resized = image.convert("RGB").resize((new_width, VIETOCR_HEIGHT), Image.LANCZOS)
    return (np.asarray(resized).transpose(2, 0, 1) / 255)[np.newaxis].astype(np.float32)


def decode_line(encoder, decoder, vocab: str, image) -> tuple[str, list[float]]:
    """Giải mã tham lam (greedy) như translate() của VietOCR: (chữ, xác suất từng ký tự 0–1)."""
    import numpy as np

    memory = encoder.run(None, {"img": vietocr_input(image)})[0]
    tokens, probabilities = [VIETOCR_SOS], []
    for _step in range(VIETOCR_MAX_LENGTH):
        logits = decoder.run(None, {"tgt": np.array(tokens, dtype=np.int64)[:, None], "memory": memory})[0][0, -1]
        token = int(logits.argmax())
        if token == VIETOCR_EOS:
            break
        exp = np.exp(logits - logits.max())
        tokens.append(token)
        probabilities.append(float(exp[token] / exp.sum()))
    chars, scores = [], []
    for token, probability in zip(tokens[1:], probabilities):
        if VIETOCR_SPECIAL <= token < VIETOCR_SPECIAL + len(vocab):
            chars.append(vocab[token - VIETOCR_SPECIAL])
            scores.append(probability)
    return "".join(chars), scores


def vietocr_decode(encoder, decoder, vocab: str, image) -> str:
    return decode_line(encoder, decoder, vocab, image)[0]


def word_confidences(text: str, scores: list[float]) -> list[tuple[str, float]]:
    """[(từ, điểm 0–100)]: điểm một từ là xác suất thấp nhất trong các ký tự của nó."""
    words, current, current_scores = [], [], []
    for char, score in zip(text, scores):
        if char.isspace():
            if current:
                words.append(("".join(current), 100 * min(current_scores)))
            current, current_scores = [], []
        else:
            current.append(char)
            current_scores.append(score)
    if current:
        words.append(("".join(current), 100 * min(current_scores)))
    return words


class VietOcrReader:
    """Đọc một vùng ảnh: dò dòng rồi nhận dạng từng dòng. Phiên onnxruntime nạp một lần, dùng lại."""

    def __init__(self, detector, encoder, decoder, vocab: str):
        self.detector, self.encoder, self.decoder, self.vocab = detector, encoder, decoder, vocab

    def read_lines(self, image) -> list[tuple[float, float, float, float, str, list[float]]]:
        """[(x0, y0, x1, y1, chữ, xác suất từng ký tự)] của mọi dòng đọc được trong ảnh."""
        tensor, scale = det_input(image)
        probability = self.detector.run(None, {"x": tensor})[0][0, 0]
        lines = []
        for box in boxes_from_probability(probability, scale, image.size):
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                continue
            text, scores = decode_line(self.encoder, self.decoder, self.vocab, image.crop(box))
            if text.strip():
                lines.append((*box, text, scores))
        return lines


_LOCK = Lock()
_READERS: dict[str, VietOcrReader] = {}


def load_reader(model_dir) -> VietOcrReader:
    """Nạp (một lần cho mỗi thư mục) ba mô hình ONNX; lần đầu mất vài giây."""
    key = str(Path(model_dir).resolve())
    with _LOCK:
        if key not in _READERS:
            import onnxruntime

            directory = Path(model_dir)
            options = {"providers": ["CPUExecutionProvider"]}
            vocab = json.loads((directory / "vocab.json").read_text(encoding="utf-8"))
            _READERS[key] = VietOcrReader(
                onnxruntime.InferenceSession(str(directory / "det.onnx"), **options),
                onnxruntime.InferenceSession(str(directory / "vgg_encoder.onnx"), **options),
                onnxruntime.InferenceSession(str(directory / "vgg_decoder.onnx"), **options),
                vocab,
            )
        return _READERS[key]
