# Đề xuất làm gọn giao diện cho người không rành công nghệ (CHỜ DUYỆT)

Rà ngày 05/12/2026 trên dữ liệu demo (Chromium, tài khoản admin, nva, nvb). Chưa sửa code phần nào trong tài liệu này.

Nguyên tắc:
- Người dùng chỉ cần đi theo 4 bước Nhập liệu → Check nhập → Chuẩn hóa → Bàn giao; mỗi màn hình chỉ hiện việc cần làm tiếp.
- Chức năng bị "bỏ" chỉ gỡ khỏi giao diện, giữ dữ liệu và API phía máy chủ: muốn bật lại thì làm được, không mất dữ liệu.
- Làm theo lát nhỏ, mỗi lát có test, gate ĐẠT, có bước kiểm trên web.

## Nhóm 1. Thêm dự án (chỗ dễ sai nhất)

| # | Hiện tại | Đề xuất |
|---|---|---|
| 1.1 | Ô "Cấp hồ sơ" mặc định **Cấp 1**. Thư mục `<Năm>\<Hộp>\<Hồ sơ>` mà để Cấp 1 thì cả năm thành **một hộp** (đã gặp khi thử bộ demo). Thêm 2 ô "Cách tạo báo cáo", "Cấp báo cáo" khó hiểu. | Hệ thống tự nhận cấu trúc `<Năm>\<Hộp>\<Hồ sơ>` (QC-16): tự chọn cấp Hộp, mỗi PDF một văn bản. 3 ô trên chuyển vào mục thu gọn "Tùy chọn nâng cao". |
| 1.2 | Mã cơ quan phải vào Thao tác → Chính sách dự án mới nhập được; quên thì tới lúc đóng gói mới báo thiếu. | Thêm ô "Mã cơ quan" ngay trong form Thêm dự án. |
| 1.3 | Dự án mới chưa bật quy trình: phải vào Quy trình số hóa → Cấu hình → tick 4 bước → Lưu. | Tạo dự án là bật sẵn đủ 4 bước. |
| 1.4 | Tạo xong, khung Thêm dự án vẫn mở với dữ liệu cũ. | Tạo xong đóng khung, báo "Việc tiếp theo: nhập mục lục, giao hộp". |
| 1.5 | Ô "Trạng thái" chọn tay (Mới / Đang tiến hành / Hoàn thành / Quá hạn), không gắn với quy trình: dự án đã bàn giao vẫn ghi "Đang tiến hành". | Trạng thái tự tính, chỉ hiển thị: Mới (chưa có PDF), Đang làm, Đã bàn giao (đã khóa). |

## Nhóm 2. Menu "Thao tác" của mỗi dự án: 17 mục → 12 mục (14 nếu giữ 2 nút xuất ở 3.1), xếp theo thứ tự công việc

| Nhóm | Mục sau khi gọn | Từ mục hiện tại |
|---|---|---|
| Chuẩn bị | Thêm / cập nhật PDF | giữ |
| | Mục lục hồ sơ | đổi tên "Mục lục chỉnh lý" |
| | Người tham gia | đổi tên "Quản lý nhân sự" |
| Làm việc | Quy trình số hóa (giao hộp, check nhập, chuyển bước) | giữ |
| | Xem hồ sơ đã nhập (có lọc: chờ duyệt / đã duyệt) | gộp "Hồ sơ hoàn chỉnh" + "Kiểm duyệt" |
| Bàn giao | Xem trước đóng gói (trước là Kế hoạch chuẩn hóa) · Đóng gói bàn giao · Tải biên bản · Khóa bàn giao | giữ |
| Khác | Cài đặt dự án · Quản lý / xóa PDF · Xóa dự án | "Cài đặt dự án" đổi tên từ "Chính sách dự án"; bỏ mã QC-xx/BR-xx khỏi nhãn |
| Bỏ khỏi menu | "Hộp cần xử lý" | đã có nút cùng tên trên đầu trang Dự án |
| | "Bảng tiến độ" | gần trùng Quy trình số hóa → Tổng quan và tab Thống kê |

## Nhóm 3. Bỏ hẳn khỏi giao diện (cần anh/chị quyết: có thể khách hàng còn dùng)

| # | Chức năng | Lý do đề xuất bỏ |
|---|---|---|
| 3.1 | "Xuất toàn bộ", "Chỉ xuất hồ sơ đã kiểm duyệt" (xuất Excel theo biểu mẫu, kiểu cũ) | Gói bàn giao đã có Metadata Excel; hai nút xuất làm người dùng phân vân nên bấm cái nào. |
| 3.2 | "Nhận dạng", "Nhận dạng lại PDF đang mở" ở màn nhập liệu (OCR theo vùng trên trình duyệt) | Chỉ chạy khi Admin đã vẽ vùng cho từng cột trong Biểu mẫu → Cấu hình; biểu mẫu demo chưa có vùng nên bấm là báo lỗi "Biểu mẫu chưa có vùng OCR". Giữ "Gợi ý thông tin văn bản" (OCR trên máy chủ, đã đo 23/30 văn bản đúng cả 5 trường), đổi tên thành "Tự đọc thông tin văn bản". Phương án nhẹ hơn: chỉ ẩn khi biểu mẫu chưa vẽ vùng. |
| 3.3 | Cột "Trả lại", "Làm lại" ở Quy trình số hóa → Tổng quan và Bảng tiến độ | Luôn bằng 0 vì thao tác Trả lại đã bỏ (lát T8). |
| 3.4 | Biểu mẫu → Cấu hình: tab "Nâng cao (JSON thô)", "Ghép chuỗi & Đồng bộ" | Thuần kỹ thuật; sửa sai làm hỏng biểu mẫu. Ẩn sau công tắc "Chế độ kỹ thuật". |

## Nhóm 4. Màn hình nhân viên

| # | Hiện tại | Đề xuất |
|---|---|---|
| 4.1 | Ô "Dự án đang nhập" mặc định mở **dự án đã bàn giao**, không còn việc. | Chỉ liệt kê dự án còn việc; mặc định dự án đầu tiên còn việc. |
| 4.2 | Người kiểm tra thấy cây thư mục "project › 1 › 2020 › 3" (chữ "project" và số mã dự án). | Hiện tên dự án: "DEMO – Phần lõi › 2020 › Hộp 3". |
| 4.3 | Tab "Hồ sơ đã nhập" gộp thư mục cùng đường dẫn của các dự án khác nhau; nhãn bị dính chữ "2020 / 1 / 12 bản nhập". | Tách theo dự án; nhãn "2020 / Hộp 1 / Hồ sơ 1 · 2 bản nhập". |

## Để sau (lớn, chưa đề xuất làm trước buổi bảo vệ)

- Gộp tab "Tổng quan" và "Thống kê" của Admin thành một màn hình.
- Trang "Bắt đầu nhanh" cho Admin: 5 bước có nút bấm thẳng (Thêm dự án → Mục lục → Giao hộp → Check nhập → Đóng gói).
