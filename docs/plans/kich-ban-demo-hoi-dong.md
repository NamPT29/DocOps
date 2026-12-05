# Kịch bản demo trước hội đồng và chuẩn bị laptop

Đã chạy thử toàn bộ luồng trên bản `main` ngày 05/12/2026 bằng trình duyệt tự động (máy Linux, dữ liệu giả lập).
Chưa chạy thử trên laptop Windows: làm phần "Tập dượt" ở cuối trước buổi bảo vệ ít nhất 1 ngày.

## A. Chuẩn bị laptop (làm trước 1–2 ngày)

Quy ước thư mục (đổi ổ đĩa tùy máy):

| Thư mục | Nội dung |
|---|---|
| `D:\DocOps` | Mã nguồn (nhánh `main`) |
| `D:\DocOpsDemo\csdl` | Dữ liệu demo do script dựng (CSDL SQLite, kho PDF, thư mục bàn giao) |
| `D:\DocOpsDemo\bo_A` | Bộ A: PDF giả lập do script tạo, kèm mục lục |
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

### A2. Biểu mẫu nhập liệu (bắt buộc, do lỗi đã biết)

Một số chỗ trong máy chủ đọc biểu mẫu ở `D:\DocOps\templates\` chứ không đọc thư mục dữ liệu demo.
Thiếu file này thì bước Kiểm duyệt báo lỗi "Không thể tự nhận diện biểu mẫu Excel". Chép một lần:

```
mkdir D:\DocOps\templates
copy D:\DocOps\docs\standards\Mau_Ho_So_Van_Ban.xlsx D:\DocOps\templates\
```

(`templates\` nằm trong .gitignore nên không ảnh hưởng Git.)

### A3. Dữ liệu demo dựng sẵn (bộ A, phần 1)

```
cd D:\DocOps
python scripts\demo_data.py seed D:\DocOpsDemo\csdl
```

Nhập một mật khẩu từ 12 ký tự, dùng chung cho 3 tài khoản: `admin` (Quản trị demo), `nva` (Nhân viên A, người nhập),
`nvb` (Nhân viên B, người kiểm tra). Script dựng 2 dự án:

- **DEMO – Đã bàn giao**: 1 hộp đã đi hết 4 bước, đã đóng gói và khóa. Dùng để cho xem kết quả cuối.
- **DEMO – Phần lõi**: hộp 1, 2 có mục lục, chưa có PDF; hộp 3 đã có PDF và đã giao cho Nhân viên A.

`seed` chỉ chạy trên thư mục mới. Muốn làm lại từ đầu thì dùng thư mục khác (ví dụ `D:\DocOpsDemo\csdl2`).

Chạy máy chủ (để cửa sổ này mở suốt buổi demo):

```
python scripts\demo_data.py serve D:\DocOpsDemo\csdl
```

Mở `http://127.0.0.1:8000`.

### A4. Bộ A, phần 2: PDF giả lập tiếng Việt để OCR

PDF trong dữ liệu dựng sẵn chỉ là chữ không dấu, OCR gợi ý kém. Tạo PDF ảnh văn bản hành chính giả lập (có đáp án):

```
python scripts\make_ocr_samples.py --out D:\DocOpsDemo\ocr --count 10 --seed 3
```

Xếp vào cấu trúc `<Thư mục gốc>\<Năm>\<Hộp>\<Hồ sơ>\*.pdf` (QC-16), ví dụ:

```
D:\DocOpsDemo\bo_A\PHONG_DEMO\2020\1\1\1.pdf   (chép từ ocr\pdf\vb_001.pdf)
D:\DocOpsDemo\bo_A\PHONG_DEMO\2020\1\1\2.pdf   (vb_002.pdf)
D:\DocOpsDemo\bo_A\PHONG_DEMO\2020\1\2\1.pdf   (vb_003.pdf)
D:\DocOpsDemo\bo_A\PHONG_DEMO\2020\2\3\1.pdf   (vb_004.pdf)
```

Làm mục lục `D:\DocOpsDemo\bo_A\muc_luc.xlsx` từ mẫu `docs\standards\Mau_Muc_luc_chinh_ly.xlsx`
(đọc sheet Huong_dan; điền sheet Muc_luc, mỗi dòng một hồ sơ). Với ví dụ trên là 3 dòng:

