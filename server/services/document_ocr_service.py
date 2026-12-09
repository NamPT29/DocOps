from contextlib import closing
from functools import lru_cache
import gzip
import logging
import os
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
logger = logging.getLogger("server.ocr")

# Bộ đọc ảnh (lát AI1). OCR_ENGINE: "auto" (mặc định: VietOCR nếu đã tải mô hình và cài onnxruntime, OpenCV;
# không thì Tesseract), "vietocr" (như auto, thiếu mô hình thì ghi cảnh báo rồi dùng Tesseract), "tesseract".
# OCR_MODEL_DIR: thư mục mô hình (mặc định ocr_models/ cạnh mã nguồn, tải bằng scripts/download_ocr_models.py).
ENGINE_SETTINGS = ("auto", "vietocr", "tesseract")
DEFAULT_MODEL_DIR = Path(__file__).resolve().parents[2] / "ocr_models"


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
# Chữ "số" thường chỉ nhận khi đứng đầu dòng (OCR đọc "Số:" thành "số:", lát OCR5).
CODE = re.compile(r"(?:(?<!\w)S|^[\W_]*s)[ốôoỐÔO]\s*[:.]?\s*(\d+(?:\s*/\s*[\wĐđ-]+)+)")
# Dòng "Số" mà số viết tay nên OCR không đọc được ("SỐ /QĐ-BYT", "Số ^^/QĐ-BYT", "Số:lịZ' /QĐ-BYT") hoặc đọc
# ra số lẫn ký tự rác ("Số: 432„ /QĐ-BYT"): vẫn là dòng số ký hiệu (cơ quan ban hành dừng ở đây) và vẫn lấy
# được ký hiệu in sẵn; số để trống vì không đáng tin (lát OCR6). Ký hiệu phải có chữ hoa ("/tờ" trong
# "Số trang/tờ" không phải ký hiệu).
NOTATION_ONLY = re.compile(
    r"(?:(?<!\w)S|^[\W_]*s)[ốôoỐÔO]\s*[:.]?[^/\n]{0,8}?\s*"
    r"(/(?:\s*[\wĐđ-]+\s*/)*\s*[\wĐđ-]*[A-ZĐ][\wĐđ-]*)"
)
# "V/v", "V.v", "V.V", "Vv" (văn bản cũ viết nhiều kiểu, lát AI1e).
LETTER_SUBJECT = re.compile(r"(?<!\w)V(?:\s*[/.]\s*v|v(?!\w))\s*[:.]?\s*(.+)", re.I)
# Nhãn "Trích yếu:" (hoặc viết tắt "T/y:") của công văn cũ, có khi thay cho "V/v" (lát AI1e).
SUBJECT_LABEL = re.compile(r"^[\W_]*(?:Trích\s*yếu|T\s*/\s*y)\s*[:.;,]?\s*(.*)$", re.I)
# Dòng sau trích yếu: hết trích yếu.
SUBJECT_END = re.compile(r"^[\W_]*(k[íi]nh\s*g|căn\s*cứ|nơi\s*nhận)", re.I)  # "Kinh gửi": OCR mất dấu
# Dòng "Số ..." hoặc "Kính gửi" ngay dưới tên cơ quan: hết tên cơ quan, kể cả khi số ký hiệu thiếu dấu "/" nên
# CODE không nhận ra ("SỐ 460 KH-TCKT"), lát AI1e.
ORGAN_END = re.compile(r"^[\W_]*(s[ốô](?=[\s:.\d]|$)|s[6o]\s*[:.]?\s*\d|k[íi]nh\s*g|trích\s*yếu|v\s*[/.]\s*v)", re.I)
HEADER_LINES = 12
# "ngày 7 tháng 7 năm 1985"; chữ "tháng" hay bị OCR đọc sai ("thánỢ`7"), chỉ cần bắt đầu bằng "th" (lát OCR5).
DATE = re.compile(r"ngày\s+(\d{1,2})\s+th\S*?\s*(\d{1,2})\s+năm\s+(\d{4})", re.I)
# Địa danh, ngày tháng ở cột phải bị OCR ghép vào giữa trích yếu cột trái ("đi Hà nội, ngày 15 tháng 5 năm 1996 công").
PLACE_DATE = re.compile(r"((?:[^\W\d_]+\s+){0,2}[^\W\d_]+),\s*ngày\s+\S+\s+th\S*\s*\S*\s+năm\s+\S+")


