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
```
