# Kịch bản demo trước hội đồng và chuẩn bị laptop

Đã chạy thử toàn bộ luồng trên bản `main` ngày 05/12/2026 bằng trình duyệt tự động (máy Linux, dữ liệu giả lập).
Chưa chạy thử trên laptop Windows: làm phần "Tập dượt" ở cuối trước buổi bảo vệ ít nhất 1 ngày.

## A. Chuẩn bị laptop (làm trước 1–2 ngày)

Quy ước thư mục (đổi ổ đĩa tùy máy):

| Thư mục | Nội dung |
|---|---|
| `D:\DocOps` | Mã nguồn (nhánh `main`) |
| `D:\DocOpsDemo\csdl` | Dữ liệu demo do script dựng (CSDL SQLite, kho PDF, thư mục bàn giao) |
| `D:\DocOpsDemo\csdl\bo_tai_len` | Bộ A: PDF giả lập tiếng Việt kèm mục lục, script dựng sẵn để tải lên khi demo |
| `D:\DocOpsDemo\bo_B` | Bộ B: tài liệu giống thật có sẵn trên máy, kèm mục lục |

### A1. Mã nguồn và thư viện

```
cd D:\DocOps
git switch main
git pull --ff-only origin main
pip install -r requirements.txt
pip install -r requirements-ocr.txt
```

OCR cần thêm chương trình Tesseract cho Windows có dữ liệu tiếng Việt `vie`. Kiểm tra (phải thấy `vie` trong danh sách):

```
python -c "import tesserocr; print(tesserocr.get_languages())"
```

Nếu lệnh trên lỗi thì nút "Gợi ý thông tin văn bản" sẽ báo máy chủ chưa cài OCR (mã 503); phần khác vẫn chạy.
Khi đó demo nhập tay và nói OCR bằng số đo ở `docs/ket-qua-ocr.md` (23/30 văn bản đúng cả 5 trường).

### A2. Dữ liệu demo dựng sẵn

```
cd D:\DocOps
python scripts\demo_data.py seed D:\DocOpsDemo\csdl
```

Nhập một mật khẩu từ 12 ký tự, dùng chung cho 3 tài khoản: `admin` (Quản trị demo), `nva` (Nhân viên A, người nhập),
`nvb` (Nhân viên B, người kiểm tra). Script dựng 2 dự án:

- **DEMO – Đã bàn giao**: 1 hộp đã đi hết 4 bước, đã đóng gói và khóa. Dùng để cho xem kết quả cuối.
- **DEMO – Phần lõi**: hộp 1 (hồ sơ 1–3), hộp 2 (hồ sơ 4–6) có mục lục, chưa có PDF; hộp 3 (hồ sơ 7–8) đã có PDF
  và đã giao cho Nhân viên A. Số hồ sơ đánh liên tục trong năm nên đóng gói được trọn dự án.

Script dựng luôn bộ file tải lên (bộ A) trong `D:\DocOpsDemo\csdl\bo_tai_len`, xem mục A3.

`seed` chỉ chạy trên thư mục mới. Muốn làm lại từ đầu thì dùng thư mục khác (ví dụ `D:\DocOpsDemo\csdl2`).

Chạy máy chủ (để cửa sổ này mở suốt buổi demo):

```
python scripts\demo_data.py serve D:\DocOpsDemo\csdl
```

Mở `http://127.0.0.1:8000`.

### A3. Bộ A: bộ file tải lên dựng sẵn

Không phải xếp tay. Lệnh `seed` ở A2 tạo sẵn:

```
D:\DocOpsDemo\csdl\bo_tai_len\
  PHONG_DEMO\2021\1\1\1.pdf, 2.pdf     (hộp 1, hồ sơ 1)
  PHONG_DEMO\2021\1\2\1.pdf            (hộp 1, hồ sơ 2)
  PHONG_DEMO\2021\2\3\1.pdf            (hộp 2, hồ sơ 3)
  muc_luc_PHONG_DEMO.xlsx               (mục lục khớp 3 hồ sơ trên)
  DEMO_LOI\2020\1\1..3\1.pdf           (PDF cho hộp 1 của "DEMO – Phần lõi")
  HUONG_DAN.txt
```

PDF là ảnh văn bản hành chính tiếng Việt giả lập, OCR đọc được. Nếu cuối lệnh `seed` có dòng "Lưu ý: máy chưa có
Pillow/font tiếng Việt" thì PDF chỉ là chữ không dấu: chạy `pip install -r requirements-ocr.txt` rồi `seed` lại vào thư mục mới.

### A4. Bộ B: tài liệu giống thật

Xếp theo cấu trúc `<Thư mục gốc>\<Năm>\<Hộp>\<Hồ sơ>\*.pdf` (QC-16) như bộ A, kèm mục lục riêng làm từ mẫu
`docs\standards\Mau_Muc_luc_chinh_ly.xlsx` (đọc sheet Huong_dan; sheet Muc_luc mỗi dòng một hồ sơ). Ba quy tắc dễ sai:

