# Báo cáo cho trưởng nhóm, 09/12/2026: OCR học sâu (VietOCR) trong sản phẩm, số đo trên công văn thật, chạy thử demo hội đồng

Người đọc: trưởng nhóm, trước khi gộp vào `main`. File này đọc riêng được, không cần mở tài liệu khác.
Nhánh: `review/2026-12-09-vietocr-demo`, tính từ `origin/main` = `6dc273b`.
Gồm 12 commit code và tài liệu (`3fbd4b7` AI1 tới `718a74a` DM1) và 4 commit chỉ có tài liệu (báo cáo và bảng số liệu).
Thay đổi code: 45 file, +1542 / −145 dòng. Không có migration CSDL mới.
Cổng kiểm tra đầy đủ (`scripts/gate.py`) ĐẠT ở commit code cuối `56fc8e2` và ở mọi commit tài liệu sau đó:
991 test Python, 92 selfcheck giao diện.

Nguồn chi tiết nếu cần đối chiếu: `docs/ocr-hoc-sau.md` (số đo OCR đầy đủ), `docs/plans/STATUS.md` (từng lát),
`docs/plans/kich-ban-demo-hoi-dong.md` (kịch bản demo).
---

## 1. Tóm tắt cho người bận

1. **OCR gợi ý thông tin văn bản giờ chạy bằng mô hình học sâu ngay trong máy chủ** (dò dòng PP-OCRv5 + nhận dạng
   VietOCR, bản ONNX, chỉ cần CPU). Không có mô hình thì máy chủ tự quay về Tesseract như cũ.
2. **Đo trên công văn thật** (dữ liệu không rời máy nội bộ; báo cáo chỉ có số tổng hợp):
   VietOCR hơn Tesseract ở mọi trường. Sau khi sửa quy tắc trích (lát AI1e), trên một bộ kiểm định chưa từng dùng để chỉnh:
   tên loại 88,9%, cơ quan 75,0%, trích yếu 57,6%, ngày 50,0%, số ký hiệu 27,8%.
   Số và ngày viết tay vẫn là chỗ yếu, nên **OCR chỉ là gợi ý, người nhập phải soát từng ô** (giao diện đã tô viền vàng).
3. **Thời gian:** khoảng 4–5 giây mỗi PDF trên CPU 16 luồng; một bộ hồ sơ 2–5 văn bản ra gợi ý trong 4–10 giây.
4. **Chạy trọn kịch bản demo hội đồng trên Windows**: mọi bước đạt. Tìm và sửa 5 chỗ vấp giao diện (mục 6).
5. **So với Tesseract trên cùng văn bản, cùng đáp án**: so cặp từng ô trên bộ kiểm định, VietOCR đúng mà Tesseract sai 46 ô,
   ngược lại 4 ô (p = 4,5·10⁻¹⁰); CER toàn bộ 20,2% so với 40,0%. Bảng đầy đủ ở mục 5.
6. **Chưa push lên `main`**: nhánh này để trưởng nhóm đọc trước. Việc cần quyết ở mục 9.

---

## 2. Danh sách commit

| Commit | Lát | Nội dung | Quy mô |
|---|---|---|---|
| `3fbd4b7` | AI1 | Bộ đọc OCR học sâu trong máy chủ (PP-OCRv5 dò dòng + VietOCR, ONNX) | 21 file, +955/−79 |
| `fa46c58` | AI1b | Test PDF demo đo bằng VietOCR; dữ liệu demo đổi "chỉnh lý" → "số hóa" | 4 file |
| `1e64726` | AI1c | Sửa 6 lỗi gặp khi chạy thử quy trình trên 12 PDF thật | 15 file, +124/−21 |
| `37d0073` | AI1c | Selfcheck bố cục cột nút | 2 file |
| `193243d` | AI1d | Đo trên 60 công văn thật; bộ chấm đọc đúng ô ngày Excel | 4 file, +103 |
| `b31bf1b` | AI1e | Sửa quy tắc trích trích yếu và tên cơ quan | 5 file, +189/−10 |
| `3ee26bb` | AI1e | Nâng phiên bản pipeline OCR lên `docops-vie-header-v5` | 2 file |
| `e639885` | AI1e-đo | Đo quy tắc mới trên bộ kiểm định 36 công văn | 2 file (tài liệu) |
| `0a50837` | DM1 | Sửa chỗ vấp khi chạy thử demo; cập nhật kịch bản demo | 12 file, +113/−27 |
| `fe280d9` | DM1 | Selfcheck theo số phiên bản script mới | 3 file |
| `56fc8e2` | DM1 | Màn kiểm ẩn ô "Dự án đang nhập" ngay trong `initApp` | 4 file |
| `718a74a` | DM1 | Ghi quyết định: trạng thái dự án sau khi khóa bàn giao giữ chọn tay | 1 file (tài liệu) |
| `5e53bdb` | Báo cáo | Báo cáo phiên (bản đầu) | 1 file (tài liệu) |
| `a3db62a` | Số liệu | Bảng CER, WER, thời gian quét, RAM (`ocr-hoc-sau.md` mục 3.6) | 2 file (tài liệu) |
| `2e64396` | Số liệu | So cặp từng ô VietOCR và Tesseract, kiểm định dấu | 1 file (tài liệu) |
| (commit này) | Báo cáo | File báo cáo riêng này | 1 file (tài liệu) |

