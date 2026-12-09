# OCR học sâu gợi ý thông tin văn bản (lát AI1, 09/12/2026)

Tài liệu cho phần "tích hợp AI" của đồ án: bộ đọc ảnh học sâu (dò dòng PP-OCRv5 + nhận dạng VietOCR) đưa vào máy chủ
DocOps, thay Tesseract khi máy chủ đã tải mô hình. Số đo trên dữ liệu thật lấy từ `docs/ket-qua-ocr-sohoaocr.md` (lát OB1–OB3);
mục 3.2 đo trên văn bản GIẢ LẬP; mục 3.4–3.6 đo trên công văn thật ở máy nội bộ (tài liệu chỉ ghi số tổng hợp).
Số để chép vào báo cáo tổng: mục 3.6.

## 1. Bài toán

Người nhập liệu mở PDF một văn bản hành chính và phải gõ 5 trường metadata (Thông tư 02/2019/TT-BNV, khối Nhà nước):
tên loại, số và ký hiệu, ngày ban hành, cơ quan ban hành, trích yếu. Năm trường này nằm ở phần đầu trang 1 theo thể thức
văn bản hành chính (Nghị định 30/2020/NĐ-CP): cơ quan và "Số: …" ở cột trái, quốc hiệu và "…, ngày … tháng … năm …" ở cột
phải, tên loại và trích yếu ở giữa. Chức năng "Gợi ý thông tin văn bản" đọc phần đầu trang 1, điền sẵn các ô (viền vàng)
để người nhập kiểm và sửa; không tự lưu.

## 2. Kiến trúc

```
PDF trang 1 ──► lớp chữ PDF (nếu có) ──────────────────────────────┐
     │                                                             ▼
     └─► ảnh 42% đầu trang, 200 DPI ──► [1] Dò dòng chữ ──► [2] Nhận dạng từng dòng ──► ghép dòng ──► [3] Trích 5 trường
                                         PP-OCRv5_server_det    VietOCR vgg_transformer     (trái→phải,     (quy tắc thể thức
                                         (mạng DB, ONNX)        (CNN + Transformer, ONNX)   trên→dưới)       NĐ 30/2020)
```

| Bước | Mô hình / cách làm | Ghi chú |
|---|---|---|
| [1] Dò dòng (text detection) | PP-OCRv5_server_det của PaddleOCR, mạng DB (Differentiable Binarization): ra bản đồ xác suất "điểm ảnh thuộc chữ" | Ảnh thu về cạnh dài ≤ 960 điểm ảnh, bội số 32; chuẩn hóa BGR theo ImageNet. Hậu xử lý DB tự viết bằng OpenCV: ngưỡng 0,3 → đường bao → hình chữ nhật xoay nhỏ nhất → bỏ vùng có xác suất trung bình < 0,6 → nới cạnh d = diện tích × 1,5 / chu vi |
| [2] Nhận dạng dòng (text recognition) | VietOCR `vgg_transformer`: CNN VGG19 trích đặc trưng ảnh dòng, Transformer giải mã ra chuỗi ký tự; bảng 229 ký tự tiếng Việt có dấu | Ảnh dòng cắt từ ảnh gốc, thu về cao 32 điểm ảnh; giải mã tham lam (greedy) từng ký tự; xác suất softmax của ký tự làm điểm tin cậy |
| [3] Trích trường | Quy tắc (regex) theo thể thức: dòng "Số:", "ngày … tháng … năm …", khối tên cơ quan cuối cùng trước dòng số, tên loại + trích yếu | Dùng chung cho mọi bộ đọc (`document_ocr_service.extract_fields`) |

Cột trái (tên cơ quan, "Số: …", "V/v …") lấy từ các dòng đã nhận dạng có tâm nằm trong vùng 46% bên trái × 28% trên của
trang, nên mỗi trang chỉ dò và nhận dạng một lượt (Tesseract phải đọc lại riêng cột trái).

Chạy hoàn toàn trên CPU bằng `onnxruntime` + `opencv-python-headless`; không cần PaddlePaddle, PyTorch hay GPU.
Mô hình (~242 MB) tải bằng `scripts/download_ocr_models.py` từ Hugging Face, ghim phiên bản và kiểm SHA-256:

| File | Nguồn | Giấy phép |
|---|---|---|
| `det.onnx` (88 MB) | PP-OCRv5_server_det (PaddlePaddle/PaddleOCR), bản ONNX `monkt/paddleocr-onnx` | Apache-2.0 |
| `vgg_encoder.onnx` + `.data`, `vgg_decoder.onnx`, `vocab.json` (154 MB) | VietOCR vgg_transformer (pbcquoc/vietocr, Apache-2.0), bản ONNX `vemines/vietocr-onnx` | MIT |

### Kết hợp với lớp chữ PDF

