# Kết quả đo OCR trên dữ liệu thật dự án SoHoaOCR (09/12/2026)

Lát OB1–OB3. Báo cáo chỉ ghi số tổng hợp; không chép nội dung văn bản. PDF, đáp án và kết quả chi tiết
(`chi_tiet.csv`) chỉ nằm ở `samples_local/ocr_sohoaocr/` trên máy đo, ngoài Git.

## Bộ dữ liệu và cách đo

- 112 PDF thư mục 001/0001 của dự án SoHoaOCR: 111 văn bản + 1 file bìa (bỏ khỏi phép đo). 297 trang, mỗi PDF 1–50 trang;
  OCR gợi ý chỉ đọc trang 1, nên thời gian mỗi văn bản cũng là thời gian mỗi trang.
- Cả 111 PDF có sẵn lớp chữ ở trang 1 (do máy scan tự OCR).
- Đáp án: bản nhập tay mới nhất của mỗi PDF, lấy từ file "Xuất Excel" của dự án (sheet Văn bản; đã bỏ file bìa).
  Số ký hiệu = "Số của văn bản" + "Ký hiệu của văn bản" (ký hiệu luôn bắt đầu bằng "/"); ngày dạng d/m/yyyy,
  ocr_eval.py đưa về dd/mm/yyyy trước khi so.
- Chấm điểm: `scripts/ocr_eval.py` (không phân biệt hoa thường, bỏ khoảng trắng thừa và dấu câu ở hai đầu; số ký hiệu
  bỏ mọi khoảng trắng). Mọi bộ đọc dùng CÙNG đáp án, CÙNG cách chấm và CÙNG code trích 5 trường của server
  (`document_ocr_service`): `--engine` chỉ thay bước đọc ảnh vùng đầu trang và cột trái (cùng vùng cắt, cùng độ phân giải).
- Máy đo: Intel Xeon @ 2.30 GHz, 4 luồng logic, chỉ CPU (không GPU), mỗi lượt đo chạy riêng (không chạy song song).

## Bảng so sánh

Tỉ lệ đúng từng trường (111 mẫu mỗi trường), tỉ lệ văn bản đúng cả 5 trường, thời gian mỗi trang.

