from contextlib import closing
from functools import lru_cache
import gzip
from pathlib import Path
import re
import tempfile
from threading import Lock
import time
import unicodedata
from datetime import date

FIELDS = ("typeName", "code", "issuedDate", "organName", "subject")
TYPES = ("Quyết định", "Báo cáo", "Thông báo", "Tờ trình", "Kế hoạch", "Biên bản", "Nghị quyết", "Chỉ thị")
LANG = Path(__file__).resolve().parents[2] / "frontend/vendor/tesseract/lang/vie.traineddata.gz"


def normalized(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def title_key(value):
    return "".join(c for c in unicodedata.normalize("NFD", normalized(value)) if not unicodedata.combining(c))


# Đầu dòng tên cơ quan ban hành (Nghị định 30/2020/NĐ-CP, thể thức văn bản hành chính).
ORGAN_START = re.compile(
    r"^(ỦY BAN|UỶ BAN|UBND|CHÍNH PHỦ|CHỦ TỊCH NƯỚC|QUỐC HỘI|THỦ TƯỚNG CHÍNH PHỦ|BỘ |SỞ |PHÒNG |"
    r"TRƯỜNG |VĂN PHÒNG|BAN |CỤC |CHI CỤC|TỔNG CỤC|VỤ |VIỆN |TRUNG TÂM|HỘI ĐỒNG|ĐẢNG ỦY|ĐẢNG BỘ|"
    r"TỈNH ỦY|HUYỆN ỦY|THÀNH ỦY|BỆNH VIỆN|HỌC VIỆN|ĐẠI HỌC|KHO BẠC|THANH TRA|CÔNG AN|TÒA ÁN|VIỆN KIỂM SÁT)",
    re.I,
)
# "Số: 125/QĐ-UBND", có thể có ký tự nhiễu đứng trước; ký hiệu có thể nhiều đoạn (12/2020/NĐ-CP).
# Chữ S viết hoa: "căn cứ Nghị định số 30/2020/NĐ-CP" trong phần nội dung không phải số của văn bản.
CODE = re.compile(r"(?<!\w)S[ốôoỐÔO]\s*[:.]?\s*(\d+(?:\s*/\s*[\wĐđ-]+)+)")
LETTER_SUBJECT = re.compile(r"(?<!\w)V\s*/\s*v\s*[:.]?\s*(.+)", re.I)
HEADER_LINES = 12


def _left_part(line):
    """Phần bên trái của dòng đầu trang (bỏ quốc hiệu, tiêu ngữ OCR ghép cùng dòng)."""
    return re.split(r"CỘNG\s+H[ÒO]A|Độc\s+lập", line, flags=re.I)[0].strip(" |-.:;,`'^ˆ¡")


def _starts_lower(text):
    first = next((char for char in text if char.isalpha()), "")
    return bool(first) and first.islower()


def _organ_name(lines, stop):
    """Cơ quan ban hành: khối dòng tên cơ quan CUỐI CÙNG trước dòng số ký hiệu.

    Văn bản có cơ quan chủ quản ghi hai dòng ("ỦY BAN NHÂN DÂN TỈNH A" / "SỞ NỘI VỤ"): cơ quan
    ban hành là dòng dưới. Tên dài xuống dòng ("SỞ VĂN HÓA, THỂ THAO" / "VÀ DU LỊCH") được nối lại.
    """
    blocks = []
    for line in lines[:stop]:
        left = _left_part(line)
        if not left:
            continue
        if ORGAN_START.match(left):
            blocks.append([left])
        elif blocks and left == left.upper() and any(char.isalpha() for char in left) and not CODE.search(left):
            blocks[-1].append(left)
    return " ".join(blocks[-1]) if blocks else ""


def _letter_subject(lines, index, first):
    """Trích yếu công văn "V/v ...", kể cả phần xuống dòng (dòng sau bắt đầu bằng chữ thường).

    OCR hay ghép phần xuống dòng với địa danh, ngày tháng ở cột phải ("lý Thành phố A, ngày ..."):
    chỉ lấy các từ chữ thường đứng đầu dòng.
    """
    parts = [first.strip()]
    for line in lines[index + 1:index + 4]:
        if len(line.strip(" .,:;'`^ˆ¡")) <= 1:
            continue  # ký tự nhiễu đứng riêng một dòng
        if re.match(r"^(kính gửi|căn cứ)", line, re.I) or not _starts_lower(line):
            break
        words = []
        for word in line.split():
            if words and not _starts_lower(word):
                break
            words.append(word)
        parts.append(" ".join(words))
    return " ".join(part for part in parts if part)


def extract_fields(text):
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    header = lines[:HEADER_LINES]
    result = dict.fromkeys(FIELDS, "")
    code_line = None
    for index, line in enumerate(header):
        code = CODE.search(line)
        if code:
            result["code"] = re.sub(r"\s+", "", code[1])
            code_line = index
            break
    day = re.search(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", "\n".join(header), re.I)
    if day:
        try:
            result["issuedDate"] = date(int(day[3]), int(day[2]), int(day[1])).strftime("%d/%m/%Y")
        except ValueError:
            pass
    # Tên cơ quan nằm trên dòng số ký hiệu; mất dòng số (OCR đọc sai) thì dừng ở tên loại văn bản.
    title_line = next((index for index, line in enumerate(header)
                       if any(title_key(_left_part(line)) == title_key(name) for name in TYPES)), None)
    stops = [index for index in (code_line, title_line) if index is not None]
    result["organName"] = _organ_name(header, min(stops) if stops else 10)
    for i, line in enumerate(lines):
        for name in TYPES:
            if title_key(line) == title_key(name):
                result["typeName"] = name
                subject = []
                for candidate in lines[i + 1:i + 6]:
                    if re.match(
                        r"^(ủy ban|uỷ ban|chính phủ|bộ |sở |căn cứ|xét |theo đề nghị|"
                        r"quyết nghị|quyết định|điều\s+\d+|kính gửi)\b", candidate, re.I
                    ) or candidate.isupper() or re.fullmatch(r"[-_–— ]+", candidate):
                        break
                    subject.append(candidate)
                result["subject"] = " ".join(subject).strip(" .,:;-|")
                return result
    for index, line in enumerate(header):
        subject = LETTER_SUBJECT.search(line)
        if subject:
            result.update(typeName="Công văn", subject=_letter_subject(header, index, subject[1]))
            break
    return result



PDF_LOCK = Lock()
PIPELINE_VERSION = "docops-vie-header-v2"
HEADER_HEIGHT = 0.42  # phần đầu trang 1 được đọc
# Cột trái của thể thức văn bản (tên cơ quan, "Số: ...", "V/v ..."): đọc riêng một lần nữa để
# dòng số ký hiệu không bị ghép với địa danh, ngày tháng ở cột phải. Đo trên 30 văn bản giả lập:
# số ký hiệu đúng 19/30 khi chỉ đọc cả đầu trang, 29/30 khi đọc riêng cột trái (rộng 42–50%,
# cao 22–34% trang đều cho 29/30).
LEFT_WIDTH = 0.46
LEFT_HEIGHT = 0.28


@lru_cache(maxsize=1)
def model_directory():
    directory = tempfile.TemporaryDirectory(prefix="docops-ocr-")
    (Path(directory.name) / "vie.traineddata").write_bytes(gzip.decompress(LANG.read_bytes()))
    return directory


def first_code(text):
    """Số ký hiệu đầu tiên trong các dòng đầu của một vùng chữ, chuẩn hóa bỏ khoảng trắng."""
    for line in [s.strip() for s in text.splitlines() if s.strip()][:HEADER_LINES]:
        code = CODE.search(line)
        if code:
            return re.sub(r"\s+", "", code[1])
    return ""


def left_column_organ(text):
    lines = [s.strip() for s in text.splitlines() if s.strip()][:HEADER_LINES]
    stop = next((index for index, line in enumerate(lines) if CODE.search(line)), len(lines))
    return _organ_name(lines, stop)


def merge_left_column(values, left_text):
    """Ưu tiên số ký hiệu đọc ở cột trái; tên cơ quan cột trái chỉ dùng khi đầu trang không có."""
    merged = dict(values)
    code = first_code(left_text)
    if code:
        merged["code"] = code
    if not merged.get("organName"):
        merged["organName"] = left_column_organ(left_text)
    return merged


def split_code(code):
    """Số và ký hiệu tách từ "125/QĐ-UBND": ("125", "/QĐ-UBND").

    Ký hiệu giữ dấu "/" đầu theo quy tắc nhập liệu (mục 2.1.2 báo cáo, ví dụ "/2008/CT-UBND")
    và như mẫu metadata bàn giao; văn bản không có ký hiệu thì để trống.
    """
    number, separator, notation = code.partition("/")
    return number, (separator + notation) if separator and notation else ""


def _tesseract(engine, image, word_scores):
    import tesserocr

    engine.SetImage(image)
    text = engine.GetUTF8Text().strip()
    confidence = max(0, min(100, engine.MeanTextConf()))
    iterator = engine.GetIterator()
    if iterator:
        level = tesserocr.RIL.WORD
        for word in tesserocr.iterate_level(iterator, level):
            key = title_key(word.GetUTF8Text(level) or "").strip(".,:;")
            if key:
                score = max(0, min(100, word.Confidence(level)))
                word_scores[key] = min(score, word_scores.get(key, score))
    return text, confidence


def recognize_document(path, *, from_image=False):
    import pypdfium2 as pdfium

    start = time.perf_counter()
    word_scores = {}
    with PDF_LOCK, pdfium.PdfDocument(path) as document:
        with closing(document[0]) as page:
            width, height = page.get_width(), page.get_height()
            bottom = height * (1 - HEADER_HEIGHT)
            left_bottom = height * (1 - LEFT_HEIGHT)
            with closing(page.get_textpage()) as layer:
                raw = layer.get_text_bounded(0, bottom, width, height).strip()
                left_raw = layer.get_text_bounded(0, left_bottom, width * LEFT_WIDTH, height).strip()
            method = "text_layer"
            confidence = None
            if from_image or not raw:
                import tesserocr

                method = "tesseract"
                scale = min(200 / 72, 3200 / max(width, height))
                with tesserocr.PyTessBaseAPI(
                    path=model_directory().name, lang="vie", psm=tesserocr.PSM.AUTO
                ) as engine:
                    with closing(page.render(scale=scale, crop=(0, bottom, 0, 0))) as bitmap:
                        raw, confidence = _tesseract(engine, bitmap.to_pil(), word_scores)
                    left_crop = (0, left_bottom, width * (1 - LEFT_WIDTH), 0)
                    with closing(page.render(scale=scale, crop=left_crop)) as bitmap:
                        left_raw, _left_confidence = _tesseract(engine, bitmap.to_pil(), word_scores)
    values = merge_left_column(extract_fields(raw), left_raw)
    number, notation = split_code(values["code"])
    values.update(codeNumber=number, codeNotation=notation)
    field_confidence = {}
    for field, value in values.items():
        tokens = title_key(value).split()
        scores = [word_scores[token] for token in tokens if token in word_scores]
        field_confidence[field] = round(min(scores)) if scores and len(scores) == len(tokens) else None
    return {
        "pipeline": PIPELINE_VERSION,
        "method": method,
        "seconds": round(time.perf_counter() - start, 3),
        "raw": raw,
        "fields": values,
        "page_confidence": confidence,
        "field_confidence": field_confidence,
    }
