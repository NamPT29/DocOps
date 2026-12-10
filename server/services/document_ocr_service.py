from contextlib import closing
from functools import lru_cache
import gzip
import logging
from pathlib import Path
import re
import tempfile
from threading import Lock
import time
import unicodedata
from datetime import date

logger = logging.getLogger(__name__)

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
LETTER_SUBJECT = re.compile(r"(?<!\w)V\s*/\s*v\s*[:.]?\s*(.+)", re.I)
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
    return re.split(r"CỘNG\s+H(?:ÒA|OÀ|OA)|Độc\s+lập", line, flags=re.I)[0].strip(" |-.:;,`'^ˆ¡_„“”\"=—–")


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
    """Bỏ ký tự nhiễu cuối tên cơ quan ("SỞ Y TẾ TỈNH MẪU _", "... m"): tên cơ quan viết hoa toàn bộ."""
    words = name.split()
    while len(words) > 1 and (not any(char.isalpha() for char in words[-1]) or words[-1] != words[-1].upper()):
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
PIPELINE_VERSION = "docops-vie-header-v4"
HEADER_HEIGHT = 0.42  # phần đầu trang 1 được đọc
# Cột trái của thể thức văn bản (tên cơ quan, "Số: ...", "V/v ..."): đọc riêng một lần nữa để
# dòng số ký hiệu không bị ghép với địa danh, ngày tháng ở cột phải. Đo trên 30 văn bản giả lập:
# số ký hiệu đúng 19/30 khi chỉ đọc cả đầu trang, 29/30 khi đọc riêng cột trái (rộng 42–50%,
# cao 22–34% trang đều cho 29/30).
LEFT_WIDTH = 0.46
LEFT_HEIGHT = 0.28
LEFT_PSM = 6  # tesserocr.PSM.SINGLE_BLOCK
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


def merge_left_column(values, left_text):
    """Ưu tiên số ký hiệu đọc ở cột trái; tên cơ quan cột trái chỉ dùng khi đầu trang không có.

    Cột trái chỉ đọc được ký hiệu (thiếu số) thì không thay số ký hiệu đầy đủ đã đọc ở đầu trang (lát OCR6).
    """
    merged = dict(values)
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


def item_text(item, level):
    """Chữ của một từ/dòng Tesseract; rỗng khi tesserocr báo "No text returned".

    Tesseract có thể trả về khung từ không có chữ (gặp ở trang bìa scan trên Windows): tesserocr ném RuntimeError,
    trước đây làm hỏng cả lượt đọc ("Không đọc được trang đầu của PDF"). Bỏ qua từ đó là đủ.
    """
    try:
        return item.GetUTF8Text(level) or ""
    except RuntimeError:
        return ""


def _tesseract(engine, image, word_scores):
    import tesserocr

    engine.SetImage(image)
    text = engine.GetUTF8Text().strip()
    confidence = max(0, min(100, engine.MeanTextConf()))
    iterator = engine.GetIterator()
    if iterator:
        level = tesserocr.RIL.WORD
        for word in tesserocr.iterate_level(iterator, level):
            key = title_key(item_text(word, level)).strip(".,:;")
            if key:
                score = max(0, min(100, word.Confidence(level)))
                word_scores[key] = min(score, word_scores.get(key, score))
    return text, confidence


def _ocr_page(page, scale, header_crop, left_crop, word_scores, reread=None):
    """Đọc ảnh trang 1 bằng Tesseract: cả đầu trang (PSM tự động) và riêng cột trái.

    Có VietOCR (vietocr_service.line_reader) thì đọc lại dòng số và dòng ngày (OB5); tên các mốc đã đọc lại
    ghi vào ``reread`` (list) nếu có truyền.
    """
    import tesserocr

    from server.services.vietocr_service import line_reader

    read_line = line_reader()
    with tesserocr.PyTessBaseAPI(path=model_directory().name, lang="vie", psm=tesserocr.PSM.AUTO) as engine:
        with closing(page.render(scale=scale, crop=header_crop)) as bitmap:
            header_image = bitmap.to_pil()
        raw, confidence = _tesseract(engine, header_image, word_scores)
        header_lines = tesseract_lines(engine) if read_line else []
    # Cột trái: chế độ tự động trước; không ra số ký hiệu (giấy ố, gạch "-----" sát dòng "Số:" làm mất dòng)
    # thì đọc lại như MỘT khối chữ (PSM 6). Chỉ dùng PSM 6 thì văn bản thể thức mới đôi khi đọc sai ký hiệu
    # ("55/IBB-BM"), nên không thay hẳn (lát OCR5, đo trên mẫu giả lập kiểu cũ và văn bản demo).
    with closing(page.render(scale=scale, crop=left_crop)) as bitmap:
        left_image = bitmap.to_pil()
    for psm in (tesserocr.PSM.AUTO, LEFT_PSM):
        with tesserocr.PyTessBaseAPI(path=model_directory().name, lang="vie", psm=psm) as engine:
            left_raw, _left_confidence = _tesseract(engine, left_image, word_scores)
            left_lines = tesseract_lines(engine) if read_line else []
        if first_code(left_raw):
            break
    if read_line:
        # VietOCR chỉ là bước phụ: lỗi ở đây (mô hình, khung dòng lạ) thì giữ nguyên chữ Tesseract, không làm hỏng OCR.
        try:
            new_raw, header_done = reread_anchors(raw, header_lines, header_image, read_line, anchors=HEADER_ANCHORS)
            new_left, left_done = reread_anchors(left_raw, left_lines, left_image, read_line, anchors=LEFT_ANCHORS)
        except Exception as exc:  # noqa: BLE001
            logger.warning("VietOCR đọc lại số, ngày bị lỗi, giữ kết quả Tesseract: %s: %s", type(exc).__name__, exc)
        else:
            raw, left_raw = new_raw, new_left
            if reread is not None:
                reread.append("vietocr")
                reread.extend(sorted(set(header_done) | set(left_done)))
    return raw, left_raw, confidence


