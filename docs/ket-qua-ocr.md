# Tích hợp và thực nghiệm OCR tiếng Việt

## Cách thử trong DocOps

1. Cài các gói OCR phía máy chủ bằng `python -m pip install -r requirements-ocr.txt`. Trên máy Linux cài thư viện Tesseract/Leptonica của hệ điều hành nếu cần biên dịch `tesserocr`. DocOps dùng dữ liệu tiếng Việt `vie.traineddata.gz` có sẵn trong repo.
2. Đăng nhập bằng tài khoản nhập liệu, chọn dự án đang được giao rồi mở một PDF trong danh sách. Dự án cần dùng biểu mẫu có các trường thông tin văn bản.
3. Bấm **Gợi ý thông tin văn bản**. Hệ thống thử lấy lớp chữ ở phần đầu trang 1. Nếu không có chữ trong vùng đọc, máy chủ nhận dạng ảnh bằng Tesseract tiếng Việt. Dòng trạng thái cho biết nguồn và số ô đã điền.
4. Nếu lớp chữ thiếu hoặc đọc sai, bấm **Gợi ý lại từ ảnh** để buộc dùng Tesseract. Thao tác này có thể cập nhật ô do chức năng vừa gợi ý cho PDF hiện tại. Ô đã nhập hoặc chỉnh tay được giữ nguyên.
5. Soát ô viền vàng, sửa giá trị rồi bấm **Lưu nháp**. Điều chỉnh và lưu qua biểu mẫu DocOps hiện hành. Nút **Nhận dạng** cho biểu mẫu cấu hình vùng có dòng trạng thái riêng.

Năm nhóm thông tin là cơ quan ban hành, số/ký hiệu, ngày ký, thể loại và trích yếu. Biểu mẫu có thể tách số và ký hiệu thành hai ô. Phần trích yếu hỗ trợ các dòng liên tiếp trước phần căn cứ hoặc nội dung chính. Người nhập cần đối chiếu với tài liệu vì bố cục, chất lượng bản scan và cách trình bày đầu trang thay đổi giữa các PDF.

## Cách lấy số liệu

- Với mỗi nguồn, chọn trang đầu của 12 PDF và kết xuất ảnh PNG ở 200 DPI. Ba hệ nhận cùng bộ ảnh. Các lượt đo được thiết lập dùng CPU một luồng trên cùng máy.
- Ba cấu hình gồm Tesseract 5 với `vie`, PaddleOCR với PP-OCRv5 và bộ nhận dạng Latin, và bộ phát hiện dòng PP-OCRv5 kết hợp bộ nhận dạng VietOCR `vgg_transformer`.
- Văn bản tham chiếu lấy từ lớp chữ PDF, chưa soát tay toàn bộ. CER và WER là tổng số phép thêm, xóa, thay thế ký tự hoặc từ chia cho tổng số ký tự hoặc từ tham chiếu. Bố cục và thứ tự dòng của lớp chữ có thể ảnh hưởng kết quả.
- Thời gian tính từ ảnh đến văn bản, gồm dò dòng khi cấu hình cần bước này. Thời gian kết xuất PDF và chấm điểm nằm ngoài phép đo. p50 là trung vị. p95 trên 12 trang là số đo sơ bộ.

## Kết quả trên dữ liệu công khai

| Hệ OCR | Trang chấm | CER | WER | p50 (s/trang) | p95 (s/trang) |
|---|---:|---:|---:|---:|---:|
| Tesseract 5 + vie | 12 | 12,54% | 19,16% | 1,743 | 2,270 |
| PaddleOCR PP-OCRv5 | 12 | 20,07% | 59,18% | 30,991 | 45,427 |
| PP-OCRv5 Detector + VietOCR | 12 | 13,56% | 18,00% | 65,573 | 91,612 |

Trên mẫu công khai, cả ba hệ trả về văn bản trên 12/12 trang. Tesseract có CER và p50 thấp nhất trên mẫu này. VietOCR có WER thấp nhất. Các chỉ số đo văn bản toàn trang. Số liệu của bộ công ty được lưu trong bản báo cáo nội bộ.

## Kiểm tra trong luồng nhập hồ sơ

Kiểm tra trên Edge với dự án thử nghiệm và PDF scan tổng hợp. Tesseract điền 5 ô đang trống, giữ ô nhập tay, và bản nháp mở lại đúng giá trị đã chỉnh cùng liên kết PDF. Bài kiểm thử trích yếu dùng ví dụ nghị quyết có tiêu đề kéo dài hai dòng. Phép đo độ đúng từng trường trên mẫu hồ sơ có đáp án đã soát vẫn cần thực hiện.
