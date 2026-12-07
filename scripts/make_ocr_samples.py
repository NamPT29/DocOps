"""Tạo bộ PDF văn bản hành chính GIẢ LẬP kèm đáp án, để chạy thử scripts/ocr_eval.py.

    python scripts/make_ocr_samples.py --out D:\\ocr\\gia_lap --count 30 --seed 1
    python scripts/ocr_eval.py --pdf-dir D:\\ocr\\gia_lap\\pdf --answers D:\\ocr\\gia_lap\\dap_an.csv --out D:\\ocr\\kq

Mỗi PDF là MỘT ẢNH trang A4 200 DPI (không có lớp chữ), bố cục đầu trang theo thể thức văn bản hành chính:
cơ quan (một hoặc hai dòng) và số ký hiệu bên trái; quốc hiệu, tiêu ngữ, địa danh ngày tháng bên phải;
tên loại và trích yếu ở giữa; công văn thì trích yếu "V/v ..." dưới số ký hiệu.
Ba mức ảnh xoay vòng: "sach" (sạch), "nhieu" (chấm nhiễu, nhạt), "nghieng" (nghiêng ~1°, hơi mờ).
Toàn bộ tên cơ quan, địa danh, số hiệu là giả; chân trang ghi "DỮ LIỆU GIẢ LẬP".

--kieu cu (lát OCR5): văn bản kiểu cũ trước 2000 như tài liệu lưu trữ thật hay gặp: chữ máy chữ (font đơn cách),
"Số: 05 /TCCB" (ký hiệu là phòng ban), "Trích yếu:" rồi "V/V ..." ở cột trái, "Hà nội, ngày 2 tháng 1 năm 1997" (không
bù số 0), "KÍNH GỬI: ...", quyết định có tiêu đề "QUYẾT ĐỊNH CỦA BỘ TRƯỞNG ..." rồi "Về việc ...". Ba mức ảnh:
"cu_sach" (giấy hơi ngà), "cu_o_vang" (giấy ố vàng, vết loang, chữ nhạt không đều), "cu_mo" (nghiêng, mờ, nhiễu).
Đây KHÔNG phải bản scan thật: kết quả trên bộ này chỉ để kiểm script và so sánh sơ bộ.
Cần Pillow (requirements-ocr.txt) và một font TrueType có tiếng Việt (tự tìm, hoặc --font/--bold-font).
"""
from __future__ import annotations

