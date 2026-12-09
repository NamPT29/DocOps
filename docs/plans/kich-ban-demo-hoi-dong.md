# Kịch bản demo trước hội đồng và chuẩn bị laptop

Đã chạy thử toàn bộ luồng ở mục C trên bản `main` ngày 05/12/2026 bằng trình duyệt tự động (máy Linux, dữ liệu giả lập),
bấm đúng các nút ghi trong bảng: từ tạo dự án tới khóa bàn giao mất khoảng 4 phút khi không thuyết trình.
Chạy lại lần 2 cùng ngày sau lát rà soát R1–R3 và đổi tên "Xem trước đóng gói (Excel)": 14 bước đều đạt, không lỗi JS.
07/12/2026 (lát XH9): bước 6–11 viết lại cho cách giao việc mới (nhân viên tự xin từng bộ hồ sơ; Chuẩn hóa, Bàn giao
theo cả dự án). Đã chạy thử trên trình duyệt tự động phần tự xin với dự án dựng sẵn "DEMO – Phần lõi": Nhân viên A bấm
"Xin hồ sơ mới" nhận bộ 07, nút tắt kèm lý do; sau khi bộ 07 nộp duyệt, Nhân viên B bấm "Xin hồ sơ để kiểm" nhận bộ 07 và thấy
nó ở tab "Việc của tôi" và "Hồ sơ cần kiểm tra"; không lỗi JS. **Chưa chạy lại cả bảng C** sau thay đổi này: làm ở phần "Tập dượt".
09/12/2026: chạy lại cả bảng C trên Windows (trình duyệt trong ứng dụng Claude, bản `main` sau AI1e, OCR VietOCR): mọi bước đạt.
Bảng C dưới đây đã sửa theo lần chạy này: bỏ bước Mục lục (lát MG1), cây bàn giao không còn chia theo thời hạn bảo quản,
và ghi rõ chỗ dễ vấp. Vẫn phải làm phần "Tập dượt" ở cuối trên chính laptop mang đi, trước buổi bảo vệ ít nhất 1 ngày.

Mọi dữ liệu demo là GIẢ LẬP, do script tự dựng: không cần (và không nên) dùng tài liệu thật của khách hàng.

## A. Chuẩn bị laptop (làm trước 1–2 ngày)

| Thư mục | Nội dung |
|---|---|
| `D:\DocOps` | Mã nguồn (nhánh `main`) |
| `D:\DocOpsDemo\csdl` | Dữ liệu demo do script dựng: CSDL SQLite, kho PDF, thư mục bàn giao |
| `D:\DocOpsDemo\csdl\bo_tai_len` | Bộ file dùng để tải lên khi demo (script dựng luôn, xem mục B) |

### A1. Mã nguồn và thư viện

```
cd D:\DocOps
git switch main
git pull --ff-only origin main
python -m pip install -r requirements.txt
python -m pip install -r requirements-ocr.txt
```

Dùng `python -m pip` (không gõ `pip` trơn) để chắc chắn cài vào đúng bản Python sẽ chạy máy chủ. Gói `tesserocr` trên
PyPI có bản dựng sẵn cho Windows 64-bit, Python 3.10–3.15, đã kèm Tesseract 5.5: KHÔNG cần cài chương trình Tesseract riêng.
Dữ liệu tiếng Việt `vie` có sẵn trong repo (`frontend\vendor\tesseract\lang\vie.traineddata.gz`), máy chủ tự nạp.
Kiểm tra (phải in dòng `tesseract 5.…` và `['vie']`):

```
python -c "import tesserocr; from server.services.document_ocr_service import model_directory; d = model_directory(); print(tesserocr.tesseract_version().splitlines()[0], tesserocr.get_languages(d.name))"
```

Không dùng `tesserocr.get_languages()` không đối số: lệnh đó xem thư mục ngôn ngữ mặc định của Tesseract, luôn trống
vì DocOps không dùng thư mục đó. Nếu `pip install` báo lỗi biên dịch (cần Visual C++/Tesseract) thì Python đang dùng
không phải bản 64-bit 3.10–3.15: kiểm bằng `python -c "import sys, platform; print(sys.version, platform.architecture()[0])"`.