| Năm | Hộp số | Hồ sơ số | Tiêu đề hồ sơ | Số tờ |
|---|---|---|---|---|
| 2020 | 1 | 1 | Hồ sơ kế hoạch năm 2020 | 2 |
| 2020 | 1 | 2 | Hồ sơ công văn đi 2020 | 1 |
| 2020 | 2 | 3 | Hồ sơ báo cáo tổng kết 2020 | 1 |

(các cột bắt buộc khác như Mã phông, Tên phông, Mục lục số, Thời gian bắt đầu/kết thúc, Thời hạn bảo quản điền theo hướng dẫn trong mẫu).

### A5. Bộ B: tài liệu giống thật

Xếp theo đúng cấu trúc và quy tắc như bộ A, kèm mục lục riêng. Ba quy tắc dễ sai:

1. **Số hồ sơ không lặp lại trong cùng một năm, kể cả khác hộp.** Mã hồ sơ là `{Mã cơ quan}.{Năm}.{Số hồ sơ}`, không có số hộp.
   Hai hồ sơ cùng năm cùng số (dù khác hộp) bị Kế hoạch chuẩn hóa báo "Trùng mã hồ sơ" và không được đóng gói.
   Đánh số liên tục: hộp 1 có hồ sơ 1–3 thì hộp 2 bắt đầu từ 4.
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
| 3 | 2' | admin | **Thêm dự án** → chọn thư mục gốc (`PHONG_DEMO` hoặc thư mục bộ B) → Biểu mẫu `Mau_Ho_So_Van_Ban.xlsx` → Cấp hồ sơ **Cấp 2** → Cách tạo báo cáo **Mỗi PDF là một báo cáo** → tick Người nhập **Nhân viên A**, Người kiểm tra **Nhân viên B** → **Tạo dự án và tải PDF** | Tải cả cây thư mục một lần; tải lại chỉ gửi file mới/đổi (đối chiếu SHA-256). |
| 4 | 1' | admin | Dự án mới → Thao tác → **Chính sách dự án**: nhập **Mã cơ quan** (ví dụ `DEMO`) → **Lưu chính sách** | Mã cơ quan dùng ghép mã hồ sơ (QC-03); thiếu thì không chuẩn hóa được. |
| 5 | 2' | admin | Thao tác → **Mục lục chỉnh lý** → chọn file mục lục → **Xem trước** → **Xác nhận ghi** | Mục lục Excel là nguồn thông tin hồ sơ; hệ thống ghép với thư mục PDF theo Năm + Hộp + Hồ sơ, báo trước thêm/sửa/xóa. |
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

## C. Điểm vướng đã biết (gặp khi chạy thử 05/12/2026)

1. **Thêm / cập nhật PDF cho dự án có sẵn:** chọn thư mục xong màn hình không đổi. Phải bấm **Thêm dự án** để mở khung,
   rồi bấm **Cập nhật PDF cho dự án đã chọn**. Thư mục chọn phải đúng tên thư mục gốc lúc tạo dự án. Nên tránh bước này khi demo.
2. **Không chép biểu mẫu vào `D:\DocOps\templates\`** thì Kiểm duyệt báo lỗi (mục A2).
3. **Dữ liệu dựng sẵn "DEMO – Phần lõi" đánh số hồ sơ lại từ 1 trong mỗi hộp**, nên đóng gói dự án này chỉ chép được
   hồ sơ không trùng số (hộp 1 hồ sơ 1, 2 trùng mã với hộp 3 hồ sơ 1, 2). Đi trọn luồng tới đóng gói thì dùng dự án tạo mới (bước 3–13).
4. Tab **Hồ sơ đã nhập** gộp thư mục cùng đường dẫn của các dự án khác nhau (ví dụ `2020 / 1 / 1` của cả 2 dự án demo).
5. Bảng Tổng quan quy trình còn cột "Trả lại" (luôn 0; giữ cho dữ liệu cũ).

## D. Tập dượt (bắt buộc, trước 1 ngày)

1. Làm A1–A5 trên chính laptop sẽ mang đi.
2. Chạy hết bảng B một lượt trên thư mục `csdl` tập dượt, ghi lại chỗ vướng.
3. Dựng lại dữ liệu sạch cho buổi thật: `python scripts\demo_data.py seed D:\DocOpsDemo\csdl_that`, chạy `serve` trên thư mục đó.
4. Sáng hôm demo: mở máy chủ, đăng nhập thử 3 tài khoản rồi **Thoát**; tắt cập nhật Windows, thông báo, chế độ ngủ.