# --- OB5: VietOCR đọc lại dòng số và dòng ngày (bật khi có mô hình, vietocr_service) ------------------
#
# Tesseract vẫn đọc cả đầu trang và cột trái. Chữ in sẵn "Số:" và "ngày … tháng … năm" thường vẫn đọc được dù phần
# số viết tay chèn vào thì không, nên dùng làm MỐC: lấy khung dòng Tesseract tìm thấy, cắt dòng đó (tách đoạn ở
# khoảng trống lớn giữa hai cột), cho VietOCR đọc lại rồi thay đúng dòng đó trong chữ Tesseract. Các dòng khác giữ
# chữ Tesseract; không thấy mốc thì giữ nguyên. Đo 10/12/2026 trên 111 văn bản thật (docs/ket-qua-ocr-sohoaocr.md).

CODE_ANCHOR = re.compile(r"(?i)^\W{0,3}s[ốồổỗộoôóòỏõọ]\s*[:;.,]")
DATE_ANCHOR = re.compile(r"(?i)ng[àaáảãạ]y.*(th[áaàảãạ]ng|n[ăaắằẳẵặ]m)|th[áaàảãạ]ng.*n[ăaắằẳẵặ]m")
SEGMENT_GAP = 2.0  # khoảng trống > 2 lần chiều cao dòng giữa hai chữ: tách đoạn (cột trái / cột phải)
DATE_GROW_RIGHT = 4.0  # dòng ngày: nới sang phải 4 lần chiều cao dòng (năm viết tay sau chữ "năm" in sẵn)
HEADER_ANCHORS = (("ngày", DATE_ANCHOR, DATE_GROW_RIGHT), ("số", CODE_ANCHOR, 0.0))
LEFT_ANCHORS = (("số", CODE_ANCHOR, 0.0),)


def find_anchor(lines, pattern):
    """Dòng đầu tiên (theo thứ tự Tesseract) có chữ khớp mốc; lines: [{"text", "box", "words"}]."""
    return next((line for line in lines if pattern.search(line["text"] or "")), None)


def line_segments(line, *, width, height, grow_right=0.0, gap=SEGMENT_GAP):
    """Các khung cần đọc lại của một dòng: tách ở khoảng trống lớn giữa các chữ, đệm trên dưới, kẹp trong ảnh."""
    x0, y0, x1, y1 = line["box"]
    tall = max(1, y1 - y0)
    groups = []
    for box in sorted(line.get("words") or [], key=lambda box: box[0]):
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
        box = (max(0, int(gx0 - pad_x)), max(0, int(min(gy0, y0) - pad_y)),
               min(width, int(right)), min(height, int(max(gy1, y1) + pad_y)))
        if box[2] - box[0] >= 2 and box[3] - box[1] >= 2:  # khung lệch ra ngoài ảnh hoặc rỗng: bỏ
            boxes.append(box)
    return boxes


def substitute_line(raw, old, new):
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


def tesseract_lines(engine):
    """Dòng chữ Tesseract vừa đọc: chữ, khung dòng, khung từng từ (gán từ vào dòng chứa tâm của từ)."""
    import tesserocr

    lines = []
    iterator = engine.GetIterator()
    if not iterator:
        return lines
    for item in tesserocr.iterate_level(iterator, tesserocr.RIL.TEXTLINE):
        box = item.BoundingBox(tesserocr.RIL.TEXTLINE)
        if box:
            lines.append({"text": item_text(item, tesserocr.RIL.TEXTLINE).strip(), "box": box, "words": []})
    for item in tesserocr.iterate_level(engine.GetIterator(), tesserocr.RIL.WORD):
        box = item.BoundingBox(tesserocr.RIL.WORD)
        if not box:
            continue
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        for line in lines:
            x0, y0, x1, y1 = line["box"]
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                line["words"].append(box)
                break
    return lines


def filled_count(values):
    """Số trường đọc được; số ký hiệu chỉ có ký hiệu (thiếu số) chưa tính (lát OCR6)."""
    return sum(1 for field in FIELDS if values.get(field) and (field != "code" or has_number(values[field])))