Bộ đọc học sâu VietOCR (lát AI1; phần "tích hợp AI", số đo ở `docs/ocr-hoc-sau.md`): tải mô hình một lần (~242 MB, cần mạng)
rồi kiểm phải in `vietocr`. Không tải được thì máy chủ tự dùng Tesseract, demo vẫn chạy.

```
python scripts/download_ocr_models.py
python -c "from server.services.document_ocr_service import image_engine; print(image_engine())"
```

Mỗi lần gợi ý VietOCR mất khoảng 4–5 giây/trang trên laptop (Tesseract ~1 giây); khi demo nói trước để hội đồng không tưởng
máy treo, hoặc bấm "Gợi ý cả hồ sơ" từ đầu để các PDF sau đã đọc sẵn. Trạng thái ghi nguồn "mô hình học sâu VietOCR".

Nếu lệnh kiểm tra vẫn lỗi thì nút "Gợi ý thông tin văn bản" báo máy chủ chưa cài OCR (mã 503); phần khác vẫn chạy.
Khi đó nhập tay theo phiếu đáp án `bo_tai_len\dap_an_nhap_lieu.xlsx` và nói OCR bằng số đo ở `docs/ket-qua-ocr.md`.

### A2. Dựng dữ liệu demo

```
cd D:\DocOps
python scripts\demo_data.py seed D:\DocOpsDemo\csdl
```

Nhập một mật khẩu từ 12 ký tự, dùng chung cho 3 tài khoản: `admin` (Quản trị demo), `nva` (Nhân viên A, người nhập),
`nvb` (Nhân viên B, người kiểm tra). `seed` chỉ chạy trên thư mục mới; muốn làm lại từ đầu thì dùng thư mục khác
(ví dụ `D:\DocOpsDemo\csdl2`).

Cuối lệnh phải KHÔNG có dòng "Lưu ý: máy chưa có Pillow/font tiếng Việt". Nếu có thì PDF chỉ là chữ không dấu:
chạy `pip install -r requirements-ocr.txt` rồi `seed` lại vào thư mục mới.

Chạy máy chủ (để cửa sổ này mở suốt buổi demo), rồi mở `http://127.0.0.1:8000`:

```
python scripts\demo_data.py serve D:\DocOpsDemo\csdl
```

## B. Bộ dữ liệu demo

Một cơ quan giả cấp Bộ, khối Nhà nước: **Bộ Mẫu (giả lập)**, mã cơ quan **H99.12**, phông số `01`. Tên "Bộ Mẫu" không có
thật, ghi rõ giả lập để không bị hiểu là tài liệu của một Bộ thật. Văn bản là ảnh văn bản hành chính tiếng Việt theo
thể thức NĐ 30/2020/NĐ-CP (tên cơ quan một dòng "BỘ MẪU", quốc hiệu, số ký hiệu dạng `117/QĐ-BM` ngang dòng "Hà Nội, ngày…",
tên loại, trích yếu, chữ ký "Nguyễn Văn A" Bộ trưởng hoặc "Trần Thị B" KT. Bộ trưởng - Thứ trưởng), chân trang ghi
"DỮ LIỆU GIẢ LẬP". Ngày văn bản nằm trong khoảng thời gian
của hồ sơ; số hồ sơ đánh liên tục trong năm (QC-03, lát N1).

### B1. Dựng sẵn trong hệ thống

| Dự án | Năm | Trạng thái | Dùng để |
|---|---|---|---|
| **DEMO – Đã bàn giao** | 2019 | 1 hộp, 1 hồ sơ, 2 văn bản đã nhập đúng, đã duyệt, chuẩn hóa, đóng gói và **khóa** | Cho xem kết quả cuối (thư mục bàn giao, metadata, biên bản) |
| **DEMO – Phần lõi** | 2020 | Hộp 3 (hồ sơ 7–8) đã có PDF và mục lục, **chưa giao bộ nào, chưa nhập** (nhân viên tự xin); hộp 1 (hồ sơ 1–3), hộp 2 (hồ sơ 4–6) chưa tải PDF nên chưa có trong dự án (mục lục chỉ nhận hộp đã có PDF) | Dự phòng: Nhân viên A bấm "Xin hồ sơ mới" rồi nhập ngay, không cần tạo dự án; cho xem tải bổ sung PDF |

