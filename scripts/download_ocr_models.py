"""Tải mô hình OCR học sâu (bộ đọc VietOCR) về máy chủ, kiểm SHA-256.

    python scripts/download_ocr_models.py                 # tải vào ocr_models/ cạnh mã nguồn
    python scripts/download_ocr_models.py --dir D:\\ocr    # hoặc thư mục khác (đặt OCR_MODEL_DIR trỏ tới đó)

Hai mô hình, chạy bằng onnxruntime (không cần PaddlePaddle hay PyTorch), ghim đúng phiên bản trên Hugging Face:
- Dò dòng chữ: PP-OCRv5_server_det (PaddleOCR, Apache-2.0), bản ONNX của monkt/paddleocr-onnx (Apache-2.0).
- Nhận dạng dòng tiếng Việt: VietOCR vgg_transformer (pbcquoc/vietocr, Apache-2.0), bản ONNX của
  vemines/vietocr-onnx (MIT). Đây là cặp đã đo ở lát OB2 trên dữ liệu thật (docs/ket-qua-ocr-sohoaocr.md).
Tổng khoảng 242 MB. File đã có và đúng SHA-256 thì bỏ qua; tải lỗi giữa chừng thì chạy lại.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_DIR = REPO / "ocr_models"
DET_REVISION = "7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65"  # monkt/paddleocr-onnx
REC_REVISION = "049d43e7ba75961d51ab8acad13901f93b08c859"  # vemines/vietocr-onnx
# (tên file đích, URL, SHA-256, kích thước byte)
MODELS = (
    ("det.onnx",
     f"https://huggingface.co/monkt/paddleocr-onnx/resolve/{DET_REVISION}/detection/v5/det.onnx",
     "61824840edf6e74581898930b8091b1b2318f4b2705a2e8a40ad3de7ac480133", 88030804),
    ("vgg_encoder.onnx",
     f"https://huggingface.co/vemines/vietocr-onnx/resolve/{REC_REVISION}/vgg_encoder.onnx",
     "37528399f7f4f166300a7701bfcf648765829211ba00c02b2952831278d5a185", 655806),
    ("vgg_encoder.onnx.data",
     f"https://huggingface.co/vemines/vietocr-onnx/resolve/{REC_REVISION}/vgg_encoder.onnx.data",
     "395df00d340fbb987e07315568cf567575cf31f7f962544734fec6ebe7c84b9e", 113246208),
    ("vgg_decoder.onnx",
     f"https://huggingface.co/vemines/vietocr-onnx/resolve/{REC_REVISION}/vgg_decoder.onnx",
     "a77eb69679c27fa9a1ecc7903bb45b53b52cb37a03cf3d6cd93718c0b3c7aaa9", 39588449),
    ("vocab.json",
     f"https://huggingface.co/vemines/vietocr-onnx/resolve/{REC_REVISION}/vocab.json",
     "b4ec9437ef82d952a65c101ea7ec6748a7168777c2d84cdb6a1bba7540bd163d", 457),
)
CHUNK = 1 << 20


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def download(name: str, url: str, sha256: str, size: int, directory: Path) -> str:
    target = directory / name
    if target.is_file() and target.stat().st_size == size and sha256_of(target) == sha256:
        return "đã có"
    partial = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as handle:
        for block in iter(lambda: response.read(CHUNK), b""):
            digest.update(block)
            handle.write(block)
    if digest.hexdigest() != sha256:
        partial.unlink(missing_ok=True)
        raise ValueError(f"{name}: SHA-256 không khớp (tải lại, hoặc nguồn đã đổi)")
    partial.replace(target)
    return f"đã tải {size / 1e6:.1f} MB"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Tải mô hình OCR học sâu (dò dòng PP-OCRv5 + VietOCR).")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="thư mục lưu (mặc định ocr_models/)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # cửa sổ lệnh Windows mặc định cp1252, không in được tiếng Việt
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args.dir.mkdir(parents=True, exist_ok=True)
    for name, url, sha256, size in MODELS:
        try:
            print(f"{name}: {download(name, url, sha256, size, args.dir)}", flush=True)
        except (OSError, ValueError) as exc:
            print(f"Lỗi {name}: {exc}", file=sys.stderr)
            return 1
    print(f"Xong. Mô hình ở {args.dir.resolve()}; đặt OCR_ENGINE=vietocr (và OCR_MODEL_DIR nếu không dùng ocr_models/).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
