"""OCR đầu trang văn bản: tách trường và API POST /api/files/{uuid}/ocr (nhánh test_ocr, lát OCR1)."""
import sys
import types

import pytest
from fastapi import HTTPException
from fastapi.responses import FileResponse

from server.routers import submissions
from server.services import document_ocr_service
from server.services.document_ocr_service import extract_fields


def test_extract_multiline_resolution_header():
    fields = extract_fields(
        "CÔNG BÁO/Số 1129 + 1130/Ngày 08-12-2020 83\n"
        "ỦY BAN THƯỜNG VỤ QUỐC HỘI\n"
        "Số: 1072/NQ-UBTVQH14\n"
        "Hà Nội, ngày 19 tháng 11 năm 2020\n"
        "NGHỊ QUYẾT\n"
        "Phê chuẩn kết quả bầu Chủ tịch Hội đồng nhân dân\n"
        "tỉnh Trà Vinh khóa IX, nhiệm kỳ 2016 - 2021\n"
        "ỦY BAN THƯỜNG VỤ QUỐC HỘI\n"
        "Căn cứ Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam;\n"
    )
    assert fields == {
        "typeName": "Nghị quyết",
        "code": "1072/NQ-UBTVQH14",
        "issuedDate": "19/11/2020",
        "organName": "ỦY BAN THƯỜNG VỤ QUỐC HỘI",
        "subject": "Phê chuẩn kết quả bầu Chủ tịch Hội đồng nhân dân "
        "tỉnh Trà Vinh khóa IX, nhiệm kỳ 2016 - 2021",
    }


def test_extract_official_letter_subject():
    fields = extract_fields("CHÍNH PHỦ\nSố: 12/CP\nV/v gửi hồ sơ\nKính gửi: Bộ Nội vụ")
    assert fields["typeName"] == "Công văn"
    assert fields["organName"] == "CHÍNH PHỦ"
    assert fields["subject"] == "gửi hồ sơ"
    assert fields["issuedDate"] == ""


# --- API POST /api/files/{uuid}/ocr (gộp nhánh test_ocr, lát OCR1) -----------------

USER = {"id": 7, "username": "nv1", "full_name": "Nhân viên 1", "role": "user", "session_id": "s1"}


@pytest.fixture()
def ocr_api(monkeypatch, tmp_path):
    pdf = tmp_path / "u-1.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    calls = {"pdf": [], "limit": [], "ocr": []}

    def fake_pdf(uuid_filename, current_user, db):
        calls["pdf"].append((uuid_filename, current_user["id"]))
        return FileResponse(str(pdf), media_type="application/pdf")

    def fake_limit(scope, user_id, **_kwargs):
        calls["limit"].append((scope, user_id))

    def fake_ocr(path, *, from_image=False):
        calls["ocr"].append((path, from_image))
        return {"pipeline": "p", "method": "tesseract" if from_image else "text_layer", "seconds": 0.1,
                "raw": "TOÀN VĂN TRANG ĐẦU", "fields": {"code": "12/QĐ"}, "page_confidence": None,
                "field_confidence": {"code": None}}

    monkeypatch.setattr(submissions, "api_get_pdf_file", fake_pdf)
    monkeypatch.setattr(submissions, "enforce_heavy_api_rate_limit", fake_limit)
    monkeypatch.setattr(document_ocr_service, "recognize_document", fake_ocr)
    calls["path"] = str(pdf)
    return calls


def call(from_image=False):
    return submissions.api_recognize_document("u-1.pdf", from_image=from_image, current_user=USER, db=None)


def test_api_returns_fields_without_the_full_page_text(ocr_api):
    result = call()
    assert result == {"status": "ok", "data": {
        "pipeline": "p", "method": "text_layer", "seconds": 0.1, "fields": {"code": "12/QĐ"},
        "page_confidence": None, "field_confidence": {"code": None},
    }}
    assert ocr_api["pdf"] == [("u-1.pdf", 7)], "quyền xem PDF kiểm bằng API tải PDF có sẵn"
    assert ocr_api["limit"] == [("document_ocr", 7)]
    assert ocr_api["ocr"] == [(ocr_api["path"], False)]

    assert call(from_image=True)["data"]["method"] == "tesseract"
    assert ocr_api["ocr"][-1] == (ocr_api["path"], True)


def test_api_refuses_before_ocr_when_the_pdf_is_not_allowed(ocr_api, monkeypatch):
    def denied(*_args):
        raise HTTPException(status_code=403, detail="Không có quyền")

    monkeypatch.setattr(submissions, "api_get_pdf_file", denied)
    with pytest.raises(HTTPException) as refused:
        call()
    assert refused.value.status_code == 403
    assert ocr_api["ocr"] == [] and ocr_api["limit"] == []


def test_api_refuses_images_and_rate_limits(ocr_api, monkeypatch, tmp_path):
    image = tmp_path / "anh.png"
    image.write_bytes(b"png")
    monkeypatch.setattr(submissions, "api_get_pdf_file",
                        lambda *_args: FileResponse(str(image), media_type="image/png"))
    with pytest.raises(HTTPException) as not_pdf:
        call()
    assert not_pdf.value.status_code == 415

    monkeypatch.setattr(submissions, "api_get_pdf_file",
                        lambda *_args: FileResponse(ocr_api["path"], media_type="application/pdf"))

    def too_fast(*_args, **_kwargs):
        raise HTTPException(status_code=429, detail="Bạn thao tác quá nhanh.")

    monkeypatch.setattr(submissions, "enforce_heavy_api_rate_limit", too_fast)
    with pytest.raises(HTTPException) as limited:
        call()
    assert limited.value.status_code == 429
    assert ocr_api["ocr"] == []