PDF do máy scan tự OCR có sẵn lớp chữ nhưng kém (OB1: cơ quan ban hành đúng 55,9% từ lớp chữ, 85,6% khi Tesseract đọc ảnh).
Vì vậy khi dùng bộ đọc học sâu, máy chủ LUÔN đọc ảnh; lớp chữ chỉ bù những ô ảnh không đọc được (và số ký hiệu khi ảnh chỉ
đọc được ký hiệu, thiếu phần số). Nút "Gợi ý lại từ ảnh" chỉ dùng kết quả đọc ảnh.

### Cấu hình

| Biến môi trường | Giá trị | Ý nghĩa |
|---|---|---|
| `OCR_ENGINE` | `auto` (mặc định) | VietOCR nếu đã tải mô hình và cài `onnxruntime`, `opencv-python-headless`; không thì Tesseract |
| | `vietocr` | Như `auto`, nhưng ghi cảnh báo vào log nếu thiếu mô hình (rồi dùng Tesseract) |
| | `tesseract` | Luôn dùng Tesseract (cách cũ: lớp chữ PDF trước, lớp chữ kém thì đọc ảnh) |
| `OCR_MODEL_DIR` | thư mục | Nơi để mô hình, mặc định `ocr_models/` cạnh mã nguồn |

Máy chủ nạp sẵn mô hình ở luồng nền lúc khởi động. Giao diện ghi nguồn gợi ý "mô hình học sâu VietOCR".

Bật trên máy chủ (Windows, Python 3.12 64-bit):

```
python -m pip install -r requirements-ocr.txt
python scripts/download_ocr_models.py
python -c "from server.services.document_ocr_service import image_engine; print(image_engine())"   # phải in: vietocr
```

## 3. Thực nghiệm

### 3.1. Trên dữ liệu thật (lát OB1–OB3, 09/12/2026; chi tiết `docs/ket-qua-ocr-sohoaocr.md`)

111 văn bản (297 trang) của dự án SoHoaOCR, đáp án là bản nhập tay đã duyệt. Đo trên máy Intel Xeon 2,3 GHz, 4 luồng,
chỉ CPU; cặp PP-OCRv5 + VietOCR khi đó chạy qua PaddleOCR (`--engine paddle_vietocr`), đọc riêng đầu trang và cột trái.

| Bộ đọc (chỉ đọc ảnh) | Tên loại | Số, ký hiệu | Ngày ban hành | Cơ quan ban hành | Trích yếu | Đúng cả 5 trường | p50 (s/trang) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tesseract 5 (vie) | 99,1% | 4,5% | 1,8% | 85,6% | 82,0% | 0/111 (0,0%) | 1,12 |
| PaddleOCR PP-OCRv5 (latin) | 0,9% | 0,0% | 23,4% | 0,0% | 0,0% | 0/111 (0,0%) | 7,71 |
| **PP-OCRv5 det + VietOCR** | **100,0%** | **46,0%** | **53,1%** | **95,5%** | 73,9% | **24/111 (21,6%)** | 9,52 |

Kết luận của lát OB3, dẫn tới quyết định đưa VietOCR vào sản phẩm: Tesseract gần như không đọc được số và ngày viết tay chèn
vào dòng in sẵn; VietOCR đọc được khoảng một nửa. Bộ nhận dạng latin của PP-OCRv5 thiếu 45/67 chữ thường có dấu tiếng Việt.

### 3.2. Bộ đọc trong sản phẩm, trên dữ liệu giả lập (lát AI1, 09/12/2026)

Máy đo không có dữ liệu thật (dữ liệu khách hàng không rời máy nội bộ), nên bộ đọc đã tích hợp
(`--engine vietocr`, đúng đường chạy của máy chủ) được đo trên văn bản GIẢ LẬP do `scripts/make_ocr_samples.py` sinh:
mỗi PDF là một ảnh A4 200 DPI không có lớp chữ, bố cục theo thể thức, tên cơ quan và số hiệu giả.

- Bộ "mới" (`--count 30 --seed 1`): văn bản thể thức hiện hành; 3 mức ảnh: sạch, nhiễu, nghiêng ~1°.
- Bộ "cũ" (`--count 30 --seed 2 --kieu cu`): văn bản trước 2000, chữ máy chữ; 3 mức: sạch, giấy ố vàng, mờ nghiêng.
- Cùng đáp án, cùng cách chấm (`scripts/ocr_eval.py --image-only`: không phân biệt hoa thường, bỏ khoảng trắng thừa).
- Máy đo: AMD (Family 23 Model 96), 16 luồng logic, chỉ CPU, Windows 11, Python 3.12, onnxruntime 1.32.

