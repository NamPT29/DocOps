"""VietOCR (vgg_transformer, bản ONNX) đọc lại từng dòng chữ cho OCR gợi ý (lát OB5).

Bật khi biến môi trường DOCOPS_VIETOCR_DIR trỏ tới thư mục có vgg_encoder.onnx (+ vgg_encoder.onnx.data),
vgg_decoder.onnx, vocab.json và máy đã cài onnxruntime (requirements-ocr.txt). Không có thì trả None: OCR gợi ý
chạy Tesseract như trước. Mô hình không nằm trong Git (khoảng 150 MB); bản đã đo 09–10/12/2026 là vemines/vietocr-onnx
trên Hugging Face (bản chuyển đổi không chính thức do người dùng chọn), SHA-256 ghi ở docs/ket-qua-ocr-sohoaocr.md.
"""
from functools import lru_cache
import json
import logging
import math
import os
from pathlib import Path

logger = logging.getLogger(__name__)

ENV_DIR = "DOCOPS_VIETOCR_DIR"
MODEL_FILES = ("vgg_encoder.onnx", "vgg_decoder.onnx", "vocab.json")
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


def load_line_reader(model_dir):
    """Nạp mô hình ở ``model_dir``, trả ``read(ảnh PIL một dòng) -> chữ``. Lỗi thì ném ra (ValueError, ImportError...)."""
    import onnxruntime

    model_dir = Path(model_dir)
    missing = [name for name in MODEL_FILES if not (model_dir / name).is_file()]
    if missing:
        raise ValueError(f"Thư mục mô hình VietOCR thiếu: {', '.join(missing)}")
    options = {"providers": ["CPUExecutionProvider"]}
    encoder = onnxruntime.InferenceSession(str(model_dir / "vgg_encoder.onnx"), **options)
    decoder = onnxruntime.InferenceSession(str(model_dir / "vgg_decoder.onnx"), **options)
    vocab = json.loads((model_dir / "vocab.json").read_text(encoding="utf-8"))
    return lambda image: vietocr_decode(encoder, decoder, vocab, image)


@lru_cache(maxsize=1)
def line_reader():
    """Bộ đọc dòng VietOCR theo DOCOPS_VIETOCR_DIR (nạp một lần); chưa cấu hình hoặc nạp lỗi thì None."""
    model_dir = os.environ.get(ENV_DIR, "").strip()
    if not model_dir:
        return None
    try:
        return load_line_reader(model_dir)
    except Exception as exc:  # thiếu onnxruntime, thiếu file, mô hình hỏng: OCR vẫn chạy bằng Tesseract
        logger.warning("Không nạp được VietOCR ở %s=%s: %s; OCR gợi ý chỉ dùng Tesseract", ENV_DIR, model_dir, exc)
        return None