@pytest.mark.parametrize(("error", "status", "message"), [
    (ImportError("tesserocr"), 503, "chưa cài bộ nhận dạng OCR"),
    (ValueError("bad pdf"), 422, "Không đọc được trang đầu"),
    (RuntimeError("pdfium"), 422, "Không đọc được trang đầu"),
])
def test_api_maps_engine_errors(ocr_api, monkeypatch, error, status, message):
    def broken(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(document_ocr_service, "recognize_document", broken)
    with pytest.raises(HTTPException) as failed:
        call()
    assert failed.value.status_code == status
    assert message in failed.value.detail


def test_only_input_users_may_call_the_ocr_route():
    route = next(r for r in submissions.router.routes if r.path == "/api/files/{uuid_filename}/ocr")
    assert route.methods == {"POST"}
    dependencies = {dependency.call for dependency in route.dependant.dependencies}
    assert submissions.get_input_user in dependencies


def test_extract_ignores_an_impossible_date_and_reads_the_agency_before_the_motto():
    fields = extract_fields(
        "ỦY BAN NHÂN DÂN TỈNH MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "Số: 07/BC-UBND\n"
        "Tỉnh Mẫu, ngày 31 tháng 02 năm 2021\n"
        "BÁO CÁO\n"
        "Tình hình số hóa tài liệu (dữ liệu giả lập)\n"
        "Căn cứ kế hoạch năm\n"
    )
    assert fields["organName"] == "ỦY BAN NHÂN DÂN TỈNH MẪU"
    assert fields["issuedDate"] == "", "ngày 31/02 không tồn tại"
    assert (fields["typeName"], fields["subject"]) == ("Báo cáo", "Tình hình số hóa tài liệu (dữ liệu giả lập)")


# --- OCR3: ba lỗi bộ tách trường tìm ra khi đo trên bộ giả lập ---------------------------


def test_two_line_organ_takes_the_issuing_organ_not_the_parent():
    fields = extract_fields(
        "ỦY BAN NHÂN DÂN HUYỆN AN BÌNH. CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "PHÒNG NỘI VỤ Độc lập - Tự do - Hạnh phúc\n"
        "Số: 1000/TTr-PNV An Bình, ngày 04 tháng 04 năm 2020\n"
        "TỜ TRÌNH\n"
        "Về việc phê duyệt kế hoạch số hóa\n"
    )
    assert fields["organName"] == "PHÒNG NỘI VỤ"
    assert fields["code"] == "1000/TTr-PNV"


def test_organ_name_wrapped_on_two_lines_is_joined():
    fields = extract_fields(
        "ỦY BAN NHÂN DÂN TỈNH MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "SỞ VĂN HÓA, THỂ THAO Độc lập - Tự do - Hạnh phúc\n"
        "VÀ DU LỊCH\n"
        "Số: 15/KH-SVHTTDL Tỉnh Mẫu, ngày 02 tháng 03 năm 2021\n"
    )
    assert fields["organName"] == "SỞ VĂN HÓA, THỂ THAO VÀ DU LỊCH"
    single = extract_fields("ỦY BAN NHÂN DÂN\nHUYỆN AN BÌNH\nSố: 3/UBND\n")
    assert single["organName"] == "ỦY BAN NHÂN DÂN HUYỆN AN BÌNH", "tên một cơ quan viết hai dòng"


def test_code_is_found_after_noise_and_not_taken_from_the_body():
    noisy = extract_fields(
        "ỦY BAN NHÂN DÂN TĨNH MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "¡ Số: 1260/TTr-UBND Độc lập - Tự do - Hạnh phúc\n"
    )
    assert noisy["code"] == "1260/TTr-UBND"
    assert extract_fields("BỘ NỘI VỤ\nSố: 12/2020/TT-BNV\n")["code"] == "12/2020/TT-BNV"
    body_only = extract_fields(
        "BỘ NỘI VỤ\nQUYẾT ĐỊNH\nVề việc thử nghiệm\nCăn cứ Nghị định số 30/2020/NĐ-CP;\n"
    )
    assert body_only["code"] == "", "số của văn bản khác, không lấy từ phần căn cứ"


def test_letter_subject_keeps_its_wrapped_line():
    fields = extract_fields(
        "ỦY BAN NHÂN DÂN TỈNH MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "SỞ TÀI CHÍNH Độc lập - Tự do - Hạnh phúc\n"
        "Số: 410/STC An Bình, ngày 18 tháng 10 năm 2006\n"
        "V/v phối hợp kiểm tra chất lượng\n"
        "bản scan\n"
        "Kính gửi: Các đơn vị trực thuộc\n"
    )
    assert (fields["typeName"], fields["subject"]) == ("Công văn", "phối hợp kiểm tra chất lượng bản scan")
    merged = extract_fields(
        "BỘ THỬ NGHIỆM CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "Số: 913/BTN Độc lập - Tự do - Hạnh phúc\n"
        "ˆ V/v đề nghị cung cấp mục lục chỉnh\n"
        "lý Thành phố Mẫu, ngày 23 tháng 01 năm 2019\n"
        "ÿ\n"
        "Kính gửi: Các đơn vị trực thuộc\n"
    )
    assert merged["subject"] == "đề nghị cung cấp mục lục chỉnh lý", "bỏ địa danh cột phải ghép cùng dòng"
    assert merged["issuedDate"] == "23/01/2019"


def test_organ_stops_at_the_type_title_when_the_code_line_is_unreadable():
    fields = extract_fields(
        "ỦY BAN NHÂN DÂN TỈNH MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "SỞ NỘI VỤ ` Độc lập - Tự do - Hạnh phúc\n"
        "GÓ: 1086/KK17R1Ỹ An Bình, ngày 28 tháng 08 năm 2023\n"
        "KẾ HOẠCH\n"
        "Về việc giao chỉ tiêu nhập liệu\n"
    )
    assert fields["organName"] == "SỞ NỘI VỤ"
    assert fields["code"] == "", "OCR đọc sai dòng số: để trống, không đoán"
    assert fields["typeName"] == "Kế hoạch"


# --- OCR4: đọc riêng cột trái đầu trang (tên cơ quan, số ký hiệu, V/v) ----------------------

HEADER_TEXT = (
    "ỦY BAN NHÂN DÂN TỈNH MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
    "SỞ NỘI VỤ Độc lập - Tự do - Hạnh phúc\n"
    "S T0G/OP PNE Tỉnh Mẫu, ngày 06 tháng 10 năm 2020\n"  # dòng số bị ghép với cột phải, đọc sai
    "QUYẾT ĐỊNH\n"
    "Kết quả kiểm tra công tác văn thư\n"
)
LEFT_TEXT = "ỦY BAN NHÂN DÂN TỈNH MẪU\nSỞ NỘI VỤ\nSố: 706/QĐ-SNV\n"


def test_left_column_code_wins_and_left_organ_only_fills_a_gap():
    header = extract_fields(HEADER_TEXT)
    assert header["code"] == ""
    merged = document_ocr_service.merge_left_column(header, LEFT_TEXT)
    assert merged["code"] == "706/QĐ-SNV"
    assert merged["organName"] == "SỞ NỘI VỤ"
    assert header["code"] == "", "không sửa dict đầu vào"
    misread = dict(header, code="50/QH9-VNV")  # đầu trang đọc ra một số sai
    assert document_ocr_service.merge_left_column(misread, LEFT_TEXT)["code"] == "706/QĐ-SNV", "cột trái thắng"

    no_organ = dict(header, organName="")
    assert document_ocr_service.merge_left_column(no_organ, LEFT_TEXT)["organName"] == "SỞ NỘI VỤ"
    kept = dict(header, organName="BỘ THỬ NGHIỆM", code="1/BTN")
    assert document_ocr_service.merge_left_column(kept, "BỘ KHÁC\nkhông có số\n") == kept


class _Closable:
    def close(self):
        pass


@pytest.fixture()
def fake_engines(monkeypatch):
    """pypdfium2 và tesserocr giả: ghi lại vùng đọc, trả chữ theo vùng."""
    calls = {"bounded": [], "render": []}
    width, height = 600.0, 800.0

    class Layer(_Closable):
        def get_text_bounded(self, left, bottom, right, top):
            calls["bounded"].append((left, bottom, right, top))
            if not calls["text_layer"]:
                return ""
            if calls.get("layer_text") is not None:  # lớp chữ kém do máy scan tự OCR (lát OCR5)
                return calls["layer_text"]
            return LEFT_TEXT if right < width else HEADER_TEXT

    class Bitmap(_Closable):
        def __init__(self, crop):
            self.crop = crop

        def to_pil(self):
            return self.crop

    class Page(_Closable):
        def get_width(self):
            return width

        def get_height(self):
            return height

        def get_textpage(self):
            return Layer()

        def render(self, scale, crop):
            calls["render"].append((round(scale, 3), crop))
            return Bitmap(crop)

    class Document:
        def __init__(self, path):
            pass

        def __enter__(self):
            return [Page()]

        def __exit__(self, *exc):
            return False

    class Engine:
        def __init__(self, **kwargs):
            self.image = None
            self.psm = kwargs.get("psm")
            calls.setdefault("psm", []).append(self.psm)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def SetImage(self, image):
            self.image = image

        def GetUTF8Text(self):
            if calls.get("image_text") is not None:
                return calls["image_text"]
            if self.image[2] != 0 and self.psm == 3 and calls.get("left_auto_text") is not None:
                return calls["left_auto_text"]  # chế độ tự động làm mất dòng "Số:" ở cột trái
            return HEADER_TEXT if self.image[2] == 0 else LEFT_TEXT

        def MeanTextConf(self):
            return 80

        def GetIterator(self):
            return None

    monkeypatch.setitem(sys.modules, "pypdfium2", types.SimpleNamespace(PdfDocument=Document))
    monkeypatch.setitem(sys.modules, "tesserocr", types.SimpleNamespace(
        PyTessBaseAPI=Engine, PSM=types.SimpleNamespace(AUTO=3), RIL=types.SimpleNamespace(WORD=3),
        iterate_level=lambda *_args: [],
    ))
    monkeypatch.setattr(document_ocr_service, "model_directory", lambda: types.SimpleNamespace(name="model"))
    calls["text_layer"] = True
    calls["size"] = (width, height)
    return calls


def test_text_layer_also_reads_the_left_column(fake_engines):
    result = document_ocr_service.recognize_document("a.pdf")
    width, height = fake_engines["size"]
    assert fake_engines["bounded"] == [
        (0, height * (1 - 0.42), width, height),               # 42% đầu trang
        (0, height * (1 - 0.28), width * 0.46, height),        # cột trái: rộng 46%, cao 28%
    ]
    assert fake_engines["render"] == [], "có lớp chữ thì không nhận dạng ảnh"
    assert result["method"] == "text_layer"
    assert result["pipeline"] == "docops-vie-header-v4"
    assert result["fields"]["code"] == "706/QĐ-SNV"
    assert (result["fields"]["codeNumber"], result["fields"]["codeNotation"]) == ("706", "/QĐ-SNV")
    assert result["fields"]["organName"] == "SỞ NỘI VỤ"
    assert result["raw"] == HEADER_TEXT.strip()


def test_image_path_recognizes_the_header_then_the_left_column(fake_engines):
    fake_engines["text_layer"] = False
    result = document_ocr_service.recognize_document("a.pdf")
    width, height = fake_engines["size"]
    scale = round(200 / 72, 3)
    assert fake_engines["render"] == [
        (scale, (0, height * (1 - 0.42), 0, 0)),               # cắt bỏ 58% dưới
        (scale, (0, height * (1 - 0.28), width * (1 - 0.46), 0)),    # cắt bỏ 72% dưới và 54% bên phải
    ]
    assert result["method"] == "tesseract"
    assert result["fields"]["code"] == "706/QĐ-SNV"
    assert result["page_confidence"] == 80
    assert fake_engines["psm"] == [3, 3], "cột trái ra số ký hiệu ở chế độ tự động thì không đọc lại"


def test_left_column_is_reread_as_one_block_when_auto_loses_the_code_line(fake_engines):
    """Lát OCR5: giấy ố, gạch "-----" sát dòng "Số:" làm chế độ tự động bỏ mất dòng; đọc lại PSM 6."""
    fake_engines["text_layer"] = False
    fake_engines["left_auto_text"] = "SỞ NỘI VỤ\n-----\n"
    result = document_ocr_service.recognize_document("a.pdf")
    assert fake_engines["psm"] == [3, 3, 6]
    assert len(fake_engines["render"]) == 2, "ảnh cột trái vẽ một lần, đọc hai lượt"
    assert result["fields"]["code"] == "706/QĐ-SNV"


def test_weak_text_layer_falls_back_to_the_image(fake_engines):
    """Lớp chữ có nhưng chỉ cho 1 trường (máy scan OCR kém): đọc thêm ảnh, giữ bên nhiều trường hơn (lát OCR5)."""
    fake_engines["layer_text"] = "Tinh Mau, ngay 3 thang 4 nam 1990\n~~ ;; ..\n"
    result = document_ocr_service.recognize_document("a.pdf")
    assert len(fake_engines["render"]) == 2, "lớp chữ kém thì nhận dạng ảnh"
    assert result["method"] == "tesseract"
    assert result["fields"]["code"] == "706/QĐ-SNV"
    assert result["fields"]["organName"] == "SỞ NỘI VỤ"
    assert result["raw"] == HEADER_TEXT.strip()


def test_weak_text_layer_is_kept_when_the_image_is_not_better(fake_engines):
    fake_engines["layer_text"] = "Số: 12/UB\nngày 3 tháng 4 năm 1990\n"
    fake_engines["image_text"] = "~~ ;; ..\n"
    result = document_ocr_service.recognize_document("a.pdf")
    assert len(fake_engines["render"]) == 2
    assert result["method"] == "text_layer"
    assert (result["fields"]["code"], result["fields"]["issuedDate"]) == ("12/UB", "03/04/1990")
    assert result["page_confidence"] is None


def test_text_layer_with_enough_fields_never_renders(fake_engines):
    fake_engines["layer_text"] = "SỞ NỘI VỤ\nSố: 12/UB\nngày 3 tháng 4 năm 1990\n"
    result = document_ocr_service.recognize_document("a.pdf")
    assert result["fields"]["organName"] == "SỞ NỘI VỤ"
    assert fake_engines["render"] == [], "đủ 3 trường thì không nhận dạng ảnh"
    assert result["method"] == "text_layer"


def test_weak_text_layer_without_tesseract_keeps_the_layer(fake_engines, monkeypatch):
    monkeypatch.setitem(sys.modules, "tesserocr", None)  # import tesserocr -> ImportError
    fake_engines["layer_text"] = "Số: 12/UB\n"
    result = document_ocr_service.recognize_document("a.pdf")
    assert fake_engines["render"] == []
    assert (result["method"], result["fields"]["code"]) == ("text_layer", "12/UB")


def test_code_notation_keeps_the_leading_slash():
    split = document_ocr_service.split_code
    assert split("125/QĐ-UBND") == ("125", "/QĐ-UBND")
    assert split("12/2020/NĐ-CP") == ("12", "/2020/NĐ-CP"), "ký hiệu nhiều đoạn giữ nguyên"
    assert split("") == ("", "")
    assert split("125") == ("125", ""), "không có ký hiệu thì để trống, không để mỗi dấu /"
    assert split("125/") == ("125", "")


# Văn bản kiểu cũ trước 2000 (máy chữ, giấy ố), chữ lấy từ kết quả Tesseract thật trên mẫu giả lập --kieu cu (lát OCR5).
OLD_DECISION = (
    "ỦY BAN NHÂN DÂN TỈNH MẪU _ CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
    "u Độc lập - Tự do - Hạnh phúc\n"
    "Số: 281 /TC : - T n\n"
    "Tỉnh Mẫu, ngày 22 thánỢ`5 năm 1999\n"
    "QUYẾT ĐỊNH CỦA BỘ TRƯỞNG\n"
    "Về việc thành lập Hội đồng xác định giá trị\n"
    "- tài liệu\n"
    "Thực hiện chỉ thị của cấp trên về công tác năm nay,\n"
)


def test_old_style_decision_title_with_issuer_and_plain_header():
    fields = extract_fields(OLD_DECISION)
    assert fields == {
        "typeName": "Quyết định",          # "QUYẾT ĐỊNH CỦA BỘ TRƯỞNG"
        "code": "281/TC",                  # "Số: 281 /TC" có khoảng trắng trước dấu /
        "issuedDate": "22/05/1999",        # "thánỢ`5": chữ "tháng" đọc sai
        "organName": "ỦY BAN NHÂN DÂN TỈNH MẪU",  # quốc hiệu cũ "CỘNG HOÀ", ký tự "_" nhiễu
        "subject": "Về việc thành lập Hội đồng xác định giá trị tài liệu",  # dừng ở "Thực hiện"
    }


def test_old_style_letter_subject_merged_with_place_and_date():
    fields = extract_fields(
        "_ SỞ Y TẾ TỈNH MẪU „“=CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "----- Độc lập - Tự do — Hạnh phúc\n"
        "số: 360 /NV m\n"
        "Trích yếu: V/v cử cán bộ đi Hà nội, ngày 15 tháng 5 năm 1996\n"
        "công tác nước ngoài.\n"
        "KÍNH GỬI: Các đơn vị trực thuộc\n"
    )
    assert fields["typeName"] == "Công văn"
    assert fields["subject"] == "cử cán bộ đi công tác nước ngoài", "bỏ địa danh, ngày; giữ chữ 'đi' đứng trước"
    assert fields["organName"] == "SỞ Y TẾ TỈNH MẪU"
    assert fields["code"] == "360/NV", "'số:' chữ thường đầu dòng vẫn là số ký hiệu"
    assert fields["issuedDate"] == "15/05/1996"


def test_old_style_letter_subject_continues_with_a_bare_year_and_skips_noise_organ_line():
    fields = extract_fields(
        "BỘ THỬ NGHIỆM CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "ÑẲẾẼ Độc lập - Tự do - Hạnh phúc\n"
        "Số: 61 /VS\n"
        "V/V báo cáo tình hình thực hiện kế hoạch năm\n"
        "1999.\n"
        "KÍNH GỬI: Các đơn vị trực thuộc\n"
    )
    assert fields["organName"] == "BỘ THỬ NGHIỆM", "dòng rác 'ÑẲẾẼ' không nối vào tên cơ quan"
    assert fields["subject"] == "báo cáo tình hình thực hiện kế hoạch năm 1999"


def test_lowercase_so_inside_the_body_is_not_a_code():
    fields = extract_fields("BỘ THỬ NGHIỆM\nCăn cứ Nghị định số 30/2020/NĐ-CP\n")
    assert fields["code"] == ""


def test_noise_word_detection():
    noise = document_ocr_service._looks_noise
    assert [noise(word) for word in ("ÑẲẾẼ", "Ÿ", "AEIOU")] == [True, True, True]
    assert [noise(word) for word in ("HUYỆN", "ĐẢNG", "ỦY", "NGHĨA", "VÀ DU LỊCH")] == [False] * 5


# --- OCR6: số viết tay (OCR không đọc được số) nhưng ký hiệu in sẵn -------------------------------
# Mẫu giả lập theo kiểu lớp chữ do phần mềm máy scan tự OCR: số viết tay bị bỏ trống hoặc thành ký tự rác.

def test_numberless_code_line_stops_the_organ_and_keeps_the_notation():
    fields = extract_fields(
        "BỘ MẪU\n"
        "SỐ /QĐ-BM\n"
        "CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "Hà Nội,ngày tháng02 năm 2005\n"
        "QUYẾT ĐỊNH CỦA BỘ TRƯỞNG BỘ MẪU\n"
        "Về việc tặng Bằng khen\n"
    )
    assert fields["organName"] == "BỘ MẪU", "dòng 'SỐ /QĐ-BM' không nối vào tên cơ quan"
    assert fields["code"] == "/QĐ-BM"
    assert document_ocr_service.split_code(fields["code"]) == ("", "/QĐ-BM"), "số để trống, ký hiệu giữ"
    assert fields["typeName"] == "Quyết định"


@pytest.mark.parametrize("line, code", [
    ("Số ^^/QĐ-BM", "/QĐ-BM"),             # số viết tay thành ký tự rác
    ("Số:lịZ' /QĐ-BM", "/QĐ-BM"),          # rác có chữ và dấu nháy
    ("Số: 432„ /QĐ-BM", "/QĐ-BM"),         # số đọc ra lẫn rác: không tin, bỏ số
    ("Số: 12/2020/NĐ-CP", "12/2020/NĐ-CP"),  # số in đọc được: giữ nguyên như trước
    ("Số trang/tờ", ""),                   # không phải ký hiệu (không có chữ hoa)
    ("Số lượng hồ sơ đã nộp đủ / QĐ-BM", ""),  # chữ nằm giữa quá dài: không phải dòng số ký hiệu
])
def test_find_code_reads_the_notation_when_the_number_is_unreadable(line, code):
    assert document_ocr_service.find_code(line) == code


def test_left_column_notation_does_not_replace_a_full_code():
    header = extract_fields("BỘ MẪU\nSố: 371/QĐ-BM\nQUYẾT ĐỊNH\nVề việc tặng Bằng khen\n")
    assert header["code"] == "371/QĐ-BM"
    merged = document_ocr_service.merge_left_column(header, "BỘ MẪU\nSố ^^/QĐ-BM\n")
    assert merged["code"] == "371/QĐ-BM", "cột trái chỉ có ký hiệu thì không xóa số đã đọc ở đầu trang"

    notation_only = dict(header, code="/QĐ-BM")
    assert document_ocr_service.merge_left_column(notation_only, "BỘ MẪU\nSố: 372/QĐ-BM\n")["code"] == "372/QĐ-BM"
    empty = dict(header, code="")
    assert document_ocr_service.merge_left_column(empty, "BỘ MẪU\nSố ^^/QĐ-BM\n")["code"] == "/QĐ-BM"
    assert document_ocr_service.left_column_organ("BỘ MẪU\nSỐ /QĐ-BM\nQUYẾT ĐỊNH\n") == "BỘ MẪU"


def test_notation_without_number_is_not_counted_as_a_filled_code():
    count = document_ocr_service.filled_count
    assert count({"typeName": "Quyết định", "code": "/QĐ-BM"}) == 1
    assert count({"typeName": "Quyết định", "code": "371/QĐ-BM"}) == 2


def test_weak_layer_with_only_a_notation_still_tries_the_image(fake_engines):
    """Lớp chữ cho cơ quan, tên loại và ký hiệu thiếu số: chỉ tính 2 trường (< 3) nên vẫn đọc ảnh;
    ảnh cho số ký hiệu đầy đủ thì lấy ảnh."""
    fake_engines["layer_text"] = "SỞ NỘI VỤ\nSỐ /QĐ-SNV\nQUYẾT ĐỊNH\n"
    result = document_ocr_service.recognize_document("a.pdf")
    assert len(fake_engines["render"]) == 2, "ký hiệu thiếu số không tính là đã đọc được số ký hiệu"
    assert result["method"] == "tesseract"
    assert result["fields"]["code"] == "706/QĐ-SNV"


# --- Lát AI1: bộ đọc ảnh học sâu (dò dòng PP-OCRv5 + VietOCR) -----------------------------------------------------

# Dòng đọc được trên ảnh đầu trang (tọa độ điểm ảnh của ảnh 600x800 điểm PDF vẽ ở tỉ lệ 200/72): ảnh rộng ~1667,
# cột trái rộng 46% (~767) và cao 28% trang (~622). Không có dòng ngày tháng: ô ngày lấy từ lớp chữ.
def _line(box, text, score, low_at=None):
    scores = [score] * len(text)
    if low_at is not None:
        scores[text.index(low_at)] = 0.6
    return (*box, text, scores)


VIETOCR_LINES = [
    _line((10, 10, 600, 40), "ỦY BAN NHÂN DÂN TỈNH MẪU", 0.99),
    _line((900, 10, 1600, 40), "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", 0.99),
    _line((100, 50, 400, 80), "SỞ NỘI VỤ", 0.97),
    _line((950, 50, 1550, 80), "Độc lập - Tự do - Hạnh phúc", 0.99),
    _line((50, 100, 500, 130), "Số: 706/QĐ-SNV", 0.95, low_at="7"),
    _line((600, 200, 1000, 230), "QUYẾT ĐỊNH", 0.99),
    _line((500, 240, 1200, 270), "Kết quả kiểm tra công tác văn thư", 0.9),
]


@pytest.fixture()
def fake_vietocr(fake_engines, monkeypatch):
    seen = {"reads": 0, "dirs": []}

    class Reader:
        def read_lines(self, image):
            seen["reads"] += 1
            seen["image"] = image
            return list(seen.get("lines", VIETOCR_LINES))

    def load(model_dir):
        seen["dirs"].append(model_dir)
        return Reader()

    from server.services import vietocr_reader

    monkeypatch.setattr(vietocr_reader, "load_reader", load)
    monkeypatch.setattr(document_ocr_service, "image_engine", lambda: "vietocr")
    fake_engines["vietocr"] = seen
    return fake_engines


def test_vietocr_reads_the_header_once_and_takes_the_left_column_from_its_lines(fake_vietocr):
    result = document_ocr_service.recognize_document("a.pdf")
    width, height = fake_vietocr["size"]
    scale = round(200 / 72, 3)
    assert fake_vietocr["render"] == [(scale, (0, height * (1 - 0.42), 0, 0))], "một lần vẽ, một lần đọc cả đầu trang"
    assert fake_vietocr["vietocr"]["reads"] == 1
    assert result["method"] == "vietocr"
    fields = result["fields"]
    assert fields["code"] == "706/QĐ-SNV" and fields["codeNumber"] == "706"
    assert fields["organName"] == "SỞ NỘI VỤ"
    assert fields["typeName"] == "Quyết định"
    assert fields["subject"] == "Kết quả kiểm tra công tác văn thư"
    assert fields["issuedDate"] == "06/10/2020", "ảnh không có ngày: lấy ô ngày từ lớp chữ PDF"
    assert result["raw"].splitlines()[0] == "ỦY BAN NHÂN DÂN TỈNH MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"
    assert result["field_confidence"]["code"] == 60, "điểm tin cậy = xác suất ký tự thấp nhất của từ"
    assert result["field_confidence"]["subject"] == 90
    scores = [score for line in VIETOCR_LINES for score in line[5]]
    assert result["page_confidence"] == round(100 * sum(scores) / len(scores))


def test_vietocr_from_image_does_not_borrow_from_the_text_layer(fake_vietocr):
    result = document_ocr_service.recognize_document("a.pdf", from_image=True)
    assert result["method"] == "vietocr"
    assert result["fields"]["issuedDate"] == "", "Gợi ý lại từ ảnh: chỉ kết quả đọc ảnh"
    assert result["fields"]["code"] == "706/QĐ-SNV"


def test_vietocr_image_code_without_number_takes_the_layer_number(fake_vietocr):
    fake_vietocr["vietocr"]["lines"] = [line if "Số" not in line[4] else _line(line[:4], "Số: /QĐ-SNV", 0.9)
                                        for line in VIETOCR_LINES]
    fake_vietocr["layer_text"] = "Số: 706/QĐ-SNV\n"
    result = document_ocr_service.recognize_document("a.pdf")
    assert result["fields"]["code"] == "706/QĐ-SNV"
    assert result["fields"]["organName"] == "SỞ NỘI VỤ", "các ô khác vẫn của ảnh"


def test_vietocr_reading_nothing_keeps_the_text_layer(fake_vietocr):
    fake_vietocr["vietocr"]["lines"] = []
    result = document_ocr_service.recognize_document("a.pdf")
    assert result["method"] == "text_layer"
    assert result["fields"]["code"] == "706/QĐ-SNV"
    assert result["page_confidence"] is None


def test_vietocr_without_text_layer_uses_the_image_only(fake_vietocr):
    fake_vietocr["text_layer"] = False
    result = document_ocr_service.recognize_document("a.pdf")
    assert result["method"] == "vietocr"
    assert result["fields"]["issuedDate"] == ""
    assert result["fields"]["organName"] == "SỞ NỘI VỤ"


def test_image_engine_follows_ocr_engine_and_falls_back_to_tesseract(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("OCR_MODEL_DIR", str(tmp_path))
    assert document_ocr_service.model_dir() == tmp_path
    monkeypatch.setattr(document_ocr_service, "vietocr_available", lambda: True)
    for setting, engine in (("auto", "vietocr"), ("", "vietocr"), ("VietOCR", "vietocr"), ("tesseract", "tesseract"),
                            ("khong_co", "vietocr")):
        monkeypatch.setenv("OCR_ENGINE", setting)
        assert document_ocr_service.image_engine() == engine, setting
    monkeypatch.delenv("OCR_ENGINE")
    assert document_ocr_service.image_engine() == "vietocr", "mặc định auto: có mô hình thì dùng VietOCR"

    monkeypatch.setattr(document_ocr_service, "vietocr_available", lambda: False)
    monkeypatch.setenv("OCR_ENGINE", "vietocr")
    with caplog.at_level("WARNING", logger="server.ocr"):
        assert document_ocr_service.image_engine() == "tesseract"
    assert "thiếu mô hình" in caplog.text


def test_vietocr_available_needs_the_model_files(monkeypatch, tmp_path):
    monkeypatch.setenv("OCR_MODEL_DIR", str(tmp_path))
    assert document_ocr_service.vietocr_available() is False


def test_warm_up_loads_the_models_only_for_vietocr(monkeypatch):
    from server.services import vietocr_reader

    loaded = []
    monkeypatch.setattr(vietocr_reader, "load_reader", lambda directory: loaded.append(directory))
    monkeypatch.setattr(document_ocr_service, "image_engine", lambda: "tesseract")
    assert document_ocr_service.warm_up() is False and loaded == []
    monkeypatch.setattr(document_ocr_service, "image_engine", lambda: "vietocr")
    assert document_ocr_service.warm_up() is True and loaded == [document_ocr_service.model_dir()]


# --- AI1e: trích yếu đọc ở cột trái, tên cơ quan dừng ở "Số"/"Kính gửi" ----------------------
left_subject = document_ocr_service.left_column_subject


def test_left_subject_keeps_capitalised_words_and_numbers_on_the_next_lines():
    left = "BỘ MẪU\nSố: 12/BM\nV/v: Dự toán ngân sách\nquý I/2020 Dự án ABC/01\nKính gửi: Sở Tài chính\n"
    assert left_subject(left) == "Dự toán ngân sách quý I/2020 Dự án ABC/01"
    assert left_subject("V/v thành lập Doanh nghiệp\nTư nhân\n") == "thành lập Doanh nghiệp Tư nhân"
    assert left_subject("BỘ MẪU\nSố 5/BM\n") == ""


@pytest.mark.parametrize("line", ["V/v Phụ cấp đi học", "V.v Phụ cấp đi học", "V.V: Phụ cấp đi học",
                                  "Vv Phụ cấp đi học", "v/v Phụ cấp đi học", "V/vPhụ cấp đi học"])
def test_left_subject_accepts_the_old_ways_of_writing_v_v(line):
    assert left_subject(f"BỘ MẪU\nSố 5/BM\n{line}\n") == "Phụ cấp đi học"


def test_left_subject_after_a_trich_yeu_label():
    assert left_subject("Số: 1/QT\nTrích yếu: Đề nghị xem xét\nnhân sự khách nhập cảnh\n") == (
        "Đề nghị xem xét nhân sự khách nhập cảnh")
    assert left_subject("Số: 1/QT\nTrích yếu\nV/v cử cán bộ đi\ncông tác nước ngoài\n") == (
        "cử cán bộ đi công tác nước ngoài"), "nhãn đứng riêng, V/v ở dòng sau"
    assert left_subject("Số: 1/QT\nTrích yếu;\nV/V cử cán bộ đi\ncông tác nước ngoài.\n") == (
        "cử cán bộ đi công tác nước ngoài"), "nhãn có dấu chấm phẩy"
    assert left_subject("Số: 1/QT\nTrích yếu:\n\nĐề nghị xem xét\nnhân sự khách\n") == "Đề nghị xem xét nhân sự khách"
    assert left_subject("Số: 1/TTB\nT/y: V.V Nhà khám\nNhà Mổ, dự án Tổng thể\n") == "Nhà khám Nhà Mổ, dự án Tổng thể"


@pytest.mark.parametrize("after", [
    "\nthiết yếu cho quý 1 năm 2020 như sau:",  # dòng trống: khoảng cách lớn trước phần nội dung
    "Kính gửi: Sở Y tế",
    "Kinh gửi: Sở Y tế",  # OCR mất dấu
    "Căn cứ Luật Doanh nghiệp",
    "Hà Nội, ngày 5 tháng 1 năm 2020",
    "Theo đề nghị của Sở Y tế",
])
def test_left_subject_stops_before_what_follows_it(after):
    assert left_subject(f"V/v Tạm cấp thuốc\nDự án ABC/01\n{after}\n") == "Tạm cấp thuốc Dự án ABC/01"


def test_left_subject_is_at_most_four_lines():
    assert left_subject("V/v một\nhai\nba\nbốn\nnăm\n") == "một hai ba bốn"


def test_left_subject_replaces_a_cut_letter_subject_but_not_a_decision_subject():
    header = extract_fields("BỘ MẪU CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 12/BM\n"
                            "V/v Dự toán ngân sách\nquý I/2020 Hà Nội, ngày 2 tháng 1 năm 2020\n")
    assert header["subject"] == "Dự toán ngân sách quý", "đầu trang ghép hai cột nên dừng ở chữ hoa"
    merged = document_ocr_service.merge_left_column(header, "BỘ MẪU\nSố: 12/BM\nV/v Dự toán ngân sách\nquý I/2020\n")
    assert merged["subject"] == "Dự toán ngân sách quý I/2020" and merged["typeName"] == "Công văn"

    decision = dict(header, typeName="Quyết định", subject="Về việc A")
    assert document_ocr_service.merge_left_column(decision, "BỘ MẪU\nV/v khác\n")["subject"] == "Về việc A"
    no_subject = dict(header, typeName="", subject="")
    found = document_ocr_service.merge_left_column(no_subject, "BỘ MẪU\nTrích yếu: Xin gia hạn\n")
    assert (found["typeName"], found["subject"]) == ("Công văn", "Xin gia hạn")


@pytest.mark.parametrize("next_line", ["SỐ 460 KH-BM", "Số:116.BM", "số 13 BM", "S6 1653 /BM",
                                       "KÍNH GỬI: CỤC QUẢN LÝ A", "Kinh gửi: Bộ Nội vụ", "Trích yếu", "V/v Mua sắm"])
def test_organ_name_stops_at_the_code_or_recipient_line(next_line):
    assert extract_fields(f"BỘ MẪU\n{next_line}\nTHỬ NGHIỆM\n")["organName"] == "BỘ MẪU"
    assert document_ocr_service.left_column_organ(f"Bộ Mẫu\n{next_line}\nTHỬ NGHIỆM\n") == "Bộ Mẫu"


def test_organ_name_ignores_body_lines_and_misread_national_title():
    assert extract_fields("viện hành chính Quốc Gia, số 336/HC\nngày 10/10/1996\n")["organName"] == ""
    assert extract_fields("BỘ MẪU CÔNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM\n")["organName"] == "BỘ MẪU"


def test_organ_name_written_in_title_case_is_kept_whole():
    assert extract_fields("Bộ Y Tế Cộng Hoà Xã Hội Chủ Nghĩa Việt Nam\nSố 4/BM\n")["organName"] == "Bộ Y Tế"
    assert extract_fields("SỞ Y TẾ TỈNH MẪU m\nSố 4/BM\n")["organName"] == "SỞ Y TẾ TỈNH MẪU", "từ thường cuối là nhiễu"
    assert extract_fields("SỞ Y TẾ TỈNH MẪU _\nSố 4/BM\n")["organName"] == "SỞ Y TẾ TỈNH MẪU"


def test_vietocr_letter_subject_comes_from_the_left_column_and_stops_at_a_gap(fake_vietocr):
    """Trang 600×800 điểm, tỉ lệ 200/72: cột trái rộng ~767, cao ~622 điểm ảnh của ảnh đầu trang (lát AI1e)."""
    fake_vietocr["vietocr"]["lines"] = [
        _line((10, 10, 300, 40), "BỘ MẪU", 0.99),
        _line((900, 10, 1600, 40), "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", 0.99),
        _line((50, 50, 400, 80), "Số: 12/BM", 0.99),
        _line((50, 90, 500, 120), "V/v Dự toán ngân sách", 0.99),
        _line((50, 118, 400, 148), "quý I/2020", 0.99),
        _line((900, 118, 1500, 148), "Hà Nội, ngày 2 tháng 1 năm 2020", 0.99),
        _line((50, 300, 700, 330), "thiết yếu cho quý 1 như sau:", 0.99),  # phần nội dung, sau khoảng trống lớn
    ]
    fields = document_ocr_service.recognize_document("a.pdf", from_image=True)["fields"]
    assert fields["subject"] == "Dự toán ngân sách quý I/2020"
    assert (fields["typeName"], fields["organName"], fields["issuedDate"]) == ("Công văn", "BỘ MẪU", "02/01/2020")