| Bộ | Bộ đọc | Tên loại | Số, ký hiệu | Ngày ban hành | Cơ quan ban hành | Trích yếu | Đúng cả 5 trường | p50 (s/trang) | p95 (s/trang) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Mới | Tesseract | 83,3% | 96,7% | 93,3% | 33,3% | 60,0% | 6/30 (20,0%) | 0,80 | 1,01 |
| Mới | **VietOCR** | **100,0%** | **100,0%** | **100,0%** | **83,3%** | **70,0%** | **17/30 (56,7%)** | 4,37 | 4,71 |
| Cũ | Tesseract | 100,0% | 100,0% | 100,0% | 63,3% | 76,7% | 14/30 (46,7%) | 0,91 | 1,21 |
| Cũ | **VietOCR** | 100,0% | 100,0% | 100,0% | 63,3% | **80,0%** | 14/30 (46,7%) | 3,81 | 4,08 |
| **Cả 60** | Tesseract | | | | | | 20/60 (33,3%) | | |
| **Cả 60** | **VietOCR** | | | | | | **31/60 (51,7%)** | | |

Nhận xét:
- Văn bản thể thức mới: VietOCR đúng cả 5 trường gần gấp 3 Tesseract; cơ quan ban hành tăng từ 33% lên 83% (Tesseract hay
  dính tên cơ quan với quốc hiệu cột phải, hoặc đọc sai dấu).
- Văn bản kiểu cũ (chữ máy chữ đơn cách): hai bộ ngang nhau. VietOCR hay đọc "MẪU" thành "MẦU" (dấu ngã thành dấu huyền trên
  chữ in hoa máy chữ) — kiểu chữ ít gặp trong dữ liệu huấn luyện VietOCR.
- Dữ liệu giả lập là chữ in sạch nên số và ngày đều dễ (Tesseract cũng đúng ~95–100%); khác biệt lớn nhất của VietOCR
  (đọc được số, ngày viết tay) chỉ thấy ở dữ liệu thật (mục 3.1).
- Lỗi còn lại của VietOCR: nhầm dấu hỏi/sắc ("chỉnh" → "chính"), thêm từ thừa cuối dòng ("… nước ngoài. mỹ"), mất dấu chấm
  dưới làm hỏng từ đầu tên cơ quan ("BỌ" thay "BỘ") nên quy tắc trích không nhận ra dòng cơ quan.

### 3.3. Các lựa chọn khi tích hợp (đo trên bộ riêng, không phải bộ báo cáo)

Để không chỉnh tham số trên chính bộ dùng để báo cáo, các lựa chọn dưới đây chọn trên bộ giả lập riêng
(`--count 15 --seed 11` văn bản mới, `--count 15 --seed 12 --kieu cu`).

| Lựa chọn | Đã thử | Chọn | Lý do |
|---|---|---|---|
| Nới hộp dòng trước khi nhận dạng | 0%, 5%, 10% chiều cao | 10% | Số ô cơ quan + trích yếu đúng: 38 / 46 / 48 (trên 60); cũng là giá trị OB2 đo trên dữ liệu thật |
| Độ phân giải đưa vào mạng dò dòng | cạnh dài 1650 (gốc), 1280, 960 | 960 | Cùng chữ đọc ra trên trang thử (1 trang), thời gian dò 3,1 s → 0,9 s; không đo riêng trên cả bộ |
| Ghép dòng thành hàng | so phần chồng nhau / so tâm | so tâm | Hộp DB đã nới rộng nên hai dòng tên cơ quan liền nhau chồng lên nhau quá nửa và bị ghép nhầm thành một hàng |
| Cột trái | đọc lại riêng (như Tesseract) / lấy từ dòng đã đọc | lấy từ dòng đã đọc | Mỗi trang chỉ dò và nhận dạng một lượt |
| Lớp chữ PDF | dùng trước (như Tesseract) / chỉ bù ô trống | chỉ bù ô trống | OB1: lớp chữ do máy scan tạo kém hơn đọc ảnh |

Lần đo đầu tiên của bộ đọc tích hợp (chưa sửa cách ghép dòng) đúng cả 5 trường 16/30 bộ mới; sau khi ghép theo tâm là 17/30.

Lệnh đo (thư mục kết quả để ngoài repo):

```
python scripts/make_ocr_samples.py --out D:\ocr\gia_lap --count 30 --seed 1
python scripts/make_ocr_samples.py --out D:\ocr\gia_lap_cu --count 30 --seed 2 --kieu cu
python scripts/ocr_eval.py --pdf-dir D:\ocr\gia_lap\pdf --answers D:\ocr\gia_lap\dap_an.csv --out D:\ocr\kq_tesseract --engine tesseract --image-only
python scripts/ocr_eval.py --pdf-dir D:\ocr\gia_lap\pdf --answers D:\ocr\gia_lap\dap_an.csv --out D:\ocr\kq_vietocr --engine vietocr --image-only
```

Đo lại trên dữ liệu thật (máy nội bộ có `samples_local/ocr_sohoaocr/`):

