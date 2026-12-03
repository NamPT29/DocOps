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