def find_code(line):
    """Số ký hiệu của một dòng: "125/QĐ-UBND"; chỉ đọc được ký hiệu thì "/QĐ-UBND"; không có thì ""."""
    code = CODE.search(line)
    if code:
        return re.sub(r"\s+", "", code[1])
    notation = NOTATION_ONLY.search(line)
    return re.sub(r"\s+", "", notation[1]) if notation else ""


def has_number(code):
    """Số ký hiệu có phần số ("125/QĐ-UBND"), không chỉ có ký hiệu ("/QĐ-UBND")."""
    return bool(re.match(r"\d", code or ""))


def _drop_place_date(match):
    """Bỏ "Hà nội, ngày ... năm ...", giữ các từ chữ thường đứng trước địa danh (thuộc trích yếu)."""
    words = match[1].split()
    kept = []
    while words and not words[0][0].isupper():
        kept.append(words.pop(0))
    return f" {' '.join(kept)} "
# Câu mở đầu phần nội dung (viết hoa chữ đầu, phân biệt hoa thường): hết trích yếu. Dòng nối của trích yếu
# bắt đầu bằng chữ thường ("thực hiện kế hoạch năm") nên không bị cắt (lát OCR5).
BODY_START = re.compile(r"^(Thực hiện|Hiện nay|Theo |Nay |Để |Trong |Ngày \d)")


def _left_part(line):
    """Phần bên trái của dòng đầu trang (bỏ quốc hiệu, tiêu ngữ OCR ghép cùng dòng)."""
    # "CỘNG HÒA" hoặc cách bỏ dấu cũ "CỘNG HOÀ" (văn bản trước 2000, lát OCR5).
    # "CÔNG HOÀ": OCR đọc dấu nặng thành dấu mũ (lát AI1e).
    return re.split(r"C[ỘÔO]NG\s+H(?:ÒA|OÀ|OA)|Độc\s+lập", line, flags=re.I)[0].strip(" |-.:;,`'^ˆ¡_„“”\"=—–")


def _starts_upper(text):
    first = next((char for char in text if char.isalpha()), "")
    return bool(first) and first.isupper()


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
        if ORGAN_END.match(left):
            break
        # Tên cơ quan viết hoa chữ đầu: "viện hành chính ..." trong phần nội dung không phải tên cơ quan (lát AI1e).
        if ORGAN_START.match(left) and _starts_upper(left):
            blocks.append([left])
        elif (blocks and left == left.upper() and not CODE.search(left)
              and any(sum(char.isalpha() for char in word) >= 2 for word in left.split())
              and not _looks_noise(left)):
            blocks[-1].append(left)
    return _trim_organ(" ".join(blocks[-1])) if blocks else ""


def _looks_noise(text):
    """Dòng rác OCR ("ÑẲẾẼ"): từ dài mà nhiều dấu chồng / ký tự lạ, không có nguyên âm thường gặp."""
    words = [word for word in text.split() if any(char.isalpha() for char in word)]
    if len(words) != 1:
        return False
    word = unicodedata.normalize("NFD", words[0].casefold())
    marks = "".join(char for char in word if unicodedata.combining(char))
    letters = "".join(char for char in word if char.isalpha() and not unicodedata.combining(char))
    # Dấu không có trong tiếng Việt (Ñ: dấu ngã trên phụ âm thì xét bên dưới), chữ ngoài bảng chữ cái,
    # dấu ngã/hỏi... đứng sau phụ âm, không có nguyên âm, hoặc từ dài toàn nguyên âm.
    if any(mark not in VIET_MARKS for mark in marks) or any(char not in "abcdđeghiklmnopqrstuvxy" for char in letters):
        return True
    if re.search(r"[bcdđghklmnpqrstvx]\u0303", word):
        return True
    return not re.search(r"[aeiouy]", letters) or (len(letters) >= 3 and not re.search(r"[^aeiouy]", letters))


VIET_MARKS = "\u0300\u0301\u0303\u0309\u0323\u0302\u0306\u031b"  # huyền sắc ngã hỏi nặng, mũ, trăng, móc