---

## 3. OCR học sâu trong sản phẩm (AI1, AI1b)

### 3.1. Đã làm

- **`server/services/vietocr_reader.py`** (mới):
  - dò dòng bằng PP-OCRv5_server_det, nhận dạng từng dòng bằng VietOCR vgg_transformer, cả hai ở dạng ONNX, chạy bằng
    onnxruntime + OpenCV (không cần PyTorch, không cần GPU);
  - hậu xử lý DB (tách hộp chữ) tự viết; xác suất ký tự dùng làm điểm tin cậy;
  - đọc đầu trang một lượt; cột trái (cơ quan, số, trích yếu) lấy từ các dòng có tâm nằm trong vùng trái.
- **`document_ocr_service`**: biến `OCR_ENGINE`:
  - `auto` (mặc định): dùng VietOCR khi có mô hình, không có thì Tesseract;
  - `vietocr` / `tesseract`: ép một bộ đọc.

  `OCR_MODEL_DIR` mặc định `ocr_models/` (đã thêm vào `.gitignore`). VietOCR luôn đọc ảnh; lớp chữ có sẵn trong PDF chỉ
  bù ô trống (không bù khi người dùng bấm "Gợi ý lại từ ảnh").
- **Khởi động**: `server/main.py` nạp mô hình ở luồng nền, để lượt OCR đầu tiên không phải chờ nạp.
- **`scripts/download_ocr_models.py`**: tải 5 file (~242 MB), ghim revision Hugging Face, kiểm SHA-256.
- **`requirements-ocr.txt`**: thêm `onnxruntime`, `opencv-python-headless`.
- **`scripts/ocr_eval.py`**: thêm `--engine vietocr`, chạy đúng đường của máy chủ (dùng chung hàm với server, không có
  bản sao riêng cho đo đạc).
- **Giao diện**: nguồn gợi ý ghi "mô hình học sâu VietOCR" (`employee_ocr.js`).
- Kèm sửa `tests/test_server_runtime.py`: test cũ còn gọi route đã xóa ở lát R1; cổng bỏ qua file này trên máy không có
  tkinter nên trước đây không ai thấy.

### 3.2. AI1b: test PDF demo

- `tests/test_demo_data.py::test_ocr_reads_every_document_used_in_the_demo` giờ chạy với `OCR_ENGINE=vietocr` (tự bỏ qua
  khi máy chưa tải mô hình).
- Phát hiện: test này **đã hỏng sẵn** trên Windows có Tesseract (13/18 PDF sai, kể cả ở `6dc273b`); trước đây chỉ chạy
  trên máy không cài OCR nên luôn bị bỏ qua.
- VietOCR sai 2/18 vì đọc "chỉnh lý" thành "chính lý"; tên tổ công tác trong dữ liệu demo đổi thành "số hóa tài liệu"
  (đã được duyệt). Sau đó 18/18 đúng cả 5 trường.

### 3.3. Đo trên dữ liệu giả lập (máy không có dữ liệu thật)

60 văn bản sinh bằng `scripts/make_ocr_samples.py` (30 thể thức mới, 30 kiểu cũ máy chữ; mỗi bộ có ảnh sạch, nhiễu,
nghiêng/ố vàng). Chỉ đọc ảnh (`--image-only`).

| Bộ | Bộ đọc | Đúng cả 5 trường | p50 (giây/trang) |
|---|---|---:|---:|
| Mới | Tesseract | 6/30 | 0,80 |
| Mới | **VietOCR** | **17/30** | 4,37 |
| Cũ | Tesseract | 14/30 | 0,91 |
| Cũ | VietOCR | 14/30 | 3,81 |
| Cả 60 | Tesseract / **VietOCR** | 20/60 / **31/60** | |

