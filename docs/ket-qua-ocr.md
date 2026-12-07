# Tích hợp và thực nghiệm OCR tiếng Việt

## Cách thử trong DocOps

1. Cài các gói OCR phía máy chủ bằng `python -m pip install -r requirements-ocr.txt`. Trên máy Linux cài thư viện Tesseract/Leptonica của hệ điều hành nếu cần biên dịch `tesserocr`. Trên Windows 64-bit (Python 3.10–3.15) `tesserocr` có bản dựng sẵn kèm Tesseract 5.5, không cần cài Tesseract riêng. DocOps dùng dữ liệu tiếng Việt `vie.traineddata.gz` có sẵn trong repo.
2. Đăng nhập bằng tài khoản nhập liệu, chọn dự án đang được giao rồi mở một PDF trong danh sách. Dự án cần dùng biểu mẫu có các trường thông tin văn bản.
3. Bấm **Gợi ý thông tin văn bản**. Hệ thống thử lấy lớp chữ ở phần đầu trang 1. Nếu không có chữ trong vùng đọc, máy chủ nhận dạng ảnh bằng Tesseract tiếng Việt. Dòng trạng thái cho biết nguồn và số ô đã điền.
   Muốn quét một lần cho cả hồ sơ: bấm **Gợi ý cả hồ sơ**. Máy chủ đọc lần lượt mọi PDF chưa nhập trong thư mục hồ sơ đang mở (mỗi lần một PDF); PDF đang mở được điền ngay, PDF khác hiện bóng đèn trong danh sách và được điền khi mở. Kết quả lưu trong trình duyệt (tải lại trang không mất), không tự lưu nháp: người nhập vẫn kiểm từng PDF. Bấm lại nút (lúc này ghi **Dừng quét**) để dừng sau PDF đang đọc.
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

## Đo độ đúng theo trường (scripts/ocr_eval.py)

Script đo đúng việc tính năng làm: đọc phần đầu trang 1 rồi so 5 trường với đáp án soát tay.

1. Cài thư viện: `pip install -r requirements-ocr.txt`.
2. Chuẩn bị thư mục PDF và file đáp án `.xlsx` hoặc `.csv` (UTF-8), mỗi dòng một PDF, các cột: `Tệp`, `Tên loại`, `Số ký hiệu`, `Ngày ban hành`, `Cơ quan ban hành`, `Trích yếu`; cột `Nhóm` (tùy chọn) để tách kết quả, ví dụ "scan đẹp", "scan mờ". Ô để trống thì trường đó không tính cho PDF đó.
3. Chạy: `python scripts/ocr_eval.py --pdf-dir <thư mục PDF> --answers <file đáp án> --out <thư mục kết quả>`. Thêm `--from-image` để bỏ qua lớp chữ PDF.
4. Kết quả: `tong_hop.md` (bảng tỉ lệ đúng theo trường, theo nhóm, tỉ lệ văn bản đúng cả 5 trường, thời gian p50/p95) đưa được vào báo cáo; `chi_tiet.csv` có nội dung văn bản, chỉ để xem lỗi.

Dữ liệu thật: để PDF, đáp án và kết quả ở `samples_local/` hoặc ngoài repo (script từ chối ghi kết quả vào chỗ khác trong repo). Không commit `chi_tiet.csv`, không gửi ra ngoài.

Muốn chạy thử khi chưa có dữ liệu thật: `python scripts/make_ocr_samples.py --out <thư mục> --count 30 --seed 1` tạo 30 PDF văn bản hành chính giả lập (ảnh A4 200 DPI, ba mức: sạch, nhiễu, nghiêng) kèm `dap_an.csv`.

### Kết quả chạy thử trên 30 văn bản GIẢ LẬP (03/12/2026)

Đây không phải bản scan thật; dùng để kiểm script và tìm lỗi của bộ tách trường. Tesseract 5 + `vie` qua tesserocr, 1 tiến trình, CPU.