### B2. Bộ file tải lên: `D:\DocOpsDemo\csdl\bo_tai_len`

```
PHONG_BO_MAU\2021\001\01\01.pdf, 02.pdf   hộp 1, hồ sơ 1
PHONG_BO_MAU\2021\001\02\01.pdf, 02.pdf   hộp 1, hồ sơ 2
PHONG_BO_MAU\2021\002\03\01.pdf           hộp 2, hồ sơ 3
muc_luc_PHONG_BO_MAU.xlsx                 mục lục đúng, khớp 3 hồ sơ trên
muc_luc_CO_LOI.xlsx                          mục lục cố ý sai (2 lỗi)
dap_an_nhap_lieu.xlsx                        đáp án từng ô biểu mẫu cho mỗi PDF
DEMO_LOI\2020\001\01..03\*.pdf               5 PDF cho hộp 1 của "DEMO – Phần lõi"
HUONG_DAN.txt                                tóm tắt bộ file và các bước chính
```

Ba hồ sơ năm 2021 (khớp `muc_luc_PHONG_BO_MAU.xlsx`):

| Hộp | HS | Tiêu đề hồ sơ | Thời gian | THBQ | Văn bản (số tờ) |
|---|---|---|---|---|---|
| 1 | 1 | Kế hoạch, báo cáo công tác văn thư, lưu trữ năm 2021 | 09/01–20/03/2021 | 02 | Kế hoạch 19/KH-BM; Báo cáo 53/BC-BM (2) |
| 1 | 2 | Hồ sơ thành lập tổ công tác số hóa tài liệu năm 2021 | 16/04–02/06/2021 | 01 | Tờ trình 22/TTr-BM; Quyết định 117/QĐ-BM (2) |
| 2 | 3 | Công văn trao đổi về số hóa tài liệu lưu trữ năm 2021 | 23/07/2021 | 02 | Công văn 231/BM-VP (1) |

Hai file mục lục vẫn được dựng nhưng từ lát MG1 (08/12/2026) bảng C không dùng tới, vì khung việc của dự án không còn mục
"Mục lục hồ sơ". Ghi lại để biết nội dung nếu hội đồng hỏi:
`muc_luc_CO_LOI.xlsx` giống mục lục đúng nhưng có 2 lỗi người làm mục lục hay mắc; bấm Xem trước sẽ thấy:

- Dòng 3, cột **Thời gian kết thúc**: "Ngày không tồn tại trong lịch." (ghi 31/02/2021).
- Dòng 4, cột **Hồ sơ số**: "Hồ sơ số 1 năm 2021 đã có ở dòng 2 (Hộp số 1). Số hồ sơ đánh liên tục trong năm,
  không đánh lại từ 1 ở mỗi hộp." (hộp 2 đánh lại từ 1).

`dap_an_nhap_lieu.xlsx` có 2 sheet (PHONG_BO_MAU, DEMO_LOI), mỗi dòng một PDF, mỗi cột một ô của biểu mẫu
`Mau_Ho_So_Van_Ban.xlsx`. Dùng để đối chiếu khi OCR gợi ý, hoặc để nhập tay nếu máy không có OCR.

## C. Kịch bản demo (khoảng 25 phút)

Mở sẵn 2 trình duyệt khác nhau (ví dụ Chrome và Edge), hoặc 1 cửa sổ thường + 1 cửa sổ ẩn danh:
mỗi tài khoản chỉ đăng nhập được ở 1 trình duyệt. **Đổi tài khoản thì bấm "Thoát"**: tắt ngang trình duyệt có thể
làm tài khoản bị giữ phiên tới 30 phút. Mở sẵn thư mục `D:\DocOpsDemo\csdl\bo_tai_len` trong File Explorer.