| Bộ đọc | Cách đọc | Tên loại | Số, ký hiệu | Ngày ban hành | Cơ quan ban hành | Trích yếu | Đúng cả 5 trường | p50 (s) | p95 (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Tesseract (sản phẩm) | mặc định: lớp chữ PDF trước | 99,1% | 1,8% | 2,7% | 55,9% | 70,3% | 0/111 (0,0%) | 0,004 | 1,38 |
| Tesseract (sản phẩm) | --from-image | 99,1% | 4,5% | 1,8% | 84,7% | 83,8% | 0/111 (0,0%) | 1,15 | 1,58 |
| Tesseract | --image-only | 99,1% | 4,5% | 1,8% | 85,6% | 82,0% | 0/111 (0,0%) | 1,12 | 1,47 |
| PaddleOCR PP-OCRv5 | --image-only | 0,9% | 0,0% | 23,4% | 0,0% | 0,0% | 0/111 (0,0%) | 7,71 | 8,91 |
| PP-OCRv5 det + VietOCR | --image-only | **100,0%** | **46,0%** | **53,1%** | **95,5%** | 73,9% | **24/111 (21,6%)** | 9,52 | 13,23 |

CER trung bình (số ký tự cần sửa / số ký tự đáp án; trường bỏ trống tính 100%):

| Bộ đọc | Cách đọc | Tên loại | Số, ký hiệu | Ngày ban hành | Cơ quan ban hành | Trích yếu |
|---|---|---:|---:|---:|---:|---:|
| Tesseract | mặc định | 0,7% | 28,8% | 92,9% | 16,0% | 6,9% |
| Tesseract | --from-image | 0,9% | 27,2% | 90,2% | 10,6% | 5,3% |
| Tesseract | --image-only | 0,9% | 26,4% | 90,2% | 10,1% | 7,1% |
| PaddleOCR PP-OCRv5 | --image-only | 97,3% | 95,1% | 69,8% | 100,0% | 95,6% |
| PP-OCRv5 det + VietOCR | --image-only | 0,0% | 15,9% | 40,5% | 5,0% | 2,8% |

Ghi chú về cách đọc:
- Mặc định: lớp chữ PDF trước; lớp chữ cho ít hơn 3 trường mới đọc ảnh (64 PDF dùng lớp chữ, 47 PDF đọc ảnh).
- --from-image: luôn đọc ảnh, nhưng server vẫn giữ lớp chữ nếu lớp chữ "yếu" mà ảnh đọc được ít trường hơn
  (Tesseract: 3 PDF giữ lớp chữ). Với PP-OCRv5, 49/111 PDF quay về lớp chữ, nên lượt --from-image không so sánh
  riêng bộ đọc ảnh được; vì vậy thêm --image-only (luôn lấy kết quả đọc ảnh) và so các bộ đọc bằng cách này.
- Lượt PP-OCRv5 --from-image (đo trước khi máy đo khởi động lại, CPU Xeon @ 2.10 GHz): Tên loại 45,1%, Số ký hiệu 0,0%,
  Ngày 15,3%, Cơ quan 0,0%, Trích yếu 12,6%, đúng cả 5 trường 0/111, p50 7,49 s, p95 8,50 s.

## Bộ đọc kết hợp Tesseract + VietOCR (OB4–OB5, đo 10/12/2026)

Đã tích hợp vào server (`document_ocr_service`, bật khi đặt `DOCOPS_VIETOCR_DIR`). Tesseract đọc đầu trang và cột
trái như cũ; dòng có chữ in sẵn "Số:" và dòng "ngày … tháng … năm" được cắt theo khung dòng Tesseract và cho VietOCR
(cùng bản ONNX ở mục dưới, SHA-256 trùng) đọc lại, rồi thay đúng dòng đó. Các dòng khác giữ chữ Tesseract. Cùng 111 văn
bản, cùng đáp án (dựng lại 10/12/2026 từ file "Xuất Excel" người dùng gửi, cùng cách ghép như OB1), cùng cách chấm.
Máy đo: Intel Xeon @ 2.30 GHz, 4 luồng logic, 15 GB RAM, chỉ CPU. Lượt Tesseract --image-only đo lại cùng ngày ra đúng số
OB1 (99,1 / 4,5 / 1,8 / 85,6 / 82,0%).

| Bộ đọc | Cách đọc | Tên loại | Số, ký hiệu | Ngày ban hành | Cơ quan ban hành | Trích yếu | Đúng cả 5 trường | p50 (s) | p95 (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Tesseract | --image-only (luôn đọc ảnh) | 99,1% | 4,5% | 1,8% | 85,6% | 82,0% | 0/111 (0,0%) | 1,22 | 1,67 |
| **Kết hợp** | --image-only (luôn đọc ảnh) | 99,1% | **35,1%** | **54,9%** | 85,6% | 82,0% | **19/111 (17,1%)** | 1,70 | 2,19 |
| Kết hợp | --from-image (nút "đọc lại từ ảnh") | 99,1% | 35,1% | 54,9% | 85,6% | 82,9% | 19/111 (17,1%) | 1,63 | 2,01 |
| Kết hợp | mặc định (ưu tiên lớp chữ PDF) | 99,1% | 17,1% | 26,1% | 56,8% | 69,4% | 11/111 (9,9%) | 0,004 | 1,94 |

- Thời gian kết hợp --image-only qua 3 lượt đo cùng ngày: p50 1,61 / 1,70 / 1,73 s; p95 1,98 / 2,19 / 2,31 s.
- Mốc tìm thấy (--image-only): dòng ngày 110/111 văn bản, dòng "Số:" 74/111. Số, ký hiệu đúng 38/74 khi có mốc,
  1/37 khi không có mốc (giữ chữ Tesseract). Trong các lần sai số ký hiệu có 58 lần ký hiệu đúng mà số sai.
- Mặc định (ưu tiên lớp chữ): 62/111 PDF dùng lớp chữ máy scan, 49 PDF đọc ảnh; vì vậy kém hơn luôn đọc ảnh.
  Admin chọn cách đọc cho từng dự án (Cài đặt dự án, "Cách đọc OCR gợi ý", lát OB5).

Tài nguyên (đo bằng /usr/bin/time trên cả lượt 111 PDF, gồm cả khởi động Python và nạp mô hình; lượt đo riêng nên
p50 hơi khác bảng trên; 4 tiến trình: mỗi tiến trình một phần tư bộ PDF, chạy cùng lúc; cột 50.000 file nhân lên từ
p50 hoặc từ tốc độ đo):

| Cách chạy | Thời gian 111 PDF | Giây CPU mỗi trang | RAM đỉnh | Tốc độ | Nhân lên 50.000 file |
|---|---:|---:|---:|---:|---:|
| Tesseract, 1 tiến trình | 147 s | 1,32 | 162 MB | p50 1,29 s/trang | ~18 giờ |
| Tesseract, 4 tiến trình song song | 34,0 s | 1,19 | 160–183 MB mỗi tiến trình (~665 MB cả 4) | 3,26 trang/s | ~4,3 giờ |
| Kết hợp, 1 tiến trình (dùng ~1,8 nhân) | 197 s | 3,22 | 378 MB | p50 1,73 s/trang | ~24 giờ |
| Kết hợp, 4 tiến trình song song | 110,5 s | 3,94 | 376–387 MB mỗi tiến trình (~1,5 GB cả 4) | 1,00 trang/s | ~14 giờ |

So sánh với PP-OCRv5 det + VietOCR (bảng trên, đo 09/12/2026): kết hợp đọc ngày tốt hơn (54,9% so với 53,1%), trích yếu
tốt hơn (82,0% so với 73,9%), số ký hiệu kém hơn (35,1% so với 46,0%), đúng cả 5 trường 19/111 so với 24/111; nhanh hơn
khoảng 5,6 lần (p50 1,70 s so với 9,52 s) và không cần cài PaddlePaddle. Số CPU/RAM của PP-OCRv5 + VietOCR (40,45 giây CPU
mỗi trang, 2.272 MB) do người dùng đo trên máy Xeon 2,10 GHz, khác máy đo ở đây.

## Người ký (OB8, đo 10/12/2026)

Đáp án: file Excel xuất từ dự án (sheet "Văn bản", cột "Người ký"; 111/111 văn bản có người ký, chỉ ghi họ tên).
Đọc khối chữ ký bằng Tesseract: bên phải 55% trang; trang 1 chỉ 55% phía dưới, trang 2–3 cả chiều cao; PSM 6 rồi PSM 11;
lấy họ tên ở dòng cuối sau dòng chức vụ in hoa. Khớp tên: so với tên đã nhập ở các file trước trong dự án
(mỗi chữ khác tối đa 1 ký tự khi bỏ dấu, ít nhất 2 chữ cuối trùng; hai người khớp như nhau thì không đoán; lấy cách
viết nhập nhiều nhất); không khớp thì chỉ điền khi đủ 3 chữ. "Đúng bỏ dấu": trùng khi bỏ dấu (đáp án tự có 8 chỗ
viết khác dấu: "Trinh Đình Cần" 4, "Trần Chi Liêm" 4).

| Cách đọc | Không khớp tên: đúng / đúng bỏ dấu | Có khớp tên: đúng / đúng bỏ dấu | Điền sai | Để trống | Thời gian thêm p50 / p95 |
|---|---:|---:|---:|---:|---:|
| Luôn đọc ảnh (`--from-image`) | 47 / 69 | **90 / 98** (81,1% / 88,3%) | 2 | 11 | 0,82 / 2,91 s |
| Ưu tiên lớp chữ PDF (mặc định) | 56 / 61 | **89 / 97** (80,2% / 87,4%) | 1 | 13 | 0,00 / 2,12 s |

Điền sai: 0000006.pdf: OCR đọc "Lê Ngọc Trọng", đáp án "Trịnh Đình Cần"; đã xem ảnh: văn bản ký "Lê Ngọc Trọng",
đáp án nhập nhầm. 0000001.pdf (chỉ khi đọc ảnh): file đầu tiên, dự án chưa có tên nào để khớp, OCR ra "Prịnh Đình Cân".
Để trống: chữ ký, con dấu đè lên tên hoặc tên nằm ở trang sau trang 3.

Lệnh (Xeon 2,30 GHz, 1 luồng; thời gian chỉ tính phần đọc người ký):

    python scripts/ocr_signer_eval.py samples_local/ocr_sohoaocr/pdf samples_local/ocr_sohoaocr/nguoi_ky/dap_an_xuat_du_an.xlsx --from-image
    python scripts/ocr_signer_eval.py samples_local/ocr_sohoaocr/pdf samples_local/ocr_sohoaocr/nguoi_ky/dap_an_xuat_du_an.xlsx

## OCR giảm bao nhiêu công gõ (OB9, tính 14/12/2026)

Tính lại từ kết quả đo ở trên (không chạy lại OCR), 6 ô OCR điền: 5 trường đầu trang và Người ký.
Mỗi ô: không có OCR thì gõ toàn bộ đáp án; có OCR thì ô đúng không gõ, ô trống gõ toàn bộ, ô sai sửa bằng số phép
thêm/xóa/thay ký tự (Levenshtein), không quá gõ lại từ đầu. So trên chuỗi đã chuẩn hóa như phần trên (không phân biệt
hoa thường). Đây là **số ký tự phải gõ**, không phải thời gian: chưa tính thời gian đọc PDF và soát ô OCR điền sẵn;
thời gian thật cần bấm giờ (kịch bản: docs/plans/2026-12-14-do-cong-nhap-ocr.md).

Luôn đọc ảnh (`--from-image`):

| Trường | Số ô | Ô đúng (không gõ) | Ô phải sửa | Ô trống (gõ hết) | Ký tự gõ khi không có OCR | Ký tự gõ khi có OCR | Giảm |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tên loại | 111 | 110 | 0 | 1 | 1110 | 10 | 99,1% |
| Số, ký hiệu | 111 | 39 | 69 | 3 | 1011 | 185 | 81,7% |
| Ngày ban hành | 111 | 61 | 6 | 44 | 1110 | 446 | 59,8% |
| Cơ quan ban hành | 111 | 95 | 11 | 5 | 776 | 63 | 91,9% |
| Trích yếu | 111 | 92 | 13 | 6 | 9473 | 548 | 94,2% |
| Người ký | 111 | 90 | 10 | 11 | 1612 | 190 | 88,2% |
| **Tổng** | 666 | 487 | 109 | 70 | 15092 | 1442 | **90,4%** |

Ưu tiên lớp chữ PDF (mặc định): tổng 666 ô, 387 đúng, 170 phải sửa, 109 trống; 15092 → 1986 ký tự, **giảm 86,8%**
(ngày ban hành chỉ giảm 28,2% vì lớp chữ PDF thường thiếu ngày viết tay).

Bình quân một văn bản: 136 ký tự phải gõ ở 6 ô này khi không có OCR, còn 13 ký tự (luôn đọc ảnh) hoặc 18 ký tự (mặc định).
Trích yếu chiếm 63% số ký tự nên quyết định phần lớn mức giảm; số ký hiệu dù chỉ đúng 35% vẫn giảm 82% ký tự vì
ô sai thường chỉ lệch vài ký tự. Hạn chế: chỉ tính 6 ô OCR điền, không tính các trường khác của biểu mẫu;
chưa đo người nhập có bỏ sót lỗi OCR hay không.

Lệnh:

    python scripts/ocr_effort_eval.py samples_local/ocr_sohoaocr/kq_server_hyb_from_image/chi_tiet.csv --signer samples_local/ocr_sohoaocr/nguoi_ky/kq--from-image.json
    python scripts/ocr_effort_eval.py samples_local/ocr_sohoaocr/kq_server_hyb_mac_dinh/chi_tiet.csv --signer samples_local/ocr_sohoaocr/nguoi_ky/kq_mac_dinh.json

## Mô hình đã đo

- Tesseract 5, ngôn ngữ vie (bản đang đóng gói trong sản phẩm, `frontend/vendor/tesseract/lang/vie.traineddata.gz`).
- PaddleOCR 3.8.0 + paddlepaddle 3.2.2 (CPU): `PP-OCRv5_server_det` + `latin_PP-OCRv5_mobile_rec` (PaddleOCR chọn mô hình
  này cho `lang="vi"`, `ocr_version="PP-OCRv5"`). paddlepaddle 3.3.1 lỗi oneDNN trên CPU nên dùng 3.2.2.
- PP-OCRv5 det + VietOCR: phát hiện dòng `PP-OCRv5_server_det`, nhận dạng từng dòng VietOCR vgg_transformer.
  Bản .pth chính thức (vocr.vn) không tải được khi đo (chứng chỉ HTTPS hết hạn, bản Google Drive cũ của tác giả đã xóa);
  người dùng chọn bản ONNX KHÔNG chính thức `vemines/vietocr-onnx` trên Hugging Face, giải mã tham lam như `translate()`
  của VietOCR. SHA-256: vgg_encoder.onnx `37528399…d5a185`, vgg_encoder.onnx.data `395df00d…7c84b9e`,
  vgg_decoder.onnx `a77eb696…c3aaa9`, vocab.json `b4ec9437…bd163d`. Chưa kiểm được bản ONNX có trùng bản gốc hay không.
- Surya OCR 2.5 (người dùng chọn làm mô hình thứ ba): CHƯA ĐO. Trên CPU Surya chạy qua `llama-server` của llama.cpp;
  máy đo không tải được bản dựng sẵn (trang tải của GitHub bị chặn) và lệnh dựng llama.cpp từ mã nguồn bị từ chối quyền
  trong phiên đo. Code `--engine surya` đã có nhưng chưa chạy thử trên máy thật.

## Trường nào hay sai và vì sao

Các nhận xét dưới đây dựa trên đếm kiểu lỗi trong `chi_tiet.csv` (đã đo); nguyên nhân "chữ viết tay" là suy ra từ kiểu
lỗi, chưa đối chiếu từng trang.

- **Tên loại**: gần như luôn đúng với Tesseract và VietOCR (tiêu đề in hoa, chữ to).
- **Số, ký hiệu**: Tesseract đọc đúng ký hiệu in sẵn nhưng phần số gần như không đọc được: trong 106 lần sai (--image-only)
  có 66 lần số để trống mà ký hiệu đúng, 27 lần số sai mà ký hiệu đúng. Kiểu lỗi này giống số viết tay/đóng dấu chèn
  vào dòng "Số: …/QĐ-…" in sẵn; server để trống số khi đọc ra ký tự rác (quy tắc lát OCR6). VietOCR đọc được số trong
  khoảng một nửa số văn bản; còn 26 lần số trống, 14 lần số sai, 9 lần số đúng mà ký hiệu sai.
- **Ngày ban hành**: Tesseract bỏ trống 97/111 (không tìm thấy mẫu "ngày … tháng … năm …"), cùng kiểu với phần số viết
  tay chèn vào dòng in sẵn. VietOCR đọc được 59/111; lỗi còn lại chủ yếu bỏ trống (43); 9 lần sai, trong đó 4 lần chỉ sai ngày.
- **Cơ quan ban hành**: Tesseract hay dính chữ ("YTẾ") hoặc đọc dấu sai (Ê thay Ế); VietOCR sai 5/111, 4 lần lệch đúng 1 ký tự.
  Đáp án nhập tay cũng có 4/111 ô ghi khác dạng chung của cả bộ (lệch 1 ký tự, cùng kiểu lỗi như OCR), nên tỉ lệ đúng
  thật của các bộ đọc có thể cao hơn bảng một chút.
- **Trích yếu**: CER thấp (VietOCR 2,8%, Tesseract 7,1%) nhưng so khớp phải đúng nguyên văn; phần lớn lần sai chỉ lệch
  ≤ 3 ký tự (VietOCR 23/27, Tesseract 10/13), thường là dấu thanh hoặc dấu câu.
- **PaddleOCR PP-OCRv5 riêng**: mô hình nhận dạng `latin_PP-OCRv5_mobile_rec` thiếu 45/67 chữ thường tiếng Việt có dấu
  trong bộ ký tự (đã kiểm `inference.yml`), nên làm rơi các chữ như "ộ", "ế", "ư" có dấu; mọi trường chữ đều hỏng.
  Chỉ ngày (toàn số) đọc được một phần. Bộ phát hiện dòng của PP-OCRv5 thì tốt (dùng lại trong cặp với VietOCR).
- **Lớp chữ PDF do máy scan tạo**: kém hơn đọc ảnh bằng Tesseract ở cơ quan ban hành (55,9% so với 85,6%) và trích yếu
  (70,3% so với 82,0%).

## Khuyến nghị

Đã thực hiện (10/12/2026): hệ thống dùng bộ đọc kết hợp Tesseract + VietOCR (mục "Bộ đọc kết hợp" ở trên) thay vì
PP-OCRv5 det + VietOCR, vì nhanh hơn khoảng 6 lần (p50 1,63 s so với 9,52 s mỗi trang) mà đúng cả 5 trường 19/111 so với
24/111; Admin chọn cách đọc theo dự án; gợi ý thêm Người ký (mục "Người ký"). Các khuyến nghị dưới đây viết ngày 09/12/2026.

1. Bộ đọc ảnh nên dùng cho loại văn bản này: **PP-OCRv5 det + VietOCR** (đúng cả 5 trường 21,6% so với 0% của Tesseract;
   số ký hiệu 46% so với 4,5%; ngày 53% so với 1,8%; cơ quan 95,5%). Đổi lại chậm hơn khoảng 8 lần trên CPU
   (p50 9,5 s/trang so với 1,1 s). Giải mã VietOCR hiện chạy từng dòng một, chưa gom lô; còn chỗ tăng tốc.
   Trước khi đưa vào sản phẩm cần bản trọng số VietOCR có nguồn rõ ràng (bản chính thức hoặc tự xuất ONNX từ bản gốc)
   và đo lại.
2. Không dùng PaddleOCR PP-OCRv5 nhận dạng latin cho tiếng Việt.
3. Nếu giữ Tesseract: bỏ ưu tiên lớp chữ PDF của máy scan (đọc ảnh tốt hơn ở cơ quan, trích yếu), nhưng số và ngày
   vẫn gần như luôn phải nhập tay.
4. Chưa có kết quả Surya: cần cho phép dựng llama.cpp (hoặc máy có sẵn `llama-server`) rồi chạy
   `scripts/ocr_eval.py --engine surya --image-only`.

## Lệnh đã chạy

```
python scripts/ocr_eval.py --pdf-dir samples_local/ocr_sohoaocr/pdf --answers samples_local/ocr_sohoaocr/dap_an.xlsx --out samples_local/ocr_sohoaocr/ket_qua_tesseract
python scripts/ocr_eval.py ... --out samples_local/ocr_sohoaocr/ket_qua_tesseract_image --from-image
python scripts/ocr_eval.py ... --out samples_local/ocr_sohoaocr/ket_qua_tesseract_image_only --image-only
PADDLE_PDX_MODEL_SOURCE=bos .venv-bench/bin/python scripts/ocr_eval.py ... --out .../ket_qua_paddle_image_only --image-only --engine paddle
PADDLE_PDX_MODEL_SOURCE=bos .venv-bench/bin/python scripts/ocr_eval.py ... --out .../ket_qua_paddle_vietocr --image-only --engine paddle_vietocr --vietocr-onnx <thư mục vietocr-onnx>
python scripts/ocr_eval.py ... --out .../kq_server_hyb_image_only --image-only --engine tesseract_vietocr --vietocr-onnx samples_local/vietocr-onnx
python scripts/ocr_eval.py ... --out .../kq_server_hyb_from_image --from-image --engine tesseract_vietocr --vietocr-onnx samples_local/vietocr-onnx
python scripts/ocr_eval.py ... --out .../kq_server_hyb_mac_dinh --engine tesseract_vietocr --vietocr-onnx samples_local/vietocr-onnx
```