```
python scripts/ocr_eval.py --pdf-dir samples_local/ocr_sohoaocr/pdf --answers samples_local/ocr_sohoaocr/dap_an.xlsx --out samples_local/ocr_sohoaocr/ket_qua_vietocr --engine vietocr --image-only
```

### 3.4. Bộ đọc trong sản phẩm, trên dữ liệu thật (lát AI1d, 09/12/2026)

Đo trên máy nội bộ có dữ liệu thật (dữ liệu không rời máy, nằm trong `samples_local/` đã loại khỏi Git; tài liệu này
chỉ ghi số tổng hợp).

- Bộ đo: 60 công văn của một bộ ngành năm 1997, 12 hồ sơ × 5 văn bản chọn ngẫu nhiên.
  - Đều là bản scan không có lớp chữ.
  - Đa số có số và ngày viết tay chèn vào dòng in sẵn.
  - Có văn bản đánh máy chữ.
- Đáp án lập theo hai bước, nên có thể nghiêng về cách đọc của bản nháp:
  - Claude đọc ảnh đầu trang 1 và ghi bản nháp; 46/59 dòng được đánh dấu chỗ phân vân (thường là số viết tay).
  - Người dùng soát lại từng dòng trên ảnh và PDF gốc, sửa 4/295 ô, rồi tự điền văn bản còn lại.
- Phân loại theo tên loại: 57 công văn, 2 công điện, 1 giấy phép. Trích yếu có ở 58/60 văn bản; hai công điện viết tay không có.
- Cách chấm như mục 3.2 (`scripts/ocr_eval.py --image-only`), cùng máy đo.
  - Một ô ngày trong phiếu bị Excel tự đổi thành kiểu ngày và đảo ngày với tháng. Ô này được sửa lại theo ảnh trước khi
    chấm.
  - Bộ chấm từ lát này đọc ô kiểu ngày thành dd/mm/yyyy và in cảnh báo.

| Bộ đọc | Tên loại | Số, ký hiệu | Ngày ban hành | Cơ quan ban hành | Trích yếu | Đúng cả 5 trường | p50 (s/trang) | p95 (s/trang) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Tesseract | 53,3% | 0,0% | 8,3% | 61,7% | 6,9% | 0/58 (0,0%) | 1,09 | 2,01 |
| **VietOCR** | **76,7%** | **11,7%** | **51,7%** | **73,3%** | **20,7%** | 0/58 (0,0%) | 4,78 | 7,57 |

Phân tích lỗi (đếm trên `chi_tiet.csv`):

- **Số, ký hiệu.**
  - Phần ký hiệu in sẵn sau dấu "/" đúng 36/60 ở cả hai bộ đọc.
  - Phần số viết tay là chỗ hỏng:
    - VietOCR đúng 7/60.
    - 17 lần VietOCR đọc được ký hiệu nhưng bỏ mất số (chỉ còn "/<ký hiệu>").
    - Các lần còn lại đọc sai một hai chữ số.
  - Tesseract không đọc đúng số nào.
- **Ngày ban hành.**
  - VietOCR đúng 51,7%; còn 20 văn bản bỏ trống, phần lớn vì ngày viết tay đè lên chữ in "ngày".
  - Tesseract bỏ trống 51/60.
- **Trích yếu.** Phần lớn lỗi của VietOCR (19/34 ô sai) do bị cắt cụt, không phải đọc sai chữ.
  - Quy tắc nối dòng xuống của "V/v" chỉ lấy các từ viết thường, để tránh dính chữ của cột phải.
  - Vì vậy nó dừng ở từ viết hoa hoặc chữ số đầu tiên, nên mất các đuôi kiểu "… quý I/1997", "… Dự án <mã>".
  - 12 ô bỏ trống: trích yếu ghi "Trích yếu: …" không có chữ "V/v", hoặc nằm dưới dòng "Kính gửi".
- **Cơ quan ban hành.**
  - 8/16 ô sai của VietOCR đọc đúng tên cơ quan nhưng dính thêm chữ phía sau ("<tên cơ quan> SỐ …", "… KÍNH GỬI: …").
  - Các ô sai còn lại lấy nhầm một dòng trong thân văn bản.
- **Đúng cả 5 trường: 0/58 ở cả hai bộ đọc.** Ô số, ký hiệu và ô trích yếu gần như không bao giờ cùng đúng.

Kết luận:
- VietOCR hơn Tesseract ở cả 5 trường; khác biệt rõ nhất ở ngày ban hành (51,7% so với 8,3%).
- Trên công văn cũ có số viết tay, gợi ý OCR mới giúp được tên loại, cơ quan, ngày và phần đầu trích yếu. Người nhập vẫn
  phải gõ số văn bản. Màn hình nhập đã tô viền vàng mọi ô OCR điền, để người nhập kiểm.