def _trim_organ(name):
    """Bỏ ký tự nhiễu cuối tên cơ quan ("SỞ Y TẾ TỈNH MẪU _", "... m").

    Từ cuối toàn chữ thường là nhiễu; văn bản cũ viết hoa chữ đầu ("Bộ Y Tế") thì giữ (lát AI1e: trước đây chỉ giữ từ
    viết hoa toàn bộ nên "Bộ Y Tế" thành "Bộ Y").
    """
    words = name.split()
    while len(words) > 1 and (not any(char.isalpha() for char in words[-1]) or words[-1] == words[-1].lower()):
        words.pop()
    return " ".join(words)


def _letter_subject(lines, index, first):
    """Trích yếu công văn "V/v ...", kể cả phần xuống dòng (dòng sau bắt đầu bằng chữ thường).

    OCR hay ghép phần xuống dòng với địa danh, ngày tháng ở cột phải ("lý Thành phố A, ngày ..."):
    chỉ lấy các từ chữ thường đứng đầu dòng.
    """
    parts = [first.strip()]
    for line in lines[index + 1:index + 4]:
        if len(line.strip(" .,:;'`^ˆ¡")) <= 1:
            continue  # ký tự nhiễu đứng riêng một dòng
        if re.match(r"^(kính gửi|căn cứ)", line, re.I):
            break
        if not _starts_lower(line):
            # Năm hoặc số đứng riêng dòng ("1999.") là phần nối của trích yếu (lát OCR5).
            if re.fullmatch(r"\d{1,4}[.,]?", line.strip()):
                parts.append(line.strip())
            break
        words = []
        for word in line.split():
            if words and not _starts_lower(word):
                break
            words.append(word)
        parts.append(" ".join(words))
    return " ".join(part for part in parts if part)


def _type_title(line):
    """Tên loại của dòng tiêu đề: "QUYẾT ĐỊNH", hoặc kiểu cũ "QUYẾT ĐỊNH CỦA BỘ TRƯỞNG ..." (lát OCR5)."""
    key = title_key(line).strip(" .:")
    for name in TYPES:
        name_key = title_key(name)
        if key == name_key or key.startswith(name_key + " cua "):
            return name
    return None


def _clean_subject(text):
    """Bỏ dấu câu đứng lẻ do OCR ghép cột ("đi công , tác") và dấu chấm cuối câu."""
    text = PLACE_DATE.sub(_drop_place_date, text)
    text = re.sub(r"\s+[,.;:|_]+(?=\s)", "", f" {text} ")
    return " ".join(text.split()).strip(" .,:;-|")


def extract_fields(text):
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    header = lines[:HEADER_LINES]
    result = dict.fromkeys(FIELDS, "")
    code_line = None
    for index, line in enumerate(header):
        code = find_code(line)
        if code:
            result["code"] = code
            code_line = index
            break
    day = DATE.search("\n".join(header))
    if day:
        try:
            result["issuedDate"] = date(int(day[3]), int(day[2]), int(day[1])).strftime("%d/%m/%Y")
        except ValueError:
            pass
    # Tên cơ quan nằm trên dòng số ký hiệu; mất dòng số (OCR đọc sai) thì dừng ở tên loại văn bản.
    title_line = next((index for index, line in enumerate(header) if _type_title(_left_part(line))), None)
    stops = [index for index in (code_line, title_line) if index is not None]
    result["organName"] = _organ_name(header, min(stops) if stops else 10)
    for i, line in enumerate(lines):
        name = _type_title(line)
        if not name:
            continue
        result["typeName"] = name
        subject = []
        for candidate in lines[i + 1:i + 6]:
            if re.match(
                r"^(ủy ban|uỷ ban|chính phủ|bộ |sở |căn cứ|xét |theo đề nghị|"
                r"quyết nghị|quyết định|điều\s+\d+|kính gửi)\b", candidate, re.I
            ) or BODY_START.match(candidate.lstrip(" _-|.,:;'`")) or candidate.isupper() or re.fullmatch(r"[-_–— ]+", candidate):
                break
            subject.append(candidate.lstrip(" _-|.,:;'`") if subject else candidate)  # "- tài liệu": nhiễu đầu dòng nối
        result["subject"] = _clean_subject(" ".join(subject))
        return result
    for index, line in enumerate(header):
        subject = LETTER_SUBJECT.search(line)
        if subject:
            result.update(typeName="Công văn", subject=_clean_subject(_letter_subject(header, index, subject[1])))
            break
    return result