def tesseract_available():
    try:
        import tesserocr  # noqa: F401
    except ImportError:
        return False
    return True


# Người ký (lát OB8): vùng chữ ký bên phải trang; trang 1 chỉ nửa dưới (nửa trên có "BỘ TRƯỞNG BỘ Y TẾ" ở
# tên văn bản), trang 2, 3 cả chiều cao (văn bản 2 trang thường ký ở đầu trang 2). Đọc như một khối chữ (PSM 6),
# không ra thì chữ thưa (PSM 11, đọc được tên dưới con dấu, chữ ký đè). Đo trên 111 văn bản Bộ Y tế.
SIGNER_PAGES = 3
SIGNER_LEFT = 0.45
SIGNER_FIRST_TOP = 0.45
SIGNER_DPI = 250
SIGNER_PSMS = (6, 11)


def _signer_regions(document):
    for index in range(min(len(document), SIGNER_PAGES)):
        with closing(document[index]) as page:
            yield index, page, page.get_width(), page.get_height()


def read_signer_candidates(document, *, from_image=False):
    """Họ tên người ký đọc được, theo thứ tự tin cậy (dừng ở trang đầu tiên đọc ra tên). Lỗi thì []."""
    from server.services.signer_service import signer_from_text

    try:
        if not from_image:
            for index, page, width, height in _signer_regions(document):
                top = height * (1 - SIGNER_FIRST_TOP) if index == 0 else height
                with closing(page.get_textpage()) as layer:
                    name = signer_from_text(layer.get_text_bounded(width * SIGNER_LEFT, 0, width, top))
                if name:
                    return [name]
        if not tesseract_available():
            return []
        import tesserocr

        engines = {}
        try:
            for index, page, width, height in _signer_regions(document):
                crop = (width * SIGNER_LEFT, 0, 0, height * SIGNER_FIRST_TOP if index == 0 else 0)
                with closing(page.render(scale=SIGNER_DPI / 72, crop=crop)) as bitmap:
                    image = bitmap.to_pil()
                for psm in SIGNER_PSMS:
                    if psm not in engines:
                        engines[psm] = tesserocr.PyTessBaseAPI(path=model_directory().name, lang="vie", psm=psm)
                    engines[psm].SetImage(image)
                    name = signer_from_text(engines[psm].GetUTF8Text())
                    if name:
                        return [name]
        finally:
            for engine in engines.values():
                engine.End()
    except (OSError, RuntimeError, ValueError, IndexError) as exc:
        logger.warning("OCR người ký lỗi, bỏ qua: %s: %s", type(exc).__name__, exc)
    return []


def recognize_document(path, *, from_image=False, signer=False):
    """Đọc 5 trường từ trang 1.

    Có lớp chữ PDF thì dùng trước; lớp chữ rỗng, hoặc chỉ cho ít hơn TEXT_LAYER_MIN_FIELDS trường
    (lớp chữ do máy scan OCR kém, lát OCR5), thì đọc ảnh bằng Tesseract và giữ kết quả nhiều trường hơn.
    ``signer=True``: đọc thêm họ tên người ký (``signer_candidates``, lát OB8); máy chủ khớp với tên đã nhập.
    """
    import pypdfium2 as pdfium

    start = time.perf_counter()
    word_scores = {}
    reread = []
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
            weak_layer = bool(raw) and filled_count(values) < TEXT_LAYER_MIN_FIELDS and tesseract_available()
            if from_image or not raw or weak_layer:
                scale = min(200 / 72, 3200 / max(width, height))
                left_crop = (0, left_bottom, width * (1 - LEFT_WIDTH), 0)
                image_raw, image_left, image_confidence = _ocr_page(
                    page, scale, (0, bottom, 0, 0), left_crop, word_scores, reread)
                image_values = merge_left_column(extract_fields(image_raw), image_left)
                if not weak_layer or filled_count(image_values) > filled_count(values):
                    method = "tesseract+vietocr" if reread else "tesseract"
                    raw, values, confidence = image_raw, image_values, image_confidence
                else:
                    word_scores = {}
        signer_candidates = read_signer_candidates(document, from_image=from_image) if signer else []
    number, notation = split_code(values["code"])
    values.update(codeNumber=number, codeNotation=notation)
    field_confidence = {}
    for field, value in values.items():
        tokens = title_key(value).split()
        scores = [word_scores[token] for token in tokens if token in word_scores]
        field_confidence[field] = round(min(scores)) if scores and len(scores) == len(tokens) else None
    return {
        "pipeline": PIPELINE_VERSION + ("+vietocr" if method == "tesseract+vietocr" else ""),
        "method": method,
        "reread": reread[1:] if method == "tesseract+vietocr" else [],
        "seconds": round(time.perf_counter() - start, 3),
        "raw": raw,
        "fields": values,
        "page_confidence": confidence,
        "field_confidence": field_confidence,
        **({"signer_candidates": signer_candidates} if signer else {}),
    }