Bảng theo từng trường: `docs/ocr-hoc-sau.md` mục 3.2.

---

## 4. Đo trên công văn thật và sửa quy tắc trích (AI1c, AI1d, AI1e)

Mọi lần đo trên dữ liệu thật chạy trên máy nội bộ; dữ liệu nằm trong `samples_local/` (đã loại khỏi Git).
Tài liệu chỉ ghi số tổng hợp và ví dụ đã làm chung chung.

### 4.1. AI1c: chạy thử trọn quy trình trên 12 PDF thật, sửa 6 lỗi

1. Nộp duyệt ở tab "Hồ sơ đã nhập" xong, khung "Bộ hồ sơ đang giữ" vẫn báo phải nộp và nút "Xin hồ sơ mới" tắt tới khi
   bấm Làm mới → tải lại bộ đang giữ sau khi nộp.
2. Hộp xác nhận "Duyệt cả bộ" đếm tệp chờ kiểm của cả hộp (ghi "Duyệt 12 tệp" cho bộ 6 tệp) → chỉ đếm tệp cùng hồ sơ.
3. Thông báo nộp/xóa hàng loạt ghi "hồ sơ" trong khi đếm bản nhập → đổi thành "bản nhập".
4. Cửa sổ 1024px: chữ nút cột tệp tràn sang cột PDF, cột PDF đè nút "Duyệt cả bộ" → nút cho xuống dòng.
5. Ô OCR vừa điền: chú thích mất tên trường, công cụ trợ năng đọc không rõ ô nào → giữ tên trường trong chú thích.
6. Kịch bản demo ghi đúng thời gian VietOCR (4–5 giây/PDF).

Mỗi lỗi có selfcheck; 5 mutation tương ứng đều làm selfcheck FAIL. Đã kiểm lại trên trình duyệt.

### 4.2. AI1d: đo trên 60 công văn thật năm 1997

- 12 hồ sơ × 5 văn bản chọn ngẫu nhiên; đều là bản scan không có lớp chữ; đa số có số và ngày **viết tay**.
- Đáp án: Claude đọc nháp từ ảnh, người dùng soát từng dòng trên ảnh gốc (sửa 4/295 ô). Đáp án lập kiểu này có thể
  hơi nghiêng về cách đọc của bản nháp.
- Bộ chấm sửa thêm: ô Excel kiểu ngày trước đây thành "1997-04-01 00:00:00" và luôn bị chấm sai; giờ đọc thành
  dd/mm/yyyy kèm cảnh báo (có test và mutation).

| Bộ đọc | Tên loại | Số, ký hiệu | Ngày | Cơ quan | Trích yếu | Đúng cả 5 | p50 / p95 (giây/trang) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tesseract | 53,3% | 0,0% | 8,3% | 61,7% | 6,9% | 0/58 | 1,09 / 2,01 |
| **VietOCR** | **76,7%** | **11,7%** | **51,7%** | **73,3%** | **20,7%** | 0/58 | 4,78 / 7,57 |

Phân tích lỗi cho thấy phần lớn lỗi trích yếu và cơ quan là **do quy tắc trích** (cắt cụt trích yếu, dính chữ "SỐ …",
"KÍNH GỬI" vào tên cơ quan), không phải do đọc sai chữ. Đó là lý do có lát AI1e.

### 4.3. AI1e: sửa quy tắc trích

- **Trích yếu công văn** lấy ở cột trái: nối các dòng tiếp theo, dừng ở dòng trống (khoảng trống > 1,0 lần chiều cao
  dòng), "Kính gửi", "Căn cứ", câu mở đầu nội dung, dòng ngày; tối đa 4 dòng. Nhận "V.v", "Vv", "V/vX" và nhãn
  "Trích yếu:" / "T/y:" không có V/v.
- **Tên cơ quan** dừng ở dòng "Số" / "Kính gửi" / "Trích yếu" / "V/v" (kể cả khi OCR đọc sai thành "S6", số thiếu "/");
  bỏ dòng thân văn bản viết thường; tách quốc hiệu đọc sai.
- **Giữ tên viết hoa chữ đầu** ("Bộ Y Tế" trước đây bị cắt thành "Bộ Y").
- Nâng phiên bản pipeline lên `docops-vie-header-v5` để kết quả OCR lưu đệm cũ không bị dùng lại.
- Mutation (a)–(i) đều làm test FAIL.