| # | Thời gian | Ai | Làm gì trên màn hình | Nói gì |
|---|---|---|---|---|
| 0 | 1' | — | Slide quy trình | Bài toán số hóa lưu trữ; quy trình 4 bước: Nhập liệu → Check nhập liệu → Chuẩn hóa → Bàn giao. Chỉnh lý, scan làm ngoài phần mềm. |
| 1 | 1' | admin | Tab **Tổng quan**, tab **Dự án** | Danh sách dự án, tiến độ Nhập/Duyệt/PDF từng dự án. |
| 2 | 2' | admin | Tab **Dự án** → bấm dòng **DEMO – Đã bàn giao** (khung việc mở ngay dưới dòng) → **Tải biên bản bàn giao**; mở `D:\DocOpsDemo\csdl\ban_giao\CSDL_SOHOA_DEMO_Da_ban_giao` | Kết quả cuối: cây thư mục `H99.12\2019\H99.12.2019.01` (Mã cơ quan › Năm › Mã hồ sơ), `Metadata_NN-SIP.xlsx`, `SHA256SUMS.txt`, biên bản Word. Dự án đã khóa sửa. |
| 3 | 2' | admin | **Thêm dự án** → Thư mục gốc: chọn `bo_tai_len\PHONG_BO_MAU` (trình duyệt hỏi có cho tải lên không: đồng ý). Hệ thống báo "5 PDF trong 2 hộp, 3 hồ sơ (Năm › Hộp › Hồ sơ)". Tên dự án: `Số hóa phông Bộ Mẫu 2021` → Biểu mẫu `Mau_Ho_So_Van_Ban.xlsx` → ở mục **3. Người nhập** tick **nva**, ở mục **4. Người kiểm tra** tick **nvb** (hai danh sách giống nhau, đừng tick nhầm) → **Tạo dự án và tải PDF** → chờ thông báo "Đã tạo dự án … Hoàn tất: 5 PDF mới" | Tải cả cây thư mục một lần; hệ thống tự nhận Năm › Hộp › Hồ sơ. Tải lại chỉ gửi file mới/đổi (đối chiếu SHA-256). |
| 4 | 1' | admin | Hộp thông báo "Đã tạo dự án …" → OK (khung Thêm dự án tự đóng). Bấm dòng dự án mới (mở khung việc: 1. Chuẩn bị, 2. Làm việc, 3. Bàn giao, Khác) → **Cài đặt dự án** → tab Mã cơ quan và quy chuẩn: Mã cơ quan `H99.12` → **Lưu cài đặt** (thấy "Đã lưu cài đặt dự án.") | Mọi việc của dự án ở một chỗ, xếp theo thứ tự làm. Mã cơ quan dùng ghép mã hồ sơ `H99.12.2021.01` (QC-03); thiếu thì không chuẩn hóa được. Tab Người tham gia đổi người nhập/kiểm tra. |
| 5 | — | — | (Bỏ từ lát MG1, 08/12/2026: đóng gói không cần mục lục, khung việc không còn mục "Mục lục hồ sơ".) | Mã hồ sơ ghép từ Mã cơ quan + Năm thư mục + số hồ sơ, nên chỉ cần Mã cơ quan ở bước 4. |
| 6 | 1' | admin | **Quy trình số hóa** → tab **Cấu hình**: Nhập liệu, Check nhập liệu đã tick sẵn và không bỏ được (bắt buộc); tick thêm Chuẩn hóa, Bàn giao → **Lưu cấu hình quy trình**. Tab **Tổng quan** đếm theo **hộp** (2 hộp); tab **Hồ sơ chờ giao** đếm theo bộ hồ sơ: 3 dòng chưa giao (Hộp 001 / Hồ sơ 01, 02; Hộp 002 / Hồ sơ 03); **không bấm Giao** → đóng | Hệ thống không tự chia và Admin không cần giao: nhân viên tự xin từng bộ hồ sơ (mỗi lần 1 bộ, theo Năm → Hộp → Hồ sơ), mỗi bộ có hạn riêng tính từ lúc nhận. Admin vẫn giao tay / thu hồi được khi cần; bộ quá hạn hiện ở nút **Hồ sơ cần xử lý** (trang Dự án). |
| 7 | 4' | nva | Trình duyệt 2, đăng nhập `nva` → "Dự án đang nhập" chọn dự án mới: khung "Bộ hồ sơ đang giữ" ghi "Bạn chưa giữ bộ hồ sơ nào. Còn 3 bộ chờ nhập", cột trái chưa có tài liệu → **Xin hồ sơ mới** → báo đã nhận bộ Hồ sơ 01 (2 PDF); nút tắt, dòng trạng thái ghi "Nộp duyệt xong 1 bộ hồ sơ đang giữ rồi mới xin bộ mới: …"; cột trái hiện thư mục `01` → bấm `01.pdf` → **Gợi ý cả hồ sơ** (quét trước mọi PDF chưa nhập của thư mục, VietOCR khoảng 4–5 giây/PDF trên laptop: bấm xong vừa nói vừa chờ; PDF đang mở được điền ngay 6 ô: Tên cơ quan, Số, Ký hiệu, Ngày ký, Thể loại, Trích yếu; PDF khác hiện bóng đèn) → điền **Người ký** (tên dưới chữ ký cuối trang, ví dụ Nguyễn Văn A) → **Lưu nháp** → bấm `02.pdf` (6 ô đã điền sẵn) → kiểm, điền Người ký → **Lưu nháp**. Từng PDF lẻ vẫn dùng được **Gợi ý thông tin văn bản** | Nhân viên tự lấy việc, mỗi lần một bộ hồ sơ trọn vẹn. OCR học sâu VietOCR chạy trên máy chủ, chỉ dùng CPU, khoảng 4–5 giây/văn bản; một lần bấm gợi ý cả hồ sơ, nhưng không tự lưu: người nhập kiểm lại từng PDF trước khi lưu. Phần Bìa không bắt buộc với văn bản (đáp án đủ ô có trong `dap_an_nhap_lieu.xlsx`). |
| 8 | 3' | nva | Tab **Hồ sơ đã nhập** → tick dòng `<tên dự án> › 2021 / 001 / 01` → **Nộp duyệt** (2 văn bản) → quay lại tab nhập liệu: bộ 01 chuyển xuống "Lịch sử", nút **Xin hồ sơ mới** bật lại → bấm, nhận Hồ sơ 02 → nhập, nộp như trên; rồi xin Hồ sơ 03 (làm nhanh) → **Thoát** | Chỉ giữ một bộ chưa nộp: nộp duyệt xong mới xin tiếp. Chỉ nộp được cả hồ sơ; máy chủ chặn nộp lẻ khi hồ sơ còn bản nháp. |
| 9 | 2' | nvb | Đăng nhập `nvb` → tab **Việc của tôi** → chọn dự án mới: dòng "Còn 3 bộ hồ sơ đã nhập xong chờ kiểm." → **Xin hồ sơ để kiểm** → báo đã nhận bộ Hồ sơ 01 để kiểm (2 PDF); bảng có dòng bộ 01 "Chưa kiểm xong PDF (đã kiểm 0/2 PDF)", nút tắt kèm lý do → tab **Hồ sơ cần kiểm tra** → trong cây thư mục, dưới tên dự án › `2021` bấm `001` (dòng "Người nhập: nva · 2 tài liệu") → **Kiểm tra/Sửa** từng dòng (cửa sổ hẹp thì kéo bảng sang phải mới thấy cột Thao tác; trong màn kiểm, **Hồ sơ tiếp theo** đi hết các file còn chờ, kể cả file ở trên) → **Lưu kết quả kiểm tra** (file chuyển "Chờ người nhập xác nhận", vẫn nằm trong danh sách với nút **Xem** đến khi chốt bộ) | Người kiểm tra cũng tự xin, chỉ nhận bộ đã nhập xong và không nhận bộ do chính mình nhập; ô nào bị sửa được tính là lỗi nhập liệu. |
| 10 | 2' | nvb | Tab **Việc của tôi** → dòng bộ 01 "Kiểm xong, chờ chốt Check nhập" → **Check nhập** → **Chốt kết quả** (Đạt, tỷ lệ lỗi 0% nếu không sửa ô nào) → **Xin hồ sơ để kiểm** lần nữa → bộ 02: kiểm, chốt; rồi bộ 03 → **Thoát** | Check nhập tính theo từng bộ hồ sơ, tỷ lệ lỗi so với ngưỡng 5% (QC-08); chốt xong bộ đang kiểm mới xin bộ mới. |
| 10b | 1' | nva | Đăng nhập `nva` → chọn dự án: khung "Bộ hồ sơ đang giữ" có bộ 01–03 ghi "Check nhập: Đạt … rồi bấm \"Xác nhận cả bộ\"" → bấm **Xác nhận cả bộ** từng bộ (OK ở hộp hỏi) → bộ chuyển xuống "Lịch sử" → **Thoát** | Kiểm xong mọi file chờ người nhập xác nhận; người nhập xác nhận cả bộ một lần, cả bộ đạt lẫn không đạt. Bộ không đạt: giá trị nhập sai hiện gạch ngang, giá trị người kiểm sửa tô sáng. Chưa xác nhận thì không xin được bộ mới và Admin chưa chạy được Chuẩn hóa. |
| 11 | 1' | admin | **Quy trình số hóa** → tab **Tổng quan** → khung "Chuẩn hóa, Bàn giao (cả dự án)": Chuẩn hóa **Bắt đầu** → **Hoàn tất**; Bàn giao **Bắt đầu** → **Hoàn tất** | Hai bước cuối làm theo cả dự án, chỉ Admin thực hiện; chỉ bắt đầu được khi mọi bộ hồ sơ đã qua Check nhập (chưa đủ thì khung ghi rõ còn bộ nào). |
| 12 | 1' | admin | Nhóm 3. Bàn giao → **Xem trước đóng gói (Excel)**, mở file tải về | Mã hồ sơ `H99.12.2021.01`–`03`, mã văn bản, đường dẫn bàn giao dự kiến; 5 file sẵn sàng; hồ sơ có vấn đề được ghi rõ lý do. |
| 13 | 2' | admin | **Đóng gói bàn giao** → OK; mở `D:\DocOpsDemo\csdl\ban_giao\CSDL_SOHOA_So_hoa_phong_Bo_Mau_2021`; **Tải biên bản bàn giao**; **Khóa bàn giao** (hộp xác nhận, rồi ô ghi chú: để trống hoặc ghi số biên bản) | Cây `H99.12\2021\H99.12.2021.01`–`03`, mỗi văn bản một PDF `H99.12.2021.01.0000001.pdf`; đóng gói chép file, tính SHA-256 (`SHA256SUMS.txt`), xuất `Metadata_NN-SIP.xlsx` (lấy giá trị người kiểm đã sửa) và biên bản; khóa để không sửa sau bàn giao. Ô Trạng thái của dự án không tự đổi khi khóa: chọn **Hoàn thành** bằng tay nếu muốn. |
| 14 | 1' | admin | Tab **Thống kê** | Tiến độ nhập liệu, sản lượng theo người (bộ đang giữ, quá hạn), tỉ lệ lỗi. |

