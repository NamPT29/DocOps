# Kịch bản bấm giờ: OCR có giảm công nhập liệu không (OB9)

Lý do: nhận xét của giáo viên hướng dẫn: "Chưa có phép đo nào xem OCR có giúp ích hoặc giảm công nhập liệu không".
Phép đo số ký tự (docs/ket-qua-ocr-sohoaocr.md, mục "OCR giảm bao nhiêu công gõ") chỉ cho biết số ký tự phải gõ ít đi.
Kịch bản này đo thời gian và lỗi trên người thật. Nhóm tự làm, chưa có kết quả.

## Chuẩn bị
- Hai bộ hồ sơ thật, cùng loại, cùng số văn bản (ví dụ 2 bộ × 20 văn bản), chưa ai nhập. Gọi là bộ X và bộ Y.
- Hai người nhập (A, B) đã quen biểu mẫu, chưa từng xem hai bộ này.
- Máy chủ đã cài VietOCR (`DOCOPS_VIETOCR_DIR`); dự án để cách đọc mặc định hoặc "Luôn đọc ảnh", ghi lại đã dùng cách nào.
- Đáp án đúng của hai bộ (đã có, hoặc người kiểm lập sau khi xong).

## Cách làm (thiết kế chéo, để người nhanh hay chậm, bộ dễ hay khó không làm lệch kết quả)
| Người | Không OCR | Có OCR |
|---|---|---|
| A | bộ X | bộ Y |
| B | bộ Y | bộ X |

- **Không OCR**: không bấm "Gợi ý thông tin văn bản", không bấm "Gợi ý cả hồ sơ" (OCR chỉ chạy khi bấm nút).
- **Có OCR**: bấm "Gợi ý cả hồ sơ" khi mở bộ, rồi nhập như bình thường; soát lại các ô viền vàng trước khi lưu.
- Mỗi lượt: bấm đồng hồ từ lúc mở PDF đầu tiên tới lúc bấm nộp bộ hồ sơ. Ghi: người, bộ, có/không OCR, số phút.
- Người làm lượt có OCR trước hay sau nên đổi luân phiên (A không OCR trước, B có OCR trước).

## Đo lỗi
Sau khi nộp, một người thứ ba làm Check nhập liệu bình thường. Hệ thống tự đếm số ô người kiểm sửa và tỉ lệ lỗi
của từng bộ hồ sơ. Ghi tỉ lệ lỗi của 4 lượt. Mục đích: xem OCR có làm người nhập bỏ sót lỗi (tin ô điền sẵn) hay không.

## Ghi kết quả
| Người | Bộ | OCR | Số văn bản | Phút | Phút / văn bản | Tỉ lệ lỗi |
|---|---|---|---:|---:|---:|---:|
| A | X | Không | | | | |
| A | Y | Có | | | | |
| B | Y | Không | | | | |
| B | X | Có | | | | |

Kết luận lấy trung bình phút/văn bản của hai lượt có OCR so với hai lượt không OCR. Chỉ có 2 người nên đây là
phép thử nhỏ; báo cáo ghi rõ số người, số văn bản và cách đọc OCR đã dùng.