PDF_LOCK = Lock()
PIPELINE_VERSION = "docops-vie-header-v5"  # v5: lát AI1e (trích yếu cột trái)
HEADER_HEIGHT = 0.42  # phần đầu trang 1 được đọc
# Cột trái của thể thức văn bản (tên cơ quan, "Số: ...", "V/v ..."): đọc riêng một lần nữa để
# dòng số ký hiệu không bị ghép với địa danh, ngày tháng ở cột phải. Đo trên 30 văn bản giả lập:
# số ký hiệu đúng 19/30 khi chỉ đọc cả đầu trang, 29/30 khi đọc riêng cột trái (rộng 42–50%,
# cao 22–34% trang đều cho 29/30).
LEFT_WIDTH = 0.46
LEFT_HEIGHT = 0.28
LEFT_PSM = 6  # tesserocr.PSM.SINGLE_BLOCK
# Cột trái đọc bằng VietOCR: khoảng trống lớn hơn ngần ấy lần chiều cao dòng là hết trích yếu (lát AI1e). Trên 60
# công văn dò lỗi, mọi ngưỡng từ 0,5 đến 1,5 cho cùng kết quả; dòng của một khối có khoảng trống âm, trước phần nội
# dung là 1,5–5,8 lần.
PARAGRAPH_GAP = 1.0
# Lớp chữ PDF cho ít hơn số trường này thì đọc thêm ảnh (lớp chữ do máy scan tự OCR thường kém).
TEXT_LAYER_MIN_FIELDS = 3


@lru_cache(maxsize=1)
def model_directory():
    directory = tempfile.TemporaryDirectory(prefix="docops-ocr-")
    (Path(directory.name) / "vie.traineddata").write_bytes(gzip.decompress(LANG.read_bytes()))
    return directory


def first_code(text):
    """Số ký hiệu đầu tiên trong các dòng đầu của một vùng chữ, chuẩn hóa bỏ khoảng trắng."""
    for line in [s.strip() for s in text.splitlines() if s.strip()][:HEADER_LINES]:
        code = find_code(line)
        if code:
            return code
    return ""


def left_column_organ(text):
    lines = [s.strip() for s in text.splitlines() if s.strip()][:HEADER_LINES]
    stop = next((index for index, line in enumerate(lines) if find_code(line)), len(lines))
    return _organ_name(lines, stop)


def left_column_subject(text):
    """Trích yếu công văn đọc trong cột trái: "V/v ...", hoặc "Trích yếu: ..." không có "V/v" (lát AI1e).

    Cột trái không có địa danh, ngày tháng của cột phải, nên dòng xuống được nối cả khi bắt đầu bằng chữ hoa hay
    chữ số ("... quý" / "I/1997", "... Doanh nghiệp" / "Tư nhân"), khác _letter_subject đọc trên cả đầu trang.
    Hết trích yếu ở dòng trống (khoảng cách lớn giữa hai dòng, xem vietocr_reader.lines_to_text), "Kính gửi",
    "Căn cứ", câu mở đầu nội dung hoặc dòng ngày tháng; nhiều nhất 4 dòng.
    """
    lines = [line.strip() for line in text.splitlines()]
    for index, line in enumerate(lines):
        letter = LETTER_SUBJECT.search(line)
        label = None if letter else SUBJECT_LABEL.match(line)
        if letter:
            parts, start = [letter[1]], index + 1
        elif label and label[1].strip(" .:;,-"):
            parts, start = [label[1]], index + 1
        elif label:
            following = next((other for other in lines[index + 1:] if other), "")
            if not following or LETTER_SUBJECT.search(following):
                continue  # "Trích yếu" đứng riêng, dòng sau là "V/v ...": xét ở dòng sau
            parts, start = [], index + 1
            while start < len(lines) and not lines[start]:
                start += 1
        else:
            continue
        for following in lines[start:start + 4 - len(parts)]:
            if (not following or SUBJECT_END.match(following) or BODY_START.match(following)
                    or DATE.search(following) or PLACE_DATE.search(following)):
                break
            parts.append(following)
        return _clean_subject(" ".join(parts))
    return ""


