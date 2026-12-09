"""Bộ đọc ảnh học sâu (lát AI1): dò dòng PP-OCRv5 + VietOCR, chạy bằng onnxruntime. Không cần mô hình thật."""
import numpy as np
import pytest

from server.services import vietocr_reader as reader


def test_lines_to_text_keeps_two_left_lines_apart_next_to_a_tall_right_line():
    """Tên cơ quan hai dòng bên trái, quốc hiệu và tiêu ngữ bên phải: không dính hai hàng làm một."""
    boxes = [
        (10, 10, 300, 30, "ỦY BAN NHÂN DÂN TỈNH MẪU"),
        (400, 8, 900, 34, "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"),
        (60, 36, 250, 56, "SỞ NỘI VỤ"),
        (450, 38, 850, 60, "Độc lập - Tự do - Hạnh phúc"),
    ]
    assert reader.lines_to_text(boxes).splitlines() == [
        "ỦY BAN NHÂN DÂN TỈNH MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM",
        "SỞ NỘI VỤ Độc lập - Tự do - Hạnh phúc",
    ]
    # Hộp của bộ dò dòng cao hơn dòng chữ ~40% nên hai dòng liền nhau chồng lên nhau quá nửa: vẫn là hai hàng (so tâm).
    tall = [(10, 10, 300, 80, "ỦY BAN NHÂN DÂN HUYỆN AN BÌNH"), (60, 62, 250, 132, "PHÒNG NỘI VỤ")]
    assert reader.lines_to_text(tall).splitlines() == ["ỦY BAN NHÂN DÂN HUYỆN AN BÌNH", "PHÒNG NỘI VỤ"]


def test_det_input_is_bgr_normalized_and_a_multiple_of_32_at_most_960():
    pytest.importorskip("cv2")
    from PIL import Image

    tensor, (scale_x, scale_y) = reader.det_input(Image.new("RGB", (1650, 980), (255, 0, 0)))
    _batch, channels, height, width = tensor.shape
    assert channels == 3 and height % 32 == 0 and width % 32 == 0
    assert max(height, width) <= 960, "cạnh dài tối đa 960: dò nhanh hơn ~3 lần"
    assert scale_x == pytest.approx(1650 / width) and scale_y == pytest.approx(980 / height)
    blue, red = tensor[0, 0, 0, 0], tensor[0, 2, 0, 0]
    assert blue == pytest.approx((0 - 0.485) / 0.229, abs=1e-4), "kênh 0 là xanh lam (BGR như PaddleOCR)"
    assert red == pytest.approx((1 - 0.406) / 0.225, abs=1e-4)

    small, _scale = reader.det_input(Image.new("RGB", (300, 20)))
    assert small.shape[2] >= 64, "ảnh thấp hơn 64 điểm ảnh được phóng lên"


def test_db_postprocess_keeps_text_regions_and_drops_faint_noise():
    pytest.importorskip("cv2")
    probability = np.zeros((100, 200), dtype=np.float32)
    probability[10:20, 20:120] = 0.9   # dòng chữ 1
    probability[50:60, 30:180] = 0.95  # dòng chữ 2
    probability[80:90, 40:90] = 0.4    # vết mờ: trên ngưỡng điểm ảnh 0.3 nhưng trung bình < 0.6
    probability[95:97, 5:7] = 0.9      # chấm nhỏ hơn 3 điểm ảnh

    boxes = sorted(reader.boxes_from_probability(probability, (2.0, 2.0), (400, 200)), key=lambda box: box[1])
    assert len(boxes) == 2
    first, second = boxes
    # Vùng 100x10 (tọa độ bản đồ) nới d = 100*10*1,5 / (2*110) ≈ 6,8 mỗi phía, nhân tỉ lệ 2, rồi nới 10% chiều cao.
    assert first[0] < 40 and first[2] > 238 and first[1] < 20 and first[3] > 40
    assert all(0 <= value for value in first) and second[2] <= 400 and second[3] <= 200, "không vượt ảnh gốc"
    assert second[1] > first[3] - 15, "dòng 2 nằm dưới dòng 1"


class _Encoder:
    def __init__(self):
        self.shapes = []

    def run(self, _outputs, feeds):
        self.shapes.append(feeds["img"].shape)
        return [np.zeros((10, 1, 256), dtype=np.float32)]