import argparse
import csv
import random
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PAGE = (1654, 2339)  # A4 ở 200 DPI
DPI = 200
VARIANTS = ("sach", "nhieu", "nghieng")
OLD_VARIANTS = ("cu_sach", "cu_o_vang", "cu_mo")
TYPEWRITER_CANDIDATES = (
    "C:/Windows/Fonts/cour.ttf",
    "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)
FONT_CANDIDATES = (
    ("C:/Windows/Fonts/times.ttf", "C:/Windows/Fonts/timesbd.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/Library/Fonts/Times New Roman.ttf", "/Library/Fonts/Times New Roman Bold.ttf"),
)

# Cơ quan giả: (cơ quan chủ quản hoặc "", cơ quan ban hành, chữ viết tắt trong ký hiệu).
ORGANS = (
    ("", "ỦY BAN NHÂN DÂN TỈNH MẪU", "UBND"),
    ("", "ỦY BAN NHÂN DÂN HUYỆN AN BÌNH", "UBND"),
    ("ỦY BAN NHÂN DÂN TỈNH MẪU", "SỞ NỘI VỤ", "SNV"),
    ("ỦY BAN NHÂN DÂN TỈNH MẪU", "SỞ TÀI CHÍNH", "STC"),
    ("", "BỘ THỬ NGHIỆM", "BTN"),
    ("ỦY BAN NHÂN DÂN HUYỆN AN BÌNH", "PHÒNG NỘI VỤ", "PNV"),
)
PLACES = ("Tỉnh Mẫu", "An Bình", "Thành phố Mẫu")
# (tên loại hiển thị, viết tắt trong ký hiệu)
TYPES = (
    ("Quyết định", "QĐ"), ("Báo cáo", "BC"), ("Thông báo", "TB"), ("Tờ trình", "TTr"),
    ("Kế hoạch", "KH"), ("Biên bản", "BB"), ("Công văn", ""),
)
SUBJECTS = (
    "Về việc phê duyệt kế hoạch số hóa tài liệu lưu trữ năm {year}",
    "Về việc thành lập tổ công tác chỉnh lý tài liệu",
    "Kết quả kiểm tra công tác văn thư, lưu trữ năm {year}",
    "Về việc giao chỉ tiêu nhập liệu hồ sơ cho các đơn vị",
    "Tình hình thực hiện nhiệm vụ quý {quarter} năm {year}",
    "Phương án bảo quản tài liệu giấy xuống cấp tại kho lưu trữ",
    "Về việc điều chỉnh thời hạn bàn giao cơ sở dữ liệu tài liệu số",
)
LETTER_SUBJECTS = (
    "gửi danh mục hồ sơ đề nghị số hóa",
    "đề nghị cung cấp mục lục chỉnh lý",
    "phối hợp kiểm tra chất lượng bản scan",
)


# Kiểu cũ: (cơ quan, các ký hiệu phòng ban hay gặp). Tên giả.
OLD_ORGANS = (
    ("BỘ THỬ NGHIỆM", ("TCCB", "VP", "KHTC", "VS")),
    ("ỦY BAN NHÂN DÂN TỈNH MẪU", ("UB", "VX", "TC")),
    ("SỞ Y TẾ TỈNH MẪU", ("TCCB", "NV")),
)
OLD_PLACES = ("Hà nội", "Tỉnh Mẫu", "An Bình")
OLD_LETTER_SUBJECTS = (
    "cử cán bộ đi công tác nước ngoài",
    "phòng chống dịch bệnh mùa hè",
    "báo cáo tình hình thực hiện kế hoạch năm {year}",
    "xin bổ sung kinh phí sửa chữa kho lưu trữ",
    "tổ chức hội nghị tổng kết công tác văn thư",
)
OLD_DECISION_SUBJECTS = (
    "Về việc thành lập Hội đồng xác định giá trị tài liệu",
    "Về việc nâng bậc lương cho cán bộ, công nhân viên",
    "Về việc ban hành quy chế công tác văn thư, lưu trữ",
)


def find_typewriter_font(path=None):
    for candidate in ((path,) if path else TYPEWRITER_CANDIDATES):
        if candidate and Path(candidate).is_file():
            return candidate
    raise FileNotFoundError("Không tìm thấy font đơn cách (máy chữ) có tiếng Việt; chỉ định --typewriter-font.")


def make_old_document(rng: random.Random, index: int) -> dict:
    """Văn bản kiểu cũ (trước 2000): nội dung và đáp án, chưa vẽ."""
    organ, departments = rng.choice(OLD_ORGANS)
    year = rng.randint(1985, 1999)
    month, day = rng.randint(1, 12), rng.randint(1, 28)
    number = rng.randint(1, 450)
    department = rng.choice(departments)
    letter = rng.random() < 0.7
    if letter:
        type_name, subject = "Công văn", rng.choice(OLD_LETTER_SUBJECTS).format(year=year)
    else:
        type_name, subject = "Quyết định", rng.choice(OLD_DECISION_SUBJECTS)
    return {
        "file": f"vbcu_{index:03d}.pdf",
        "variant": OLD_VARIANTS[index % len(OLD_VARIANTS)],
        "style": "cu",
        "organ": organ,
        "place": rng.choice(OLD_PLACES),
        "day": day, "month": month, "year": year,
        "number_text": f"{number:02d}",
        "subject_inline": letter and rng.random() < 0.4,  # "Trích yếu: V/v ..." cùng một dòng
        "answer": {
            "typeName": type_name,
            "code": f"{number:02d}/{department}",
            "issuedDate": f"{day:02d}/{month:02d}/{year}",
            "organName": organ,
            "subject": subject,
        },
    }


def render_old(doc: dict, font_path: str):
    """Bố cục máy chữ: cột trái cơ quan, số, trích yếu; cột phải quốc hiệu, ngày; giữa "KÍNH GỬI"."""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(font_path, 34)
    small = ImageFont.truetype(font_path, 28)
    image = Image.new("L", PAGE, 255)
    draw = ImageDraw.Draw(image)

    def centered(text, center_x, y, face=font):
        # Nét đậm 1 điểm ảnh: chữ máy chữ in hằn, đậm hơn font đơn cách thường.
        draw.text((center_x - draw.textlength(text, font=face) / 2, y), text, fill=0, font=face,
                  stroke_width=1, stroke_fill=0)

    answer = doc["answer"]
    left_x, right_x = 400, 1180
    centered(doc["organ"], left_x, 160)
    centered("-----", left_x, 200)
    number, department = answer["code"].split("/")
    centered(f"Số: {number} /{department}", left_x, 250)
    centered("CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM", right_x, 160)
    centered("Độc lập - Tự do - Hạnh phúc", right_x, 205)
    centered("----------", right_x, 245)
    centered(f"{doc['place']}, ngày {doc['day']} tháng {doc['month']} năm {doc['year']}", right_x, 320)
    if answer["typeName"] == "Công văn":
        if doc["subject_inline"]:
            lines = textwrap.wrap(f"Trích yếu: V/v {answer['subject']}.", 30)
        else:
            lines = ["Trích yếu:", *textwrap.wrap(f"V/V {answer['subject']}.", 24)]
        for offset, line in enumerate(lines):
            centered(line, left_x, 320 + offset * 44)
        body_y = 320 + 44 * len(lines) + 120
        centered("KÍNH GỬI: Các đơn vị trực thuộc", PAGE[0] / 2, body_y)
        body_y += 110
    else:
        body_y = 520
        centered("QUYẾT ĐỊNH CỦA BỘ TRƯỞNG", PAGE[0] / 2, body_y)
        for offset, line in enumerate(textwrap.wrap(answer["subject"], 46)):
            centered(line, PAGE[0] / 2, body_y + 56 + offset * 46)
        body_y += 56 + 46 * len(textwrap.wrap(answer["subject"], 46)) + 80
    for offset, line in enumerate((
        "Thực hiện chỉ thị của cấp trên về công tác năm nay,",
        "đề nghị các đơn vị khẩn trương triển khai thực hiện.",
        "1. Nội dung giả lập dùng để kiểm thử nhận dạng ký tự.",
    )):
        draw.text((180, body_y + offset * 50), line, fill=0, font=font, stroke_width=1, stroke_fill=0)
    centered("DỮ LIỆU GIẢ LẬP – KHÔNG PHẢI VĂN BẢN THẬT", PAGE[0] / 2, PAGE[1] - 150, small)
    return degrade_old(image, doc["variant"], seed=doc["file"])


def degrade_old(image, variant: str, *, seed: str):
    """Giấy ngà / ố vàng, mực máy chữ không đều, nghiêng, mờ. Trả ảnh RGB."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    rng = random.Random(seed)
    width, height = image.size
    # Mực máy chữ không đều: làm nhạt ngẫu nhiên từng mảng chữ.
    ink = Image.new("L", image.size, 0)
    ink_draw = ImageDraw.Draw(ink)
    for _ in range(400 if variant != "cu_sach" else 120):
        x, y = rng.randrange(width), rng.randrange(height)
        radius = rng.randint(20, 70)
        ink_draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=rng.randint(30, 90))
    ink = ink.filter(ImageFilter.GaussianBlur(12))
    image = ImageChops.add(image, ink)  # chữ đen thành xám ở các mảng nhạt
    if variant == "cu_mo":
        angle = rng.choice((-1, 1)) * rng.uniform(0.8, 1.6)
        image = image.rotate(angle, resample=3, fillcolor=255).filter(ImageFilter.GaussianBlur(1.1))
    paper = (238, 228, 200) if variant == "cu_sach" else (222, 200, 150)
    rgb = Image.merge("RGB", [image.point(lambda v, c=c: int(v * c / 255)) for c in paper])
    if variant != "cu_sach":
        stains = Image.new("L", image.size, 0)
        stain_draw = ImageDraw.Draw(stains)
        for _ in range(14):
            x, y = rng.randrange(width), rng.randrange(height)
            radius = rng.randint(80, 260)
            stain_draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=rng.randint(25, 60))
        stains = stains.filter(ImageFilter.GaussianBlur(40))
        brown = Image.new("RGB", image.size, (120, 80, 30))
        rgb = Image.composite(brown, rgb, stains)
        pixels = rgb.load()
        for _ in range(width * height // 400):
            x, y = rng.randrange(width), rng.randrange(height)
            pixels[x, y] = (90, 70, 40)
    return rgb


def find_fonts(regular=None, bold=None):
    if regular:
        return regular, bold or regular
    for regular_path, bold_path in FONT_CANDIDATES:
        if Path(regular_path).is_file():
            return regular_path, bold_path if Path(bold_path).is_file() else regular_path
    raise FileNotFoundError("Không tìm thấy font có tiếng Việt; chỉ định --font và --bold-font.")


def make_document(rng: random.Random, index: int) -> dict:
    """Nội dung và đáp án của văn bản thứ index (không vẽ)."""
    parent, organ, organ_abbr = rng.choice(ORGANS)
    type_name, type_abbr = rng.choice(TYPES)
    year = rng.randint(1995, 2024)
    month = rng.randint(1, 12)
    day = rng.randint(1, 28)
    number = rng.randint(1, 1500)
    notation = f"{type_abbr}-{organ_abbr}" if type_abbr else organ_abbr
    if type_abbr == "":
        subject = rng.choice(LETTER_SUBJECTS)
    else:
        subject = rng.choice(SUBJECTS).format(year=year, quarter=rng.randint(1, 4))
    return {
        "file": f"vb_{index:03d}.pdf",
        "variant": VARIANTS[index % len(VARIANTS)],
        "parent": parent,
        "organ": organ,
        "place": rng.choice(PLACES),
        "day": day, "month": month, "year": year,
        "answer": {
            "typeName": type_name,
            "code": f"{number}/{notation}",
            "issuedDate": f"{day:02d}/{month:02d}/{year}",
            "organName": organ,
            "subject": subject,
        },
    }


def render(doc: dict, fonts):
    from PIL import Image, ImageDraw, ImageFont

    regular_path, bold_path = fonts
    size = 37  # ~13,5pt ở 200 DPI
    regular = ImageFont.truetype(regular_path, size)
    bold = ImageFont.truetype(bold_path, size)
    title = ImageFont.truetype(bold_path, 42)
    small = ImageFont.truetype(regular_path, 30)
    image = Image.new("L", PAGE, 255)
    draw = ImageDraw.Draw(image)

    def centered(text, center_x, y, font):
        width = draw.textlength(text, font=font)
        draw.text((center_x - width / 2, y), text, fill=0, font=font)

    left_x, right_x = 430, 1170
    y = 150
    if doc["parent"]:
        centered(doc["parent"], left_x, y, regular)
        y += 48
    centered(doc["organ"], left_x, y, bold)
    y += 60
    # Thể thức NĐ 30/2020: dòng "Số" ngang dòng địa danh, ngày tháng; trích yếu công văn ở dưới. Dữ liệu demo bật cờ
    # này (cơ quan cấp Bộ chỉ một dòng tên); bộ đo OCR giữ bố cục cũ để kết quả đã đo vẫn lặp lại được.
    if doc.get("code_on_date_row"):
        y = max(y, 258)
    answer = doc["answer"]
    centered(f"Số: {answer['code']}", left_x, y, regular)
    if answer["typeName"] == "Công văn":
        for offset, line in enumerate(textwrap.wrap(f"V/v {answer['subject']}", 34)):
            centered(line, left_x, y + 52 + offset * 44, regular)

    centered("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", right_x, 150, bold)
    centered("Độc lập - Tự do - Hạnh phúc", right_x, 200, bold)
    centered(f"{doc['place']}, ngày {doc['day']:02d} tháng {doc['month']:02d} năm {doc['year']}",
             right_x, 280, regular)

    body_y = 520
    if answer["typeName"] == "Công văn":
        centered("Kính gửi: Các đơn vị trực thuộc", PAGE[0] / 2, body_y, regular)
        body_y += 90
    else:
        centered(answer["typeName"].upper(), PAGE[0] / 2, body_y, title)
        for offset, line in enumerate(textwrap.wrap(answer["subject"], 52)):
            centered(line, PAGE[0] / 2, body_y + 66 + offset * 48, bold)
        body_y += 66 + 48 * len(textwrap.wrap(answer["subject"], 52)) + 60
    for offset, line in enumerate((
        "Căn cứ Luật Lưu trữ và các văn bản hướng dẫn thi hành;",
        "Theo đề nghị của đơn vị chủ trì, nội dung chi tiết như sau:",
        "1. Nội dung giả lập dùng để kiểm thử nhận dạng ký tự.",
        "2. Các đơn vị liên quan có trách nhiệm thực hiện.",
    )):
        draw.text((150, body_y + offset * 52), line, fill=0, font=regular)
    # Khối chữ ký (tùy chọn, dữ liệu demo): chức vụ, "(Đã ký)", họ tên; bộ đo OCR không có khối này.
    if doc.get("signer"):
        sign_y = body_y + 4 * 52 + 90
        for offset, (line, font) in enumerate(((doc["signer"]["title"].upper(), bold), ("(Đã ký)", regular),
                                               ("", regular), (doc["signer"]["name"], bold))):
            if line:
                centered(line, right_x, sign_y + offset * 52, font)
    centered("DỮ LIỆU GIẢ LẬP – KHÔNG PHẢI VĂN BẢN THẬT", PAGE[0] / 2, PAGE[1] - 150, small)
    return degrade(image, doc["variant"], seed=doc["file"])


def degrade(image, variant: str, *, seed: str):
    from PIL import ImageFilter

    rng = random.Random(seed)
    if variant == "nhieu":
        pixels = image.load()
        width, height = image.size
        for _ in range(width * height // 180):
            x, y = rng.randrange(width), rng.randrange(height)
            pixels[x, y] = rng.choice((0, 90, 160))
        image = image.point(lambda value: min(255, int(value * 0.82 + 40)))
    elif variant == "nghieng":
        angle = rng.choice((-1, 1)) * rng.uniform(0.6, 1.4)
        image = image.rotate(angle, resample=3, fillcolor=255).filter(ImageFilter.GaussianBlur(0.9))
    return image


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Tạo PDF văn bản giả lập có đáp án để đo OCR.")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--font")
    parser.add_argument("--bold-font")
    parser.add_argument("--kieu", choices=("moi", "cu"), default="moi",
                        help="moi: thể thức hiện hành (mặc định); cu: văn bản cũ đánh máy, giấy ố vàng")
    parser.add_argument("--typewriter-font", help="font đơn cách có tiếng Việt cho --kieu cu")
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if out.is_relative_to(REPO.resolve()):
        print("Lỗi: hãy tạo bộ giả lập ngoài repo.", file=sys.stderr)
        return 2
    old = args.kieu == "cu"
    fonts = find_typewriter_font(args.typewriter_font) if old else find_fonts(args.font, args.bold_font)
    rng = random.Random(args.seed)
    (out / "pdf").mkdir(parents=True, exist_ok=True)
    with (out / "dap_an.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file", "variant", "typeName", "code", "issuedDate", "organName", "subject"])
        for index in range(1, args.count + 1):
            doc = make_old_document(rng, index) if old else make_document(rng, index)
            image = render_old(doc, fonts) if old else render(doc, fonts)
            image.convert("RGB").save(out / "pdf" / doc["file"], "PDF", resolution=DPI)
            answer = doc["answer"]
            writer.writerow([doc["file"], doc["variant"], answer["typeName"], answer["code"],
                             answer["issuedDate"], answer["organName"], answer["subject"]])
    print(f"Đã tạo {args.count} PDF giả lập trong {out / 'pdf'} và đáp án {out / 'dap_an.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