- Số liệu thấp hơn mục 3.1 (VietOCR: số ký hiệu 46,0%, đúng cả 5 trường 21,6%). Nguyên nhân là bộ dữ liệu khác:
  - Mục 3.1 là bộ SoHoaOCR, nhiều văn bản có số in sẵn.
  - Bộ này hầu như toàn số viết tay.
- Không chỉnh quy tắc trích trên chính 60 văn bản này, để số liệu báo cáo không bị "học thuộc" bộ đo (cùng nguyên tắc
  mục 3.3). Hai chỗ sửa rẻ nhất cần làm và đo trên một bộ có đáp án khác:
  - nối dòng trích yếu chấp nhận từ viết hoa và chữ số khi không phải địa danh, ngày tháng;
  - cắt tên cơ quan tại "Số", "KÍNH GỬI".

Lệnh đo (máy nội bộ):

```
python scripts/ocr_eval.py --pdf-dir "samples_local/Dataset real/data test ocr" --answers samples_local/ocr_ai1/dap_an_60.csv --out samples_local/ocr_ai1/ket_qua_vietocr --engine vietocr --image-only
```

### 3.5. Sau khi sửa quy tắc trích, trên bộ kiểm định (lát AI1e, 09/12/2026)

Lát AI1e sửa quy tắc trích trích yếu và tên cơ quan (mô tả ở `docs/plans/STATUS.md`). Quy tắc được dò lỗi trên 60
văn bản của mục 3.4, nên số đo lại trên chính bộ đó sẽ đẹp hơn thực tế. Vì vậy quy tắc được chốt và commit trước, rồi
mới mở một bộ kiểm định chưa từng dùng để chỉnh.

- Bộ kiểm định: 36 công văn cùng nguồn với mục 3.4, 12 hồ sơ × 3 văn bản chọn ngẫu nhiên (seed cố định), không trùng
  60 văn bản cũ. Phân loại: 34 công văn, 2 công điện; trích yếu có ở 33/36.
- Đáp án lập như mục 3.4: Claude đọc nháp (8/36 dòng có chỗ phân vân), người dùng soát trên ảnh, giữ nguyên 180/180 ô.
  Ô đáp án định dạng văn bản nên không còn lỗi Excel tự đổi ngày.
- Chấm cùng bộ đáp án, cùng máy, với code trước AI1e (commit 193243d) và sau AI1e.

| Bộ đọc | Code | Tên loại | Số, ký hiệu | Ngày ban hành | Cơ quan ban hành | Trích yếu | Đúng cả 5 trường | p50 (s/trang) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Tesseract | trước | 58,3% | 0,0% | 2,8% | 50,0% | 12,1% | 0/33 | 1,10 |
| Tesseract | sau | 77,8% | 0,0% | 2,8% | 69,4% | 30,3% | 0/33 | 1,18 |
| VietOCR | trước | 63,9% | 27,8% | 50,0% | 44,4% | 15,2% | 0/33 | 5,14 |
| **VietOCR** | **sau** | **88,9%** | 27,8% | 50,0% | **75,0%** | **57,6%** | **2/33 (6,1%)** | 4,56 |

Nhận xét:
- Mức tăng giữ được trên văn bản mới: với VietOCR, trích yếu 15,2% → 57,6%, cơ quan 44,4% → 75,0%, tên loại
  63,9% → 88,9% (tên loại tăng vì nhận ra trích yếu "V/v" thì biết là công văn). Tesseract tăng cùng chiều.
- Số, ký hiệu và ngày không đổi, đúng như dự kiến: lát này không sửa hai trường đó; lỗi ở đây là số và ngày viết tay.
- Trích yếu VietOCR, 13 ô sai và 1 ô bỏ trống:
  - 9 ô đọc sai một hai ký tự (dấu thanh, "đi" thành "di"…); quy tắc đã lấy đúng đoạn.
  - 3 ô còn dính tiền tố: "Về việc" viết đầy đủ (2) và "V/v" bị đọc sai thành chữ khác (1).
  - 1 ô dính dấu ngoặc kép bao quanh.
- Cơ quan VietOCR, 5 ô sai và 4 ô bỏ trống:
  - 2 ô dính dòng tiêu ngữ bị đọc sai (không khớp mẫu tách quốc hiệu).
  - 2 ô bị cắt mất chữ cuối viết thường (tên kiểu "Bộ Tài chính"): bước bỏ đuôi viết thường của AI1e chỉ giữ được tên viết
    hoa mọi chữ đầu.
  - 1 ô ở công điện lấy cả dòng "… điện: <nơi nhận>".
- Đúng cả 5 trường vẫn thấp (2/33) vì số văn bản viết tay; trích yếu và cơ quan giờ không còn là nút thắt chính.
- Các chỗ sửa tiếp theo, nếu làm, cần một bộ kiểm định khác nữa: bỏ tiền tố "Về việc", giữ chữ cuối viết thường của
  tên cơ quan, cắt dòng "… điện:" ở công điện.

