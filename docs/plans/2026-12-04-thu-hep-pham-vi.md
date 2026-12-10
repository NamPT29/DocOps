# Thu hẹp phạm vi: giữ Nhập liệu, Check nhập, Thống kê, Bàn giao (quyết định 04/12/2026)

## Quyết định đã chốt với người dùng
1. XÓA HẲN code và test của các bước bị bỏ: Chỉnh lý (bước quy trình), Scan (Nộp S), Check scan, đối chiếu scan với mục lục, sổ giao nhận hồ sơ giấy.
2. Hồ sơ vào bước nhập liệu bằng luồng "Tạo dự án và tải PDF" có sẵn (project_upload_service), gán thẳng cho người nhập và người kiểm.
3. GIỮ: Nhập liệu, Check nhập (một vòng; vòng 2 đã bỏ ở TG18), Thống kê/tiến độ, Chuẩn hóa, Bàn giao (kể cả khóa sau bàn giao), OCR gợi ý 5 trường và Người ký (OB8, 10/12/2026), Quản lý dự án và phân công.
4. Thông tin cấp hồ sơ cho Chuẩn hóa và Bàn giao (tiêu đề, thời hạn bảo quản, mã phông, ký hiệu, thời gian, số tờ) vẫn lấy từ MỤC LỤC EXCEL (bảng `arrangement_dossiers`, mẫu QC-16). Vì vậy GIỮ: arrangement_catalog_parser, arrangement_catalog_service, router arrangement, arrangement_catalog.js, bảng `arrangement_*`. Mục lục không còn là một bước quy trình, chỉ là nguồn dữ liệu.

## Ghi nhận khi khảo sát
- `workflow_engine.STAGE_CATALOG` có 7 bước: arrangement, scan, scan_qc, data_entry, entry_qc, normalization, handover; engine đã hỗ trợ bật/tắt bước theo dự án.
- `normalization_plan_service` và `handover_package_service` đọc `arrangement_dossiers` (mã hồ sơ QC-03, đường dẫn QC-04, Metadata_HS). Không được xóa bảng này.
- Hộp "chờ scan" (placeholder_box_key) chỉ sinh ra khi nhập mục lục trước khi có scan: bỏ phần này ở lát T5.

## Các lát (mỗi lát một phiên mới, theo STATUS.md)
Thứ tự đã sửa ngày 04/12 khi làm T1: gỡ 3 bước khỏi engine trước thì backend Scan, demo, thống kê và mục lục
vỡ cùng lúc (chúng còn dùng khóa bước arrangement/scan/scan_qc và bảng case_scan_*). Vì vậy làm từ chỗ dùng
tới chỗ định nghĩa: xóa tính năng trước, gỡ engine và xóa bảng sau cùng.
1. T2 Xóa Scan và Check scan đầu-cuối: scan_ingestion_service, scan_check_service, scan_catalog_match_service,
   scan_repository, 5 route scan-packages, dọn gói kẹt lúc khởi động; điều kiện Check scan (BR-01 so khớp,
   BR-04 người scan) trong workflow_service; duyệt thư mục máy chủ chỉ còn Admin; project_scan_submit.js,
   hộp thoại Nộp S, nút Nộp S/Xem so khớp; demo không nộp gói scan; xóa test và selfcheck tương ứng.
   GIỮ models_scan và bảng case_scan_* vì thống kê còn đọc (xóa ở T1).
2. T3 Sổ giao nhận hồ sơ giấy: API/giao diện đã xóa từ TG1; chỉ còn model + bảng case_paper_handoffs, xóa ở migration T1.
3. T4 Giao diện còn lại của bước Chỉnh lý: nút Bắt đầu/Hoàn tất ở tab Việc của tôi (chữ "chỉnh lý trước scan" khi tạo dự án đi cùng T5).
4. T5 Mục lục: giữ/xóa hồ sơ theo "hộp đã có PDF" thay cho "hộp đã scan"; đổi chữ scan thành PDF. Hộp tạo từ mục lục trước khi có PDF (placeholder_box_key) VẪN GIỮ vì luồng "nhập mục lục trước, tải PDF sau" không cần bước Scan; bỏ hay không là việc của người dùng quyết. (07/12/2026 người dùng chọn BỎ: lát X1, migration 0023.)
5. T6 Thống kê: bỏ chỉ số scan (trang A4 scan, năng suất scan) ở project_dashboard, analytics, chấm công.
6. T1 Engine: bỏ arrangement, scan, scan_qc khỏi STAGE_CATALOG; migration mới xóa cấu hình, trạng thái, thành viên
   của 3 bước và xóa bảng case_scan_* (và bảng sổ giao nhận nếu T3 để lại); demo chỉ còn tải PDF + mục lục.
7. T7 Tài liệu, báo cáo, slide; chỉ cách kiểm tra trên web.

## Quy tắc mỗi lát
Schema 0001 đóng băng: dùng migration mới nâng HEAD_REVISION, chạy được SQLite và PostgreSQL, không import server.*. Test xóa dữ liệu có khóa ngoại phải chạy thêm với PRAGMA foreign_keys=ON. Gate phải in "KẾT QUẢ CỔNG: ĐẠT" trước khi push.