Nếu còn thời gian, cho xem tải bổ sung PDF: bấm dòng **DEMO – Phần lõi** → **PDF của dự án** → **Tải thêm / cập nhật PDF** → chọn thư mục
`bo_tai_len\DEMO_LOI` → OK ở hộp thoại xác nhận. Hệ thống báo "Hoàn tất: 5 PDF mới, 0 PDF đã có sẵn" và khung PDF tự đóng;
bấm lại **PDF của dự án** → **Tải thêm / cập nhật PDF** → chọn lại `DEMO_LOI` thì báo "Hoàn tất: không có PDF mới, 5 PDF đã có sẵn".

## D. Dự phòng và điểm vướng đã biết

Dự phòng:

- Bước 3–6 hỏng: dùng dự án dựng sẵn **DEMO – Phần lõi** (hộp 3 năm 2020, hồ sơ 7–8, chưa giao: Nhân viên A, B tự xin) để làm
  tiếp từ bước 7; **DEMO – Đã bàn giao** cho xem kết quả cuối.
- OCR không chạy (mã 503) hoặc gợi ý sai: nhập tay theo `dap_an_nhap_lieu.xlsx`.

Điểm vướng còn lại:

1. (Khi máy chưa tải mô hình VietOCR và chạy Tesseract) OCR có thể đọc nhầm chữ `S` đứng ngay sau dấu `/` trong ký hiệu (ví dụ `231/SNV` thành `231/5NV`), khi đó công văn
   mất luôn tên loại và trích yếu. Bộ demo dùng ký hiệu `…-BM`, công văn `BM-VP` nên không gặp (test tự động OCR mọi văn
   bản dùng trong demo, đều đúng); với tài liệu thật cần nhắc người nhập kiểm lại ô Ký hiệu. Khi thử ký hiệu `TTr-BMA`,
   OCR có lần đọc thành `TT-BMA` (mất chữ r), nên demo dùng `BM`.