Lệnh đo (máy nội bộ; code trước AI1e chạy từ một git worktree ở commit 193243d):

```
python scripts/ocr_eval.py --pdf-dir "samples_local/Dataset real/data test ocr" --answers samples_local/ocr_ai1/bo_kiem_dinh/phieu_kiem_dinh.xlsx --out samples_local/ocr_ai1/bo_kiem_dinh/kq_sau_vietocr --engine vietocr --image-only
```

### 3.6. Bảng số liệu tổng hợp cho báo cáo: CER, WER, thời gian (09/12/2026)

Mục này gom số để chép vào báo cáo tổng. CER/WER tính lại từ `chi_tiet.csv` của các lượt đo ở mục 3.4 và 3.5
(không chạy lại OCR). Cùng cách chuẩn hóa với `scripts/ocr_eval.py`: không phân biệt hoa thường, bỏ khoảng trắng thừa và
dấu câu ở hai đầu; số ký hiệu bỏ mọi khoảng trắng; ngày đưa về dd/mm/yyyy. Cột "CER TB" khớp cột CER của `tong_hop.md`.

**Định nghĩa**
- **Tỉ lệ đúng**: ô OCR điền khớp hoàn toàn đáp án sau chuẩn hóa. Đây là số có ý nghĩa nhất với người nhập: ô đúng thì
  chỉ cần liếc qua, ô sai phải sửa.
- **CER** (Character Error Rate) = số phép thêm/xóa/thay ký tự để biến kết quả thành đáp án, chia số ký tự của đáp án.
  - *CER TB*: trung bình CER của từng ô.
  - *CER gộp*: tổng số phép sửa chia tổng số ký tự đáp án.
  - Ô bỏ trống tính CER 100%. CER có thể vượt 100% khi OCR lấy thừa chữ (ví dụ tên cơ quan dính cả dòng phía sau).
  - *CER trên ô có kết quả*: chỉ tính ô OCR có điền, đo chất lượng đọc chữ, tách khỏi lỗi "không tìm thấy trường".
- **WER** (Word Error Rate): như CER gộp nhưng đơn vị là từ (tách theo khoảng trắng). Số ký hiệu và ngày chỉ có một
  "từ", nên WER của hai trường này gần bằng tỉ lệ sai, ít ý nghĩa.

**Bảng 1. Bộ đọc trong sản phẩm (VietOCR, code hiện tại) trên bộ kiểm định 36 công văn thật**
(chưa từng dùng để chỉnh quy tắc; mục 3.5)

| Trường | Số ô | Tỉ lệ đúng | Bỏ trống | CER TB | CER gộp | WER gộp | CER trên ô có kết quả |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tên loại | 36 | 88,9% | 4 | 11,1% | 11,7% | 11,1% | 0,0% (32 ô) |
| Số, ký hiệu | 36 | 27,8% | 14 | 51,7% | 53,6% | 72,2% | 21,2% (22 ô) |
| Ngày ban hành | 36 | 50,0% | 14 | 40,3% | 40,3% | 50,0% | 2,3% (22 ô) |
| Cơ quan ban hành | 36 | 75,0% | 4 | 39,4% | 38,1% | 29,7% | 31,0% (32 ô) |
| Trích yếu | 33 | 57,6% | 1 | 5,9% | 5,8% | 10,1% | 2,9% (32 ô) |
| **Cả 5 trường** | 177 ô (2515 ký tự, 561 từ) | 2/33 văn bản | 37 | | **20,2%** | **20,7%** | **7,0%** |

Đọc bảng:
- Khi OCR có điền, chữ đọc ra gần đúng: CER 7,0% gộp, ngày chỉ 2,3%, trích yếu 2,9%.
- Phần lớn lỗi còn lại là **không tìm thấy trường** (37/177 ô bỏ trống, chủ yếu số và ngày viết tay) chứ không phải đọc
  sai chữ.
- CER cơ quan trên ô có kết quả còn cao (31%) do vài ô lấy thừa cả dòng tiêu ngữ hoặc dòng "… điện:" (mục 3.5).

**Bảng 2. So sánh trên cùng bộ kiểm định: Tesseract và VietOCR, trước và sau khi sửa quy tắc trích (AI1e)**

| Bộ đọc | Quy tắc trích | CER gộp | WER gộp | CER trên ô có kết quả | Đúng cả 5 trường |
|---|---|---:|---:|---:|---:|
| Tesseract | trước | 59,6% | 57,2% | | 0/33 |
| Tesseract | sau | 40,0% | 38,9% | 15,0% | 0/33 |
| VietOCR | trước | 55,9% | 56,1% | | 0/33 |
| **VietOCR** | **sau (sản phẩm)** | **20,2%** | **20,7%** | **7,0%** | **2/33** |