| Trường | Đúng | Sai | Bỏ trống | Tỉ lệ đúng |
|---|---:|---:|---:|---:|
| Tên loại | 29 | 0 | 1 | 96,7% |
| Số, ký hiệu | 18 | 2 | 10 | 60,0% |
| Ngày ban hành | 30 | 0 | 0 | 100,0% |
| Cơ quan ban hành | 12 | 18 | 0 | 40,0% |
| Trích yếu | 20 | 9 | 1 | 66,7% |

Văn bản đúng cả 5 trường: 8/30 (26,7%). Thời gian: p50 0,53 s, p95 0,67 s mỗi văn bản.

Lỗi chủ yếu do bộ tách trường, không do chất lượng ảnh (nhóm "sạch" sai số ký hiệu nhiều nhất). Ba lỗi dưới đây đã sửa ở lát OCR3 (xem mục sau):
- Cơ quan hai dòng (cơ quan chủ quản ở trên, cơ quan ban hành ở dưới, ví dụ "ỦY BAN NHÂN DÂN TỈNH MẪU" / "SỞ NỘI VỤ"): lấy nhầm dòng chủ quản.
- Số ký hiệu: chỉ nhận khi dòng bắt đầu bằng "Số"; một ký tự nhiễu đứng trước (ví dụ "¡ Số: 1260/TTr-UBND") là bỏ trống. Ảnh nhiễu còn đọc sai dấu "/".
- Công văn có trích yếu "V/v ..." xuống dòng: chỉ lấy dòng đầu.

### Sau khi sửa bộ tách trường (lát OCR3, cùng 30 văn bản giả lập, cùng seed)

| Trường | Trước | Sau |
|---|---:|---:|
| Tên loại | 96,7% | 100,0% |
| Số, ký hiệu | 60,0% | 63,3% |
| Ngày ban hành | 100,0% | 100,0% |
| Cơ quan ban hành | 40,0% | 93,3% |
| Trích yếu | 66,7% | 80,0% |
| Đúng cả 5 trường | 26,7% (8/30) | 43,3% (13/30) |

Đã sửa: cơ quan ban hành lấy khối tên cơ quan cuối cùng trên dòng số ký hiệu (bỏ dòng chủ quản, nối tên dài xuống dòng, dừng ở tên loại nếu mất dòng số); "Số:" tìm được dù có ký tự nhiễu đứng trước, chỉ nhận chữ S hoa (không lấy "số 30/2020/NĐ-CP" ở phần căn cứ), ký hiệu nhiều đoạn (12/2020/TT-BNV); trích yếu công văn lấy cả phần xuống dòng, bỏ địa danh cột phải ghép cùng dòng.

Còn lại: 9/30 văn bản Tesseract đọc sai chính dòng "Số:" (ví dụ "GÓ: 1086/KK17R1Ỹ", "S TAT/PO-SRY"), bộ tách trường không đoán thay được; trích yếu sai do OCR đọc sai chữ (ví dụ "chinh lý", "hồ ... óa"). Hướng cải thiện tiếp: nhận dạng riêng cột trái đầu trang ở độ phân giải cao hơn.

### Đọc riêng cột trái đầu trang (lát OCR4, pipeline docops-vie-header-v2)

Sau khi đọc 42% đầu trang, máy chủ đọc thêm riêng cột trái (rộng 46%, cao 28% trang, cùng độ phân giải 200 DPI) — vùng có tên cơ quan, "Số: ..." và "V/v ...". Số ký hiệu lấy từ cột trái (không còn bị ghép với địa danh, ngày tháng ở cột phải); tên cơ quan vẫn lấy từ cả đầu trang, cột trái chỉ dùng khi đầu trang không đọc ra. PDF có lớp chữ cũng đọc riêng vùng cột trái bằng lớp chữ.

Chọn cấu hình trên bộ giả lập seed 1 (số ký hiệu đúng trên 30): 200 DPI 29, 300 DPI 25, 400 DPI 20, chia khối một khối (PSM 6) 22, làm rõ ảnh bằng ngưỡng 21; vùng rộng 42–50% và cao 22–34% đều 29/30 (tên cơ quan thì nhạy với độ rộng, nên không lấy từ cột trái).