Trên chính bộ 60 văn bản dùng để dò lỗi (VietOCR): tên loại 46→56/60, cơ quan 44→58/60, trích yếu 12→36/58.
**Con số này lạc quan** vì quy tắc được chỉnh trên chính bộ đó, nên phải đo lại ở bộ khác (mục 4.4 và 5).
Trên dữ liệu giả lập, quy tắc mới không làm kết quả kém đi ở bộ nào.

### 4.4. AI1e-đo: bộ kiểm định chưa từng dùng để chỉnh

Quy tắc được **commit trước** (`b31bf1b`, `3ee26bb`), rồi mới mở bộ kiểm định:

- 36 công văn cùng nguồn, 12 hồ sơ × 3 văn bản, chọn ngẫu nhiên với seed cố định trong 2620 PDF, không trùng 60 văn bản
  cũ (34 công văn, 2 công điện; trích yếu có ở 33/36).
- Đáp án lập như AI1d; người dùng soát và giữ nguyên 180/180 ô.
- Chấm cùng đáp án, cùng máy, code trước AI1e (`193243d`) và sau AI1e.

| Bộ đọc | Code | Tên loại | Số, ký hiệu | Ngày | Cơ quan | Trích yếu | Đúng cả 5 | p50 (giây/trang) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Tesseract | trước | 58,3% | 0,0% | 2,8% | 50,0% | 12,1% | 0/33 | 1,10 |
| Tesseract | sau | 77,8% | 0,0% | 2,8% | 69,4% | 30,3% | 0/33 | 1,18 |
| VietOCR | trước | 63,9% | 27,8% | 50,0% | 44,4% | 15,2% | 0/33 | 5,14 |
| **VietOCR** | **sau** | **88,9%** | 27,8% | 50,0% | **75,0%** | **57,6%** | **2/33** | 4,56 |

Đọc bảng:
- Mức tăng **giữ được** trên văn bản chưa thấy: trích yếu ×3,8, cơ quan +30,6 điểm, tên loại +25 điểm.
- Số ký hiệu và ngày không đổi, đúng dự kiến: lát này không sửa hai trường đó; lỗi ở đây là chữ số viết tay.
- Lỗi còn lại đã phân loại (tiền tố "Về việc" viết đầy đủ, tên cơ quan có chữ cuối viết thường bị cắt, dòng tiêu ngữ đọc
  sai, công điện). Nếu sửa tiếp thì cần thêm một bộ kiểm định mới nữa để đo trung thực.

---

## 5. Số liệu OCR cho báo cáo tổng: độ chính xác (CER, WER) và thời gian quét

Mục này gom số để chép vào báo cáo tổng. CER/WER tính lại từ `chi_tiet.csv` của các lượt đo ở mục 4.2 và 4.4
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
(chưa từng dùng để chỉnh quy tắc; mục 4.4)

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
- CER cơ quan trên ô có kết quả còn cao (31%) do vài ô lấy thừa cả dòng tiêu ngữ hoặc dòng "… điện:" (mục 4.4).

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

**Bảng 3. Bộ 60 công văn thật năm 1997 (mục 4.2, code trước AI1e; bộ này đã dùng để dò lỗi cho AI1e nên không đo lại
code sau)**

| Bộ đọc | Tên loại | Số, ký hiệu | Ngày | Cơ quan | Trích yếu | CER gộp | WER gộp |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tesseract (CER gộp) | 47,0% | 62,0% | 86,3% | 148,1% | 67,3% | 74,7% | 72,0% |
| VietOCR (CER gộp) | 23,8% | 55,0% | 36,0% | 104,5% | 42,7% | 46,9% | 47,4% |

Bộ 111 văn bản của dự án SoHoaOCR (đo ở lát OB1–OB3, trước phiên này) có CER TB theo trường ở `docs/ket-qua-ocr-sohoaocr.md`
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

---

## 6. Chạy thử demo hội đồng và sửa chỗ vấp (DM1)

Chạy lại toàn bộ bảng C của `docs/plans/kich-ban-demo-hoi-dong.md` trên Windows, dữ liệu giả lập
(`scripts/demo_data.py seed/serve`), VietOCR, ba tài khoản admin / nva (nhập) / nvb (kiểm).