Theo từng trường (CER gộp, trước → sau), VietOCR: tên loại 36,6 → 11,7%; cơ quan 159,3 → 38,1%; trích yếu
43,7 → 5,8%; số ký hiệu 53,6% và ngày 40,3% không đổi. Tesseract: tên loại 42,1 → 22,8%; cơ quan 77,4 → 32,6%; trích yếu
51,0 → 26,8%; số ký hiệu 66,8% và ngày 86,4% không đổi.

**Bảng 3. Bộ 60 công văn thật năm 1997 (mục 3.4, code trước AI1e; bộ này đã dùng để dò lỗi cho AI1e nên không đo lại
code sau)**

| Bộ đọc | Tên loại | Số, ký hiệu | Ngày | Cơ quan | Trích yếu | CER gộp | WER gộp |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tesseract (CER gộp) | 47,0% | 62,0% | 86,3% | 148,1% | 67,3% | 74,7% | 72,0% |
| VietOCR (CER gộp) | 23,8% | 55,0% | 36,0% | 104,5% | 42,7% | 46,9% | 47,4% |

Bộ 111 văn bản của dự án SoHoaOCR (mục 3.1) có CER TB theo trường ở `docs/ket-qua-ocr-sohoaocr.md`
(PP-OCRv5 det + VietOCR: tên loại 0,0%, số ký hiệu 15,9%, ngày 40,5%, cơ quan 5,0%, trích yếu 2,8%).
Bộ đó khác nguồn văn bản, khác máy đo (4 luồng) và chạy qua PaddleOCR thay vì bộ đọc trong sản phẩm, nên không so trực
tiếp với bảng 1–3; khi trình bày phải nói rõ con số thuộc bộ nào.

**Bảng 3b. So cặp từng ô: VietOCR và Tesseract trên cùng văn bản, cùng đáp án, cùng quy tắc trích**

Mỗi ô (một trường của một văn bản) được chấm đúng/sai với cả hai bộ đọc. Đếm số ô bộ này đúng còn bộ kia sai; ô hai bên
cùng đúng hoặc cùng sai không phân biệt được hai bộ nên không tính. p là kiểm định dấu hai phía (sign test / McNemar
chính xác): xác suất có chênh lệch ít nhất như vậy nếu hai bộ đọc thật ra ngang nhau.

| Bộ dữ liệu | Trường | Số ô | VietOCR đúng, Tesseract sai | Tesseract đúng, VietOCR sai | p |
|---|---|---:|---:|---:|---:|
| Kiểm định 36 (code hiện tại) | **Cả 5 trường** | 177 | **46** | 4 | 4,5·10⁻¹⁰ |
| | Tên loại | 36 | 4 | 0 | 0,12 |
| | Số, ký hiệu | 36 | 10 | 0 | 0,002 |
| | Ngày ban hành | 36 | 17 | 0 | 1,5·10⁻⁵ |
| | Cơ quan ban hành | 36 | 6 | 4 | 0,75 |
| | Trích yếu | 33 | 9 | 0 | 0,004 |
| Bộ 60 (code trước AI1e) | **Cả 5 trường** | 298 | **69** | 7 | 6,4·10⁻¹⁴ |
| | Tên loại | 60 | 14 | 0 | 0,0001 |
| | Số, ký hiệu | 60 | 7 | 0 | 0,016 |
| | Ngày ban hành | 60 | 26 | 0 | 3·10⁻⁸ |
| | Cơ quan ban hành | 60 | 14 | 7 | 0,19 |
| | Trích yếu | 58 | 8 | 0 | 0,008 |

Đọc bảng:
- Trên cả hai bộ công văn thật, VietOCR thắng rõ (46 ô thắng / 4 ô thua và 69 / 7), chênh lệch có ý nghĩa thống kê.
- Theo trường: số ký hiệu, ngày và trích yếu có ý nghĩa (p < 0,05) ở cả hai bộ; ngày là trường tách biệt nhất
  (Tesseract không thắng ô nào). Cơ quan ban hành chưa phân định được (p 0,75 và 0,19).
- Phép so cặp được ưu tiên hơn so "CER trên ô có kết quả", vì hai bộ đọc điền những ô khác nhau: Tesseract có CER cơ
  quan trên ô có kết quả thấp hơn (10,3% so với 31,0%) nhưng điền ít ô đúng hơn.
- Bộ 36 nhỏ: các p theo từng trường chỉ để tham khảo; kết luận chính dựa trên dòng "Cả 5 trường" (các ô của cùng một
  văn bản không hoàn toàn độc lập, nên p của dòng này hơi lạc quan, nhưng chênh lệch 46/4 đủ lớn để kết luận).