def merge_left_column(values, left_text):
    """Ưu tiên số ký hiệu đọc ở cột trái; tên cơ quan cột trái chỉ dùng khi đầu trang không có.

    Cột trái chỉ đọc được ký hiệu (thiếu số) thì không thay số ký hiệu đầy đủ đã đọc ở đầu trang (lát OCR6).
    Trích yếu công văn lấy ở cột trái khi đọc được (lát AI1e): không lẫn cột phải nên không bị cắt cụt.
    """
    merged = dict(values)
    subject = left_column_subject(left_text)
    if subject and merged.get("typeName", "") in ("", "Công văn"):
        merged.update(typeName="Công văn", subject=subject)
    code = first_code(left_text)
    if code and (has_number(code) or not has_number(merged.get("code"))):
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


def _ocr_page(page, scale, header_crop, left_crop, word_scores):
    """Đọc ảnh trang 1 bằng Tesseract: cả đầu trang (PSM tự động) và riêng cột trái."""
    import tesserocr

    with tesserocr.PyTessBaseAPI(path=model_directory().name, lang="vie", psm=tesserocr.PSM.AUTO) as engine:
        with closing(page.render(scale=scale, crop=header_crop)) as bitmap:
            raw, confidence = _tesseract(engine, bitmap.to_pil(), word_scores)
    # Cột trái: chế độ tự động trước; không ra số ký hiệu (giấy ố, gạch "-----" sát dòng "Số:" làm mất dòng)
    # thì đọc lại như MỘT khối chữ (PSM 6). Chỉ dùng PSM 6 thì văn bản thể thức mới đôi khi đọc sai ký hiệu
    # ("55/IBB-BM"), nên không thay hẳn (lát OCR5, đo trên mẫu giả lập kiểu cũ và văn bản demo).
    with closing(page.render(scale=scale, crop=left_crop)) as bitmap:
        left_image = bitmap.to_pil()
    for psm in (tesserocr.PSM.AUTO, LEFT_PSM):
        with tesserocr.PyTessBaseAPI(path=model_directory().name, lang="vie", psm=psm) as engine:
            left_raw, _left_confidence = _tesseract(engine, left_image, word_scores)
        if first_code(left_raw):
            break
    return raw, left_raw, confidence


def filled_count(values):
    """Số trường đọc được; số ký hiệu chỉ có ký hiệu (thiếu số) chưa tính (lát OCR6)."""
    return sum(1 for field in FIELDS if values.get(field) and (field != "code" or has_number(values[field])))


def tesseract_available():
    try:
        import tesserocr  # noqa: F401
    except ImportError:
        return False
    return True


def configured_engine():
    value = (os.environ.get("OCR_ENGINE") or "auto").strip().lower()
    if value not in ENGINE_SETTINGS:
        logger.warning("OCR_ENGINE=%r không hợp lệ (auto, vietocr, tesseract): dùng auto", value)
        return "auto"
    return value


def model_dir():
    return Path(os.environ.get("OCR_MODEL_DIR") or DEFAULT_MODEL_DIR)


def vietocr_available():
    from server.services import vietocr_reader

    if not vietocr_reader.models_present(model_dir()):
        return False
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def image_engine():
    """Bộ đọc ảnh dùng cho lần nhận dạng này: "vietocr" hoặc "tesseract" (Tesseract có thể chưa cài: lỗi 503)."""
    setting = configured_engine()
    if setting != "tesseract" and vietocr_available():
        return "vietocr"
    if setting == "vietocr":
        logger.warning("OCR_ENGINE=vietocr nhưng thiếu mô hình ở %s hoặc chưa cài onnxruntime/OpenCV: dùng Tesseract",
                       model_dir())
    return "tesseract"


def warm_up():
    """Nạp sẵn mô hình VietOCR lúc máy chủ khởi động (chạy ở luồng nền) để lần bấm gợi ý đầu không chờ ~2 giây."""
    if image_engine() != "vietocr":
        return False
    from server.services import vietocr_reader

    vietocr_reader.load_reader(model_dir())
    logger.info("Đã nạp mô hình OCR học sâu (dò dòng PP-OCRv5 + VietOCR) từ %s", model_dir())
    return True


