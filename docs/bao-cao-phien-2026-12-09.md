# Báo cáo phiên làm việc 09/12/2026: OCR học sâu trong sản phẩm và chạy thử demo hội đồng

> Bản đầy đủ, đọc riêng được: `docs/bao-cao-truong-nhom-2026-12-09.md` (gộp file này và các bảng số liệu OCR).

Người đọc: trưởng nhóm, trước khi gộp vào `main`.
Phạm vi: 12 commit, từ `3fbd4b7` (AI1) tới `718a74a` (DM1), tính từ `origin/main` = `6dc273b`.
Tổng thay đổi: 45 file, +1542 / −145 dòng.
Cổng kiểm tra đầy đủ (`scripts/gate.py`) ĐẠT ở commit code cuối `56fc8e2`: 991 test Python, 92 selfcheck giao diện.

Bảng CER, WER và thời gian quét để chép vào báo cáo tổng: `docs/ocr-hoc-sau.md` mục 3.6.
Chi tiết từng lát nằm ở `docs/plans/STATUS.md` (mục "OCR học sâu trong sản phẩm" và "Chạy thử demo hội đồng").
Số đo OCR đầy đủ ở `docs/ocr-hoc-sau.md`. Báo cáo này tóm lại để đọc một lượt.

---

## 1. Tóm tắt cho người bận

1. **OCR gợi ý thông tin văn bản giờ chạy bằng mô hình học sâu ngay trong máy chủ** (dò dòng PP-OCRv5 + nhận dạng
   VietOCR, bản ONNX, chỉ cần CPU). Không có mô hình thì máy chủ tự quay về Tesseract như cũ.
2. **Đo trên công văn thật** (dữ liệu không rời máy nội bộ; báo cáo chỉ có số tổng hợp):
   VietOCR hơn Tesseract ở mọi trường. Sau khi sửa quy tắc trích (lát AI1e), trên một bộ kiểm định chưa từng dùng để chỉnh:
   tên loại 88,9%, cơ quan 75,0%, trích yếu 57,6%, ngày 50,0%, số ký hiệu 27,8%.
   Số và ngày viết tay vẫn là chỗ yếu, nên **OCR chỉ là gợi ý, người nhập phải soát từng ô** (giao diện đã tô viền vàng).
3. **Thời gian:** khoảng 4–5 giây mỗi PDF trên CPU 16 luồng; một bộ hồ sơ 2–5 văn bản ra gợi ý trong 4–10 giây.
4. **Chạy trọn kịch bản demo hội đồng trên Windows**: mọi bước đạt. Tìm và sửa 5 chỗ vấp giao diện (mục 5).
5. **Chưa push lên `main`**: nhánh này để trưởng nhóm đọc trước. Việc cần quyết ở mục 8.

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
**Con số này lạc quan** vì quy tắc được chỉnh trên chính bộ đó, nên phải đo lại ở bộ khác (mục 4.4).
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

## 5. Chạy thử demo hội đồng và sửa chỗ vấp (DM1)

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
- Ghi chú trung thực: lần sửa đầu cho mục 4 đặt nhầm chỗ (màn kiểm không gọi hàm đó). Kiểm lại trên trình duyệt mới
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

## 6. Kết quả cổng kiểm tra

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

## 7. Triển khai lên máy chủ thật sau khi gộp

Không có migration CSDL mới trong 12 commit này. Các bước (chi tiết ở `docs/plans/runbook-trien-khai.md`):

1. `git pull`, `pip install -r requirements.txt -r requirements-ocr.txt`.
2. `python scripts/download_ocr_models.py` (~242 MB vào `ocr_models\`, kiểm SHA-256).
3. Khởi động lại dịch vụ, rồi kiểm:
   `python -c "from server.services.document_ocr_service import image_engine; print(image_engine())"` phải in `vietocr`.
4. Không làm bước 2 thì máy chủ vẫn chạy bình thường bằng Tesseract (`OCR_ENGINE=auto`).

Mỗi PDF tốn 4–5 giây CPU (đo trên CPU 16 luồng). Lượng RAM khi nạp mô hình chưa đo; nên xem lại trên máy chủ thật sau khi triển khai.

---

## 8. Hạn chế, việc chưa làm, cần trưởng nhóm quyết

**Hạn chế cần nói rõ (báo cáo và trước hội đồng):**
- OCR là **gợi ý**: trên công văn thật, đúng cả 5 trường chỉ 2/33. Số và ngày viết tay là chỗ yếu nhất (27,8% / 50,0%).
- Số đo dựa trên đáp án lập bằng cách đọc nháp rồi người soát, có thể hơi nghiêng về bản nháp.
- Số trên dữ liệu giả lập đẹp hơn nhiều so với dữ liệu thật; khi trình bày nên dùng số của bộ kiểm định (mục 4.4).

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

## 9. Cách tự kiểm nhanh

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