Kết luận dùng cho báo cáo: trên công văn thật, VietOCR tốt hơn Tesseract rõ rệt, nhất là số ký hiệu, ngày và trích yếu
(bộ kiểm định độc lập: 46 ô thắng, 4 ô thua; CER toàn bộ 20,2% so với 40,0%); đổi lại chậm hơn khoảng 4 lần trên CPU
(bảng 4).

**Bảng 4. Thời gian quét và đưa ra gợi ý**

Máy đo: AMD (Family 23 Model 96), 16 luồng logic, chỉ CPU, Windows 11, Python 3.12, onnxruntime 1.32. Thời gian một
PDF = mở PDF, dựng ảnh trang 1, dò dòng, nhận dạng, trích 5 trường (đúng hàm `recognize_document` mà API gọi).

| Phép đo | Số PDF | p50 | p95 | Trung bình | Lớn nhất |
|---|---:|---:|---:|---:|---:|
| VietOCR, bộ kiểm định 36 công văn thật | 36 | 4,56 s | 7,70 s | 4,82 s | 9,00 s |
| VietOCR, bộ 60 công văn thật | 60 | 4,78 s | 7,57 s | 5,16 s | 8,61 s |
| VietOCR, 10 PDF demo (giả lập) | 10 | 4,64 s (trung vị) | | 4,69 s | 5,58 s |
| Tesseract, bộ kiểm định 36 | 36 | 1,18 s | 1,87 s | 1,20 s | 2,08 s |

- Nạp mô hình khi khởi động máy chủ: 0,7 s (chạy ở luồng nền, người dùng không phải chờ). PDF đầu tiên sau khi nạp: 5,0 s.
- RAM tiến trình: khoảng 60 MB trước khi nạp, 310 MB sau khi nạp mô hình, khoảng 1,0 GB (đỉnh 1,1 GB) trong lúc đọc.
- Trọn vẹn trên giao diện (bấm "Gợi ý cả hồ sơ" tới khi báo "Đã quét 2/2 PDF", gồm cả gọi API): 9,0 s cho bộ hồ sơ 2 PDF
  demo. Khi chạy thử kịch bản demo, các bộ 2–5 văn bản mất 4–10 s.
- "Gợi ý cả hồ sơ" đọc trước các PDF còn lại trong lúc người nhập làm file hiện tại, nên che được phần lớn thời gian chờ
  ở các file sau (chưa bấm giờ riêng phần này).

Lệnh tính lại (máy nội bộ, chỉ in số tổng hợp): hai script tạm của phiên đo, đọc `chi_tiet.csv` và gọi lại các hàm
`normalize`, `edit_distance` của `scripts/ocr_eval.py`; không đưa vào repo vì chỉ dùng một lần.

## 4. Hạn chế và hướng phát triển

- Chậm hơn Tesseract khoảng 4–5 lần trên CPU (mục 3.2: 3,8–4,4 s so với 0,8–0,9 s mỗi trang). Nút "Gợi ý cả hồ sơ" đọc trước các PDF chưa nhập trong lúc
  người nhập làm file hiện tại nên che được phần lớn thời gian chờ. Hướng tăng tốc: giải mã VietOCR có bộ nhớ đệm
  (KV cache) hoặc theo lô nhiều dòng cùng độ rộng; dò dòng bản mobile; GPU.
- Trên công văn cũ có số viết tay, số ký hiệu và ngày là chỗ yếu nhất: trên bộ kiểm định (mục 3.5, 3.6) VietOCR đúng 27,8% số
  ký hiệu, 50,0% ngày, và chỉ 2/33 văn bản đúng cả 5 trường. Phần lớn lỗi là không tìm thấy trường, không phải đọc sai chữ
  (CER trên ô có kết quả 7,0%). Trích yếu bị cụt (mục 3.4) đã sửa ở lát AI1e (57,6% đúng, CER 5,8%).
- Văn bản chữ máy chữ kiểu cũ: VietOCR chưa hơn Tesseract (mục 3.2), hay nhầm dấu trên chữ in hoa.
- Số và ngày viết tay chèn vào dòng in sẵn vẫn là chỗ khó nhất (OB1: VietOCR đọc đúng số ký hiệu 46%, ngày 53% trên văn bản
  thật). Hướng: tinh chỉnh (fine-tune) VietOCR trên các dòng "Số: …", "ngày … tháng … năm …" cắt từ hồ sơ đã nhập và duyệt
  (nhãn có sẵn từ chính quy trình nhập liệu — QC-11, cần Duy Vũ cho phép dùng dữ liệu).
- Trích trường bằng quy tắc: văn bản khác thể thức (bảng biểu, văn bản trước 1990) cần thêm luật, hoặc thay bằng mô hình
  trích thông tin (key information extraction) khi có đủ dữ liệu gán nhãn.
- Điểm tin cậy là xác suất softmax của ký tự, chưa hiệu chỉnh (calibration); hiện chỉ dùng để tô ô cần kiểm.