def _vietocr_page(page, scale, header_crop, left_size, word_scores):
    """Đọc ảnh đầu trang bằng dò dòng PP-OCRv5 + VietOCR (lát AI1), MỘT lần cho cả đầu trang.

    Cột trái (tên cơ quan, "Số: ...", "V/v ...") không đọc lại như Tesseract: lấy các dòng đã nhận dạng có tâm nằm
    trong vùng cột trái (``left_size`` = rộng, cao tính bằng điểm ảnh của ảnh đầu trang), nên thời gian chỉ một lượt.
    """
    from server.services import vietocr_reader

    reader = vietocr_reader.load_reader(model_dir())
    with closing(page.render(scale=scale, crop=header_crop)) as bitmap:
        lines = reader.read_lines(bitmap.to_pil())
    left_width, left_height = left_size
    left = [line for line in lines if (line[0] + line[2]) / 2 < left_width and (line[1] + line[3]) / 2 < left_height]
    scores = []
    for line in lines:
        scores += line[5]
        for word, score in vietocr_reader.word_confidences(line[4], line[5]):
            key = title_key(word).strip(".,:;")
            if key:
                word_scores[key] = min(score, word_scores.get(key, score))
    confidence = round(100 * sum(scores) / len(scores)) if scores else None
    raw = vietocr_reader.lines_to_text([line[:5] for line in lines])
    left_text = vietocr_reader.lines_to_text([line[:5] for line in left], paragraph_gap=PARAGRAPH_GAP)
    return raw, left_text, confidence


def fill_blanks(image_values, layer_values):
    """Kết quả đọc ảnh, ô trống lấy từ lớp chữ PDF; số ký hiệu ảnh thiếu phần số thì lấy của lớp chữ nếu có số."""
    merged = dict(image_values)
    for field in FIELDS:
        layer = layer_values.get(field) or ""
        if not merged.get(field) or (field == "code" and not has_number(merged[field]) and has_number(layer)):
            merged[field] = layer or merged.get(field) or ""
    return merged


def recognize_document(path, *, from_image=False):
    """Đọc 5 trường từ trang 1.

    Bộ đọc VietOCR (lát AI1, image_engine() == "vietocr"): luôn đọc ảnh bằng mô hình học sâu, lớp chữ PDF chỉ bù ô
    trống (không bù khi ``from_image``). Bộ đọc Tesseract: có lớp chữ PDF thì dùng trước; lớp chữ rỗng, hoặc chỉ cho
    ít hơn TEXT_LAYER_MIN_FIELDS trường (lớp chữ do máy scan OCR kém, lát OCR5), thì đọc ảnh bằng Tesseract và giữ
    kết quả nhiều trường hơn.
    """
    import pypdfium2 as pdfium

    start = time.perf_counter()
    word_scores = {}
    engine = image_engine()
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
            values = merge_left_column(extract_fields(raw), left_raw) if raw else {}
            if engine == "vietocr":
                # Lát AI1: mô hình học sâu luôn đọc ảnh, vì lớp chữ do máy scan tự OCR kém hơn đọc ảnh (OB1: cơ quan
                # 56% so với 85%); lớp chữ chỉ bù ô ảnh không đọc được, trừ khi người dùng bấm "Gợi ý lại từ ảnh".
                scale = min(200 / 72, 3200 / max(width, height))
                left_size = (width * LEFT_WIDTH * scale, height * LEFT_HEIGHT * scale)
                image_raw, image_left, confidence = _vietocr_page(
                    page, scale, (0, bottom, 0, 0), left_size, word_scores)
                image_values = merge_left_column(extract_fields(image_raw), image_left)
                layer_values = {} if from_image else values
                values = fill_blanks(image_values, layer_values) if layer_values else image_values
                if values == layer_values and filled_count(image_values) == 0 and raw:
                    method, word_scores, confidence = "text_layer", {}, None
                else:
                    method, raw = "vietocr", image_raw
                    values = {field: values.get(field) or "" for field in FIELDS}
            weak_layer = (engine == "tesseract" and bool(raw) and filled_count(values) < TEXT_LAYER_MIN_FIELDS
                          and tesseract_available())
            if engine == "tesseract" and (from_image or not raw or weak_layer):
                scale = min(200 / 72, 3200 / max(width, height))
                left_crop = (0, left_bottom, width * (1 - LEFT_WIDTH), 0)
                image_raw, image_left, image_confidence = _ocr_page(
                    page, scale, (0, bottom, 0, 0), left_crop, word_scores)
                image_values = merge_left_column(extract_fields(image_raw), image_left)
                if not weak_layer or filled_count(image_values) > filled_count(values):
                    method = "tesseract"
                    raw, values, confidence = image_raw, image_values, image_confidence
                else:
                    word_scores = {}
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