2. VietOCR hay nhầm dấu hỏi thành dấu sắc ("chỉnh lý" thành "chính lý"), nên tổ công tác trong dữ liệu demo là "số hóa tài liệu"
   (lát AI1b). Test tự động OCR mọi văn bản demo bằng VietOCR: 18/18 đúng cả 5 trường.
3. (09/12/2026) Trình duyệt trong ứng dụng Claude không mở được hộp chọn thư mục của Windows và có thể vẽ khung PDF
   thành ô đen: demo bằng Chrome/Edge thật.
4. (09/12/2026) Muốn cho thấy Check nhập đếm lỗi: ở bước 9 sửa một ô (ví dụ thêm chữ vào Trích yếu), bộ đó ra
   "Trường lỗi 1/22, 4,55% → Đạt"; ở bước 10b người nhập thấy "01.pdf (1 ô đã sửa)", giá trị cũ gạch ngang, giá trị mới tô sáng.

Đã sửa trước đó (lát F1, F3, F-DEMO, U1–U5, N1, V1, V2): Kiểm duyệt không còn cần chép biểu mẫu vào `templates\`; "Thêm / cập
nhật PDF" tự hỏi xác nhận rồi tải lên ngay; Thêm dự án tự nhận cấp Hộp; nhân viên chỉ thấy dự án còn nhập được; bỏ cột
"Trả lại", "Làm lại"; bỏ menu Thao tác: bấm dòng dự án mở khung việc 11 mục (gộp PDF, gộp Người tham gia vào Cài đặt, gộp 2 nút xuất thành "Xuất Excel"); ẩn nút "Nhận dạng" khi biểu mẫu chưa vẽ vùng OCR; mục lục trùng số hồ
sơ trong năm bị chặn ngay lúc Xem trước; tạo dự án xong khung Thêm dự án tự đóng; cây "Hồ sơ cần kiểm tra" và tab
"Hồ sơ đã nhập" hiện tên dự án, không gộp lẫn thư mục cùng đường dẫn của hai dự án.

## E. Tập dượt (bắt buộc, trước 1 ngày)

1. Làm A1–A2 trên chính laptop sẽ mang đi; kiểm có `vie` và không có dòng "Lưu ý" khi `seed`.
2. Chạy hết bảng C một lượt trên thư mục `csdl` tập dượt, ghi lại chỗ vướng. Kiểm riêng ở bước 7: bấm PDF thấy văn
   bản hiện ở khung giữa, OCR điền đủ 6 ô.
3. Dựng lại dữ liệu sạch cho buổi thật: `python scripts\demo_data.py seed D:\DocOpsDemo\csdl_that`, chạy `serve` trên thư mục đó.
4. Sáng hôm demo: mở máy chủ, đăng nhập thử 3 tài khoản rồi **Thoát**; tắt cập nhật Windows, thông báo, chế độ ngủ.