**Kết quả:** mọi bước đạt.
- OCR đúng 6/6 ô ở cả 5 văn bản demo; mỗi bộ hồ sơ 4–10 giây.
- Check nhập đếm lỗi đúng (sửa 1 ô → "Trường lỗi 1/22, 4,55% → Đạt"), người nhập thấy ô bị sửa với giá trị cũ gạch ngang.
- Đóng gói 3 hồ sơ: cây `H99.12\2021\H99.12.2021.01`–`03`, SHA-256 khớp 5/5 file, `Metadata_NN-SIP.xlsx` lấy đúng
  giá trị người kiểm đã sửa, có biên bản bàn giao; khóa bàn giao chặn sửa.

**Chỗ vấp đã sửa:**

| # | Vấn đề | Sửa | File |
|---|---|---|---|
| 1 | Kiểm tra: mở file dưới cùng trước, lưu xong bấm "Hồ sơ tiếp theo" thì báo "Đã hết hồ sơ cần kiểm tra" dù file trên còn chờ | API `/api/review-next-submission` vòng lại đầu danh sách khi không còn mục phía sau (vẫn loại mục hiện tại và mục do chính người kiểm nhập) | `server/routers/submissions.py` |
| 2 | Tạo dự án xong, lời nhắc bảo vào "Mục lục hồ sơ", mục này đã bỏ từ lát MG1 | Lời nhắc chỉ tới Cài đặt dự án → Quy trình số hóa | `frontend/js/project_upload.js` |
| 3 | Tab Tổng quan của Quy trình ghi "x/y hồ sơ" nhưng thực ra đếm hộp | Ghi "hộp" | `frontend/js/project_workflow.js` |
| 4 | Người chỉ có quyền kiểm mở màn kiểm: ô "Dự án đang nhập" kẹt chữ "Đang tải dự án được giao" | Ẩn ô ở nhánh `check_id` của `initApp` và trong `initializeEmployeeProjectWorkspace` | `frontend/app.js`, `frontend/js/project_workspace.js` |
| 5 | Kịch bản demo cũ: còn bước Mục lục, cây bàn giao cũ chia VV/LD, dễ tick nhầm danh sách | Viết lại theo giao diện hiện tại, thêm lưu ý | `docs/plans/kich-ban-demo-hoi-dong.md` |

Số phiên bản script đã nâng: `project_upload.js` 1.12, `project_workflow.js` 1.24, `project_workspace.js` 1.10,
`app.js` 100.02.

**Test và mutation:**
- 2 test pytest mới cho nút "tiếp theo" (vòng lại; hết mục thì trả rỗng); assert mới trong 4 selfcheck.
- 6 mutation, mỗi cái làm test FAIL: (a) bỏ vòng lại, (b) bỏ loại mục hiện tại, (c) lời nhắc cũ, (d) nhãn "hồ sơ",
  (e) bỏ ẩn ô ở `project_workspace.js`, (f) bỏ ẩn ô ở `app.js`.
- Ghi chú trung thực: lần sửa đầu cho chỗ vấp số 4 đặt nhầm chỗ (màn kiểm không gọi hàm đó). Kiểm lại trên trình duyệt mới
  thấy, nên có thêm commit `56fc8e2`. Ba selfcheck ghim số phiên bản script cũ làm cổng báo KHÔNG ĐẠT ở lần chạy đầu,
  đã sửa ở `fe280d9`.

**Kiểm lại trên trình duyệt sau khi sửa** (bộ dữ liệu demo mới): nút "tiếp theo" sang được file phía trên; ô dự án ẩn
ở màn kiểm; tab Tổng quan ghi "0/1 hộp đã qua mọi bước". Lời nhắc sau khi tạo dự án chỉ được selfcheck kiểm, chưa xem
trên trình duyệt (cần hộp chọn thư mục, trình duyệt dùng để thử không mở được).

**Đã xem xét, không phải lỗi:** "phải bung dòng hồ sơ trước khi nộp": do thao tác bấm nhầm khi thử; chọn ô của dòng
đang thu gọn vẫn chọn đủ bản nhập.

**Quyết định nghiệp vụ:** khóa bàn giao không tự đổi trạng thái dự án sang "Hoàn thành"; giữ chọn tay (đã chốt
09/12/2026, ghi trong STATUS và kịch bản).

---

## 7. Kết quả cổng kiểm tra

Chạy trên commit code cuối, cây sạch:

```
Cổng chạy trên commit 56fc8e2 (cây sạch)
[ĐẠT] Cây đã commit trước khi chạy cổng đầy đủ
[ĐẠT] Tệp đóng băng không đổi
[ĐẠT] Migration không rỗng
[ĐẠT] Test không dùng engine toàn cục với create_all/drop_all
[ĐẠT] Dữ liệu mẫu thật không bị đưa vào Git
[ĐẠT] Luật chặn selfcheck nuốt lỗi
[ĐẠT] Selfcheck JS chỉ dùng module có sẵn của Node
[ĐẠT] Trang HTML không dán trùng, không nạp trùng script
[ĐẠT] Selfcheck JS (92 file)
[ĐẠT] Selfcheck JS chạy tới dòng kết thúc (treo thì hỏng)
[ĐẠT] pytest: 991 passed, 1 warning in 445.71s (0:07:25)
[ĐẠT] Test không ghi file vào thư mục repo

KẾT QUẢ CỔNG: ĐẠT
```

Hai commit sau đó (`718a74a` và commit chứa báo cáo này) chỉ sửa tài liệu.

---

## 8. Triển khai lên máy chủ thật sau khi gộp

Không có migration CSDL mới trong 12 commit này. Các bước (chi tiết ở `docs/plans/runbook-trien-khai.md`):

1. `git pull`, `pip install -r requirements.txt -r requirements-ocr.txt`.
2. `python scripts/download_ocr_models.py` (~242 MB vào `ocr_models\`, kiểm SHA-256).
3. Khởi động lại dịch vụ, rồi kiểm:
   `python -c "from server.services.document_ocr_service import image_engine; print(image_engine())"` phải in `vietocr`.
4. Không làm bước 2 thì máy chủ vẫn chạy bình thường bằng Tesseract (`OCR_ENGINE=auto`).

Mỗi PDF tốn 4–5 giây CPU (đo trên CPU 16 luồng). RAM của tiến trình máy chủ tăng khoảng 250 MB khi nạp mô hình và lên tới
khoảng 1,1 GB trong lúc đọc (mục 5, bảng 4); máy chủ thật nên dư ít nhất 1,5 GB RAM. Nên đo lại trên máy chủ thật sau khi triển khai.

---

## 9. Hạn chế, việc chưa làm, cần trưởng nhóm quyết

**Hạn chế cần nói rõ (báo cáo và trước hội đồng):**
- OCR là **gợi ý**: trên công văn thật, đúng cả 5 trường chỉ 2/33. Số và ngày viết tay là chỗ yếu nhất (27,8% / 50,0%).
- Số đo dựa trên đáp án lập bằng cách đọc nháp rồi người soát, có thể hơi nghiêng về bản nháp.
- Số trên dữ liệu giả lập đẹp hơn nhiều so với dữ liệu thật; khi trình bày nên dùng số của bộ kiểm định (mục 4.4 và 5).

**Chưa làm / chưa kiểm:**
- Chưa tập dượt demo trên laptop mang đi bằng Chrome/Edge (lần chạy thử dùng trình duyệt trong ứng dụng Claude, không mở
  được hộp chọn thư mục và vẽ khung PDF thành ô đen).
- Chưa triển khai bản này lên máy chủ thật.
- OB2b (đo Surya OCR) chưa chạy: không tải được bản dựng llama.cpp trên máy đo. Đây là đo so sánh, không phải chức năng.

**Cần quyết:**
1. Gộp nhánh này vào `main` và push.
2. Có làm tiếp vòng sửa quy tắc trích (tiền tố "Về việc", chữ cuối viết thường của tên cơ quan, công điện) không. Nếu
   làm thì cần thêm một bộ kiểm định mới để đo trung thực.

---

## 10. Cách tự kiểm nhanh

```
python scripts/gate.py --static
python -m pytest -q tests/test_review_workflow.py tests/test_vietocr_reader.py tests/test_ocr_eval.py
node tests/run_selfchecks.js
```

Thử giao diện (chi tiết bấm từng bước: `docs/plans/kich-ban-demo-hoi-dong.md`):

```
python scripts/demo_data.py seed <thư mục mới>
python scripts/demo_data.py serve <thư mục đó>
```

Ba điểm nên bấm thử: (1) nva xin hồ sơ ở dự án "DEMO – Phần lõi", bấm "Gợi ý cả hồ sơ" (VietOCR, vài giây);
(2) nva nộp, nvb mở file dưới cùng ở tab Hồ sơ cần kiểm tra, lưu rồi bấm "Hồ sơ tiếp theo": phải sang file phía trên;
(3) admin xem Quy trình số hóa → Tổng quan: ghi theo "hộp".
