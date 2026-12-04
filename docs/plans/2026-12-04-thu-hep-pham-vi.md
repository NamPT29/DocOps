# Thu hẹp phạm vi: giữ Nhập liệu, Check nhập, Thống kê, Bàn giao (quyết định 04/12/2026)

## Quyết định đã chốt với người dùng
1. XÓA HẲN code và test của các bước bị bỏ: Chỉnh lý (bước quy trình), Scan (Nộp S), Check scan, đối chiếu scan với mục lục, sổ giao nhận hồ sơ giấy.
2. Hồ sơ vào bước nhập liệu bằng luồng "Tạo dự án và tải PDF" có sẵn (project_upload_service), gán thẳng cho người nhập và người kiểm.
3. GIỮ: Nhập liệu, Check nhập (vòng 1, vòng 2), Thống kê/tiến độ, Chuẩn hóa, Bàn giao (kể cả khóa sau bàn giao), OCR gợi ý 5 trường, Quản lý dự án và phân công.
4. Thông tin cấp hồ sơ cho Chuẩn hóa và Bàn giao (tiêu đề, thời hạn bảo quản, mã phông, ký hiệu, thời gian, số tờ) vẫn lấy từ MỤC LỤC EXCEL (bảng `arrangement_dossiers`, mẫu QC-16). Vì vậy GIỮ: arrangement_catalog_parser, arrangement_catalog_service, router arrangement, arrangement_catalog.js, bảng `arrangement_*`. Mục lục không còn là một bước quy trình, chỉ là nguồn dữ liệu.

## Ghi nhận khi khảo sát
- `workflow_engine.STAGE_CATALOG` có 7 bước: arrangement, scan, scan_qc, data_entry, entry_qc, normalization, handover; engine đã hỗ trợ bật/tắt bước theo dự án.
- `normalization_plan_service` và `handover_package_service` đọc `arrangement_dossiers` (mã hồ sơ QC-03, đường dẫn QC-04, Metadata_HS). Không được xóa bảng này.
- Hộp "chờ scan" (placeholder_box_key) chỉ sinh ra khi nhập mục lục trước khi có scan: bỏ phần này ở lát T5.

## Các lát (mỗi lát một phiên mới, theo STATUS.md)
- T1 Engine/quy trình: bỏ arrangement, scan, scan_qc khỏi STAGE_CATALOG; sửa workflow_service, review_workflow_service, workflow_repository, cấu hình bước theo dự án; migration dữ liệu xóa cấu hình/trạng thái của 3 bước; sửa test_workflow_engine, test_workflow_service.
- T2 Backend Scan: xóa scan_ingestion_service, scan_check_service, scan_catalog_match_service, scan_repository, các route scan-packages/check-view trong routers/projects.py, models_scan; migration xóa bảng case_scan_*; xóa test_scan_*.
- T3 Sổ giao nhận giấy: xóa models_paper, route, paper_handoff.js, test liên quan; migration xóa bảng.
- T4 Frontend: gỡ project_scan_submit.js, paper_handoff.js, tab Chỉnh lý/Nộp S/Check scan ở my_work và index.html; menu admin; xóa selfcheck tương ứng; nâng ?v=.
- T5 Mục lục: bỏ hộp chờ scan, đối chiếu scan; gọn project_upload_service, project_assignment_service, project_admin_service.
- T6 Thống kê: bỏ chỉ số các bước đã gỡ ở project_dashboard, analytics, chấm công.
- T7 Demo và tài liệu: sửa scripts/demo_data.py (không còn thư mục scan), design doc, báo cáo/slide; chỉ cách kiểm tra trên web.

## Quy tắc mỗi lát
Schema 0001 đóng băng: dùng migration mới nâng HEAD_REVISION, chạy được SQLite và PostgreSQL, không import server.*. Test xóa dữ liệu có khóa ngoại phải chạy thêm với PRAGMA foreign_keys=ON. Gate phải in "KẾT QUẢ CỔNG: ĐẠT" trước khi push.