1. **Số hồ sơ không lặp lại trong cùng một năm, kể cả khác hộp.** Mã hồ sơ là `{Mã cơ quan}.{Năm}.{Số hồ sơ}`, không có số hộp.
   Đánh số liên tục: hộp 1 có hồ sơ 1–3 thì hộp 2 bắt đầu từ 4. Từ lát N1, mục lục trùng số trong năm bị báo lỗi
   ngay khi bấm **Xem trước** ("Hồ sơ số … năm … đã có ở …") và không ghi được; sửa file rồi xem trước lại.
2. Tên thư mục Năm, Hộp, Hồ sơ phải khớp cột Năm, Hộp số, Hồ sơ số của mục lục (bù số 0 như `001` vẫn khớp `1`).
3. File bìa đặt tên có chữ `BIA` (ví dụ `BIA.pdf`): không tính là văn bản, chỉ bắt buộc các trường bìa.

Bảo mật: nếu là tài liệu thật của khách hàng thì phải được phép trước khi trình chiếu, ưu tiên bản đã che
thông tin cá nhân (SĐT, CCCD, số tài khoản). Không đưa bộ B vào Git; để ngoài `D:\DocOps` hoặc trong `samples_local\`.

Bản scan thật thường mờ, nghiêng hơn bộ giả lập: chạy thử OCR từng file trước buổi demo, chọn 3–4 file OCR tốt để nhập trực tiếp.

## B. Kịch bản demo (khoảng 20 phút)

Mở sẵn 2 trình duyệt khác nhau (ví dụ Chrome và Edge), hoặc 1 cửa sổ thường + 1 cửa sổ ẩn danh:
mỗi tài khoản chỉ đăng nhập được ở 1 trình duyệt. **Đổi tài khoản thì bấm "Thoát"**: tắt ngang trình duyệt có thể
làm tài khoản bị giữ phiên tới 30 phút.

| # | Thời gian | Ai | Làm gì trên màn hình | Nói gì |
|---|---|---|---|---|
| 0 | 1' | — | Slide quy trình | Bài toán số hóa lưu trữ; quy trình 4 bước: Nhập liệu → Check nhập liệu → Chuẩn hóa → Bàn giao. Chỉnh lý, scan làm ngoài phần mềm. |
| 1 | 2' | admin | Tab **Tổng quan**, tab **Dự án** | Danh sách dự án, tiến độ Nhập/Duyệt/PDF từng dự án. |
| 2 | 2' | admin | **DEMO – Đã bàn giao** → Thao tác → **Tải biên bản bàn giao**; mở thư mục `D:\DocOpsDemo\csdl\ban_giao\CSDL_SOHOA_DEMO_Da_ban_giao` | Kết quả cuối: cây thư mục theo QC-04, `Metadata_NN-SIP.xlsx`, `SHA256SUMS.txt`, biên bản Word. Dự án đã khóa sửa. |
| 3 | 2' | admin | **Thêm dự án** → chọn thư mục gốc (`csdl\bo_tai_len\PHONG_DEMO` hoặc thư mục bộ B) (hệ thống tự báo "4 PDF trong 2 hộp, 3 hồ sơ") → Biểu mẫu `Mau_Ho_So_Van_Ban.xlsx` → tick Người nhập **Nhân viên A**, Người kiểm tra **Nhân viên B** → **Tạo dự án và tải PDF** | Tải cả cây thư mục một lần; tải lại chỉ gửi file mới/đổi (đối chiếu SHA-256). |
| 4 | 1' | admin | Dự án mới → Thao tác → **Cài đặt dự án**: nhập **Mã cơ quan** (ví dụ `DEMO`) → **Lưu cài đặt** | Mã cơ quan dùng ghép mã hồ sơ (QC-03); thiếu thì không chuẩn hóa được. |
| 5 | 2' | admin | Thao tác → **Mục lục hồ sơ** → chọn file mục lục (`bo_tai_len\muc_luc_PHONG_DEMO.xlsx` hoặc của bộ B) → **Xem trước** → **Xác nhận ghi** | Mục lục Excel là nguồn thông tin hồ sơ; hệ thống ghép với thư mục PDF theo Năm + Hộp + Hồ sơ, báo trước thêm/sửa/xóa. |
| 6 | 1' | admin | Thao tác → **Quy trình số hóa** → tab **Cấu hình**: tick đủ 4 bước → **Lưu cấu hình quy trình**; tab **Hộp chờ giao nhập** → chọn Nhân viên A → **Giao hộp** (từng hộp) | Dự án mới chưa bật quy trình. Giao việc theo hộp. |
| 7 | 4' | nva | Đăng nhập trình duyệt 2 → chọn dự án ở "Dự án đang nhập" → mở thư mục hồ sơ → bấm PDF → **Gợi ý thông tin văn bản** → sửa nếu cần, điền "Người ký" → **Lưu nháp**; lặp cho các file của hộp | OCR tiếng Việt chạy trên máy chủ (dưới 1 giây/văn bản trên bộ giả lập), gợi ý 5 trường; người nhập kiểm lại trước khi lưu. |
| 8 | 1' | nva | Tab **Hồ sơ đã nhập** → tick ô từng thư mục hồ sơ → **Nộp duyệt** → **Thoát** | Chỉ nộp được cả hồ sơ; máy chủ chặn nộp lẻ khi hồ sơ còn bản nháp. |
| 9 | 2' | nvb | Đăng nhập → tab **Hồ sơ cần kiểm tra** → chọn thư mục hộp → **Kiểm tra/Sửa** → **Lưu kết quả kiểm tra**; lặp → **Thoát** | Người kiểm tra không tự duyệt bản của mình; trường bị sửa được tính lỗi. |
| 10 | 1' | admin | Quy trình số hóa → tab **Hồ sơ** → ô Check nhập liệu của hộp → **Check nhập** → **Chốt kết quả** | Tỷ lệ lỗi so với ngưỡng 5% (QC-08): Đạt thì hộp được chuyển bước. |
| 11 | 1' | admin | Cột Chuẩn hóa: **Bắt đầu** → **Hoàn tất**; cột Bàn giao: **Bắt đầu** → **Hoàn tất** | Hai bước cuối chỉ Admin thực hiện. |
| 12 | 1' | admin | Thao tác → **Kế hoạch chuẩn hóa (Excel)**, mở file tải về | Mã hồ sơ, mã văn bản, đường dẫn bàn giao dự kiến; hồ sơ có vấn đề được ghi rõ lý do. |
| 13 | 1' | admin | Thao tác → **Đóng gói bàn giao** → OK; mở `D:\DocOpsDemo\csdl\ban_giao\CSDL_SOHOA_<tên dự án>`; **Tải biên bản bàn giao**; **Khóa bàn giao** | Đóng gói chép file, tính SHA-256, xuất metadata và biên bản; khóa để không sửa sau bàn giao. |
| 14 | 1' | admin | Tab **Thống kê** | Tiến độ nhập liệu, sản lượng theo người, tỉ lệ lỗi. |

Dự phòng: bước nào hỏng trên bộ B thì quay sang dự án dựng sẵn (**DEMO – Phần lõi**: hộp 3 đã giao sẵn cho Nhân viên A,
nhập trực tiếp được; **DEMO – Đã bàn giao** cho xem kết quả cuối).

Nếu còn thời gian, cho xem tải bổ sung PDF: dòng **DEMO – Phần lõi** → Thao tác → **Thêm / cập nhật PDF** → chọn thư mục
`bo_tai_len\DEMO_LOI` → OK ở hộp thoại xác nhận. Hệ thống báo "3 PDF mới"; chọn lại lần nữa thì báo "0 PDF mới, 3 PDF đã có sẵn".

## C. Điểm vướng đã biết (gặp khi chạy thử 05/12/2026)

Đã sửa ngày 05/12/2026 (lát F1, F3, F-DEMO): Kiểm duyệt không còn cần chép biểu mẫu vào `D:\DocOps\templates\`;
"Thêm / cập nhật PDF" tự hỏi xác nhận rồi tải lên ngay sau khi chọn thư mục; dữ liệu dựng sẵn đánh số hồ sơ liên tục. Lát U1: Thêm dự án tự nhận cấp Hộp
(không còn phải chọn "Cấp 2"); U4: nhân viên chỉ thấy dự án còn nhập được; U3: bỏ cột "Trả lại", "Làm lại"; U2: menu Thao tác còn 14 mục xếp theo thứ tự công việc ("Mục lục chỉnh lý" đổi thành "Mục lục hồ sơ", "Chính sách dự án" thành "Cài đặt dự án", "Quản lý nhân sự" thành "Người tham gia", "Hồ sơ hoàn chỉnh" + "Kiểm duyệt" gộp thành "Xem hồ sơ đã nhập"); U5: biểu mẫu chưa vẽ vùng OCR thì ẩn nút "Nhận dạng" ("Gợi ý thông tin văn bản" vẫn còn); N1: mục lục trùng số hồ sơ trong năm bị chặn ngay lúc Xem trước.

Còn lại:

1. Tạo dự án xong, khung Thêm dự án vẫn mở với dữ liệu cũ: bấm lại nút **Thêm dự án** để đóng.
2. Tab **Hồ sơ đã nhập** gộp thư mục cùng đường dẫn của các dự án khác nhau (ví dụ `2020 / 1 / 1` của cả 2 dự án demo).

## D. Tập dượt (bắt buộc, trước 1 ngày)

1. Làm A1–A4 trên chính laptop sẽ mang đi.
2. Chạy hết bảng B một lượt trên thư mục `csdl` tập dượt, ghi lại chỗ vướng.
3. Dựng lại dữ liệu sạch cho buổi thật: `python scripts\demo_data.py seed D:\DocOpsDemo\csdl_that`, chạy `serve` trên thư mục đó.
4. Sáng hôm demo: mở máy chủ, đăng nhập thử 3 tài khoản rồi **Thoát**; tắt cập nhật Windows, thông báo, chế độ ngủ.