| Trường | seed 1: trước | seed 1: sau | seed 2 (bộ mới): trước | seed 2: sau |
|---|---:|---:|---:|---:|
| Tên loại | 100,0% | 100,0% | 100,0% | 100,0% |
| Số, ký hiệu | 63,3% | 100,0% | 66,7% | 100,0% |
| Ngày ban hành | 100,0% | 100,0% | 96,7% | 96,7% |
| Cơ quan ban hành | 93,3% | 93,3% | 100,0% | 100,0% |
| Trích yếu | 80,0% | 80,0% | 83,3% | 83,3% |
| Đúng cả 5 trường | 13/30 | 23/30 | 16/30 | 25/30 |

Thời gian tăng khoảng 0,08 s mỗi văn bản (p50 0,51 s → 0,59 s). Lưu ý: bộ giả lập do script vẽ theo bố cục thể thức chuẩn, nên vùng cắt cột trái cần kiểm lại trên bản scan thật (lề, khổ giấy, văn bản khối Đảng có bố cục khác).

### Văn bản kiểu cũ và lớp chữ kém (lát OCR5, pipeline docops-vie-header-v3)

Tài liệu lưu trữ thật phần lớn là văn bản trước 2000: đánh máy, giấy ố, thể thức cũ. Bộ giả lập kiểu cũ tạo bằng:

```
python scripts/make_ocr_samples.py --out <thư mục ngoài repo> --kieu cu --seed 1
python scripts/ocr_eval.py --pdf-dir <thư mục>/pdf --answers <thư mục>/dap_an.csv --out <thư mục kết quả> --from-image
```

(cần font đơn cách có tiếng Việt: cour.ttf trên Windows, FreeMono/LiberationMono/DejaVuSansMono trên Linux, hoặc chỉ định --typewriter-font). Mỗi bộ 30 văn bản, đọc từ ảnh; seed 1 dùng để chỉnh bộ tách trường, seed 2 chỉ dùng để kiểm chéo.

| Trường (số văn bản đúng/30) | cũ seed 1: trước | sau | cũ seed 2: trước | sau | mới seed 1: trước | sau | mới seed 2: trước | sau |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Tên loại | 18 | 29 | 20 | 30 | 30 | 30 | 30 | 30 |
| Số, ký hiệu | 6 | 30 | 10 | 30 | 30 | 30 | 30 | 30 |
| Ngày ban hành | 29 | 30 | 28 | 28 | 30 | 30 | 29 | 29 |
| Cơ quan ban hành | 1 | 26 | 0 | 26 | 28 | 28 | 30 | 30 |
| Trích yếu | 12 | 27 | 3 | 24 | 24 | 25 | 25 | 27 |
| Đúng cả 5 trường | 0 | 23 | 0 | 19 | 23 | 24 | 25 | 27 |

Đã sửa: cột trái không ra số ký hiệu thì đọc lại như một khối chữ (chế độ tự động hay bỏ mất dòng "Số:" khi giấy ố; lượt đọc thêm chỉ chạy khi cần); nhận quốc hiệu "CỘNG HOÀ", "số:" chữ thường đầu dòng, chữ "tháng" bị đọc sai, tiêu đề "QUYẾT ĐỊNH CỦA BỘ TRƯỞNG"; trích yếu bỏ phần "Địa danh, ngày ... năm ..." bị ghép vào, dừng ở dòng mở đầu nội dung, nối năm đứng riêng dòng; tên cơ quan bỏ ký tự nhiễu và dòng rác. PDF có lớp chữ (do máy scan tự OCR) mà lớp chữ chỉ cho dưới 3 trường thì máy chủ đọc thêm ảnh và giữ kết quả nhiều trường hơn.

Còn sai: Tesseract đọc sai chữ ("BỘ THỦ NGHIỆM", "ỦIYẾT ĐỊNH"), bộ tách trường không đoán thay được. Đây là số đo trên mẫu giả lập do script vẽ; cần đo lại trên bản scan thật có đáp án (để trong samples_local/, không commit). Chữ viết tay và con dấu đè chữ chưa xử lý.