class _Decoder:
    """Trả logit theo kịch bản: mỗi bước một token, kèm độ chắc (logit cao hơn = xác suất cao hơn)."""

    def __init__(self, steps, vocab_size=10):
        self.steps, self.vocab_size, self.calls = steps, vocab_size, []

    def run(self, _outputs, feeds):
        tgt = feeds["tgt"]
        self.calls.append(tgt[:, 0].tolist())
        token, logit = self.steps[len(tgt) - 1]
        logits = np.zeros((1, len(tgt), self.vocab_size), dtype=np.float32)
        logits[0, -1, token] = logit
        return [logits]


def test_decode_line_is_greedy_until_end_token_and_reports_character_probabilities():
    from PIL import Image

    vocab = "aSố: 1"  # token 4 -> 'a', 5 -> 'S', 6 -> 'ố', 7 -> ':', 8 -> ' ', 9 -> '1'
    decoder = _Decoder([(5, 10.0), (6, 10.0), (7, 10.0), (8, 10.0), (9, 0.5), (2, 10.0)])
    text, scores = reader.decode_line(_Encoder(), decoder, vocab, Image.new("RGB", (64, 32)))
    assert text == "Số: 1"
    assert decoder.calls[0] == [1], "bắt đầu bằng token SOS"
    assert decoder.calls[-1] == [1, 5, 6, 7, 8, 9], "mỗi bước giải mã lại cả chuỗi đã có (như translate() của VietOCR)"
    assert scores[0] > 0.99 and scores[-1] < 0.25, "logit thấp ở ký tự cuối = xác suất thấp (softmax trên 10 lớp)"
    assert reader.vietocr_decode(_Encoder(), _Decoder([(2, 1.0)]), vocab, Image.new("RGB", (64, 32))) == ""


def test_word_confidence_is_the_weakest_character():
    words = reader.word_confidences("Số: 12", [0.9, 0.8, 0.99, 0.5, 0.4, 0.95])
    assert words == [("Số:", pytest.approx(80.0)), ("12", pytest.approx(40.0))]
    assert reader.word_confidences("", []) == []


def test_reader_detects_then_recognizes_each_line_on_the_original_image(monkeypatch):
    from PIL import Image

    crops = []

    class Detector:
        def run(self, _outputs, feeds):
            assert feeds["x"].shape[1] == 3
            return [np.zeros((1, 1) + feeds["x"].shape[2:], dtype=np.float32)]

    monkeypatch.setattr(reader, "boxes_from_probability",
                        lambda probability, scale, size: [(0, 0, 100, 20), (0, 30, 1, 31), (10, 40, 200, 60)])

    def decode(_encoder, _decoder, _vocab, image):
        crops.append(image.size)
        return ("dòng", [0.9] * 4) if len(crops) == 1 else ("  ", [0.9, 0.9])

    monkeypatch.setattr(reader, "decode_line", decode)
    pytest.importorskip("cv2")
    lines = reader.VietOcrReader(Detector(), None, None, "").read_lines(Image.new("RGB", (400, 100)))
    assert crops == [(100, 20), (190, 20)], "bỏ hộp hẹp dưới 2 điểm ảnh; cắt dòng trên ảnh gốc"
    assert lines == [(0, 0, 100, 20, "dòng", [0.9] * 4)], "dòng chỉ có khoảng trắng bị bỏ"


def test_models_present_needs_every_model_file(tmp_path):
    for name in reader.MODEL_FILES[:-1]:
        (tmp_path / name).write_bytes(b"x")
    assert reader.models_present(tmp_path) is False
    (tmp_path / reader.MODEL_FILES[-1]).write_text("{}", encoding="utf-8")
    assert reader.models_present(tmp_path) is True


def test_lines_to_text_marks_a_large_gap_with_a_blank_line():
    boxes = [(0, 0, 100, 20, "V/v một"), (0, 18, 100, 38, "hai"), (0, 80, 100, 100, "nội dung"),
             (0, 98, 100, 118, "tiếp")]
    assert reader.lines_to_text(boxes) == "V/v một\nhai\nnội dung\ntiếp", "mặc định không chèn dòng trống"
    assert reader.lines_to_text(boxes, paragraph_gap=1.0) == "V/v một\nhai\n\nnội dung\ntiếp"
    assert reader.lines_to_text(boxes, paragraph_gap=3.0) == "V/v một\nhai\nnội dung\ntiếp", "khoảng 42 < 3×20"
    assert reader.lines_to_text(boxes[:1], paragraph_gap=1.0) == "V/v một"
