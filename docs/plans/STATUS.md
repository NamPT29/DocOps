# Trạng thái (cập nhật mỗi lát)
Cổng: python scripts/gate.py  (dùng --static để kiểm nhanh)
## Triển khai (nhánh claude/nice-hamilton-7pg8bk)
- [x] R1 scripts/preflight.py (chỉ đọc) + tests/test_preflight.py + docs/plans/runbook-trien-khai.md
- [x] R2 tests/test_migrations_postgres_offline.py (SQL PostgreSQL offline 0010 -> head); đã chạy thật 0001 -> 0014 trên PostgreSQL 16
- [x] R3 Runbook + test offline cập nhật cho 0015_entry_qc_round2; đã chạy thật hạ 0015 -> 0010 -> head trên PostgreSQL 16 (0 khác biệt)
- [x] R4 Cổng thêm luật: cổng đầy đủ phải chạy trên cây đã commit, test không sinh file trong repo, selfcheck chỉ dùng module có sẵn của Node, trang HTML không dán/nạp trùng; AGENTS.md thêm "Bài học từ review" và mẫu báo cáo
- [x] R5 Cổng coi selfcheck JS không in dòng cuối (OK/passed/ready) là hỏng, vì Node thoát mã 0 khi một lời hứa treo; tests/test_gate_rules.py
## Chấm công (nhánh claude/nice-hamilton-7pg8bk)
- [x] T1 Sheet "Chấm công theo ngày" trong mọi file Excel xuất (mỗi người mỗi ngày: số hàng đã nhập, đã duyệt)
## 4b Nộp S: sửa theo review c4e1a0f. Đặc tả sửa: docs/plans/4b-fix-checklist.md
- [x] L0 Công cụ (lát này). Model: Flash
- [x] L1 Migration 0011 viết tay + cô lập test khỏi DB dev + chuyển truy vấn vào repository. Model: Pro. Cổng phải hết lỗi tĩnh và 3 test đang fail.
- [x] L2 Logic dịch vụ (mục 3a-3h, 3k, 3l của checklist) kèm test hồi quy. Model: Pro
- [x] L3 Xử lý nền (try/except, total_files, bỏ vòng sleep), dọn gói kẹt khi khởi động. Model: Pro
- [x] L3b Sửa L3 theo review 3b3a8f3: gộp warning_flags, rollback + nạp lại gói khi lỗi DB (không kẹt 'processing'), đổi tên fail_stuck_processing_packages, bổ sung test hồi quy.
- [x] L4 Giao diện Nộp S + selfcheck JS chạy hàm. Model: Flash
- [x] L4b Sửa L4 theo review bd4a431: setTimeout bọc hàm (hết "Illegal invocation", poll chạy tiếp), scanSubmitErrorText cho detail {code,message}, scanSubmitCanSubmit xét available, giữ body.modal-open khi còn modal khác; project_scan_submit.js?v=1.01.
- [x] L5 Tài liệu: mục "Nộp S" trong design doc viết lại theo code (điều kiện + mã lỗi, khớp số hộp, người scan, phiên bản, xử lý nền, QC-06, giao diện); thêm 2 việc sau 10/10. Model: Flash
- [x] E1 Chặn Nộp S thư mục không có file nào (409 empty_folder)
## B0 Sửa khớp số hộp: case_key phân cấp ("phong01/0020") lấy nhầm số 1 thay vì 20
- [x] B0 Dùng box_number_of_case_key (thành phần cuối) thay vì dãy số đầu tiên; xóa nhánh ::muc-luc trong _extract_box_number; 3 test mới; cập nhật design doc.
## BR-01 so khớp mục lục + Check scan
- [x] B1a (dữ liệu + hàm so khớp)
- [x] B1b (nối vào xử lý nền + API)
- [x] B1c (sửa B1b: nối thẳng so khớp vào commit của gói)
- [x] B2a (chặn Đạt Check scan)
- [x] B2b (giao diện)
## BR-04: người check scan không được trùng người scan
- [x] B3 (chặn check scan trùng người scan)
## Check nhập hộp
- [x] C1a (model, service tính toán, API GET/POST round 1)
- [x] C1b (giao diện Check nhập hộp; sửa ở C1b-2)
- [x] C1c-1 (backend): hộp vượt ngưỡng BR-07 thì chặn bước sau, Admin duyệt kèm lý do.
- [x] C1c-1b (sửa lỗi C1c-1, gọn migration, refactor test)
- [x] C1c-1c (thêm test cổng, dọn code/comment)
- [x] C1b-2 (selfcheck báo lỗi đúng, Dự kiến theo would_pass, luật gate chặn selfcheck nuốt lỗi)
- [x] C2a (Check nhập vòng 2 - Chính sách & Lấy mẫu)
- [x] C2b (Check từng phiếu, chốt vòng 2, Admin duyệt)
- [x] C2c (Giao diện Admin vòng 2)
- [x] C2c-2 (sửa lưu chính sách 422, popup vòng 2 đọc đúng API)
- [x] C2d-1 (backend vòng 2: mở phiếu mẫu, xem PDF, đếm đúng, chặn bước sau)
- [x] C2d-1b (sửa C2d-1: status ok, mock settings, test gate + pdf, tự đánh giá chốt trùng)
- [x] C2d-2 (giao diện check phiếu mẫu vòng 2)
- [x] C2d-2b (dropdown trống không còn bị tính là sửa; backend chỉ ghi trường thay đổi)
- [x] C2d-2c (test dùng biểu mẫu thật; vòng 2 chỉ nhận trường đang hiện)
- [x] C2e (sửa ForeignKeyViolation trên PostgreSQL khi xóa dự án/phiếu có mẫu vòng 2)
- [x] C2f (dọn C2e: 403 trước 409 khi xóa phiếu đã lấy mẫu, bỏ code thừa)

## Trang Hành chính (C3)
- [x] C3a (Hành chính tự làm Nộp S, Check scan, Check nhập; API my-projects, my-work)
- [x] C3a-2 (Sửa lỗi logic C3a, phân loại tài khoản db)
- [x] C3b (tab Việc của tôi ở index.html: Chỉnh lý, Nộp S, Check scan)
- [x] C3b-2 (reviewer: sửa index.html dán trùng, tab cho người chỉ làm quy trình, my-work hộp chưa có người phụ trách, giờ VN)
- [x] C3b-3 (gộp C3b-2, test_f đủ ca, sửa tài liệu C3)
- [x] C3c (Check nhập vòng 1/2 cho người kiểm tra ở index.html; sửa giờ Check nhập lệch 7 tiếng)
- [x] E4 (giờ thông báo và nhật ký bước trả kèm múi giờ UTC, hết lệch 7 tiếng)
- [x] E3 (mở lại hộp thoại Nộp S khi đang xử lý)
- [x] E3-2 (sửa E3 theo review: mở hộp thoại TRƯỚC KHI theo dõi gói processing)
- [x] E3-3 (reviewer: code E3-2 đạt, thử trình duyệt bản cũ không mở được hộp thoại, bản mới mở sau 0,2 giây; viết lại test để 7/7 mutation bị bắt, điều 10 AGENTS nguyên văn, sửa dòng tài liệu sai)
- [x] E2 (reviewer làm thay: test đặt LOG_DIR sang thư mục tạm trong tests/conftest.py, hết ghi logs/ của repo; uploads/ đã sạch; tests/test_test_isolation.py bảo vệ)
- [x] E5 (người nhập: lưu hồ sơ mới cho file đã có hồ sơ báo 409 rõ ràng thay vì "không thuộc người dùng"; lời nhắn sau khi lưu nháp chỉ tab Hồ sơ đã nhập; dòng giải thích chữ gạch ngang/Đã nhập; submission.js v100.06)
## Bìa hồ sơ (nhánh claude/nice-hamilton-7pg8bk)
- [x] F1 Bìa dùng chung theo thư mục: GET /api/cover-data, bìa chỉ mang sang file cùng thư mục, sang thư mục khác nạp bìa đã lưu; chỉ hỏi đồng bộ khi bìa đổi; biểu mẫu ≤ 30 trường mở mọi nhóm; mẫu docs/standards/Mau_Ho_So_Van_Ban.xlsx + danh mục QC-14; form_renderer.js v101.02, submission.js v100.07
- [x] F2 apiCall xóa bộ nhớ đệm GET sau mọi lệnh ghi (từ điển vừa tạo không hiện, cấu hình mở lại thấy bản cũ); auth.js v102.05
## Chuẩn hóa và Bàn giao (nhánh claude/nice-hamilton-7pg8bk)
- [x] G1 Kế hoạch chuẩn hóa (chỉ đọc): GET /api/projects/{pid}/normalization-plan, Excel mã hồ sơ/mã văn bản/đường dẫn bàn giao QC-03/QC-04 + vấn đề từng file; menu dự án "Kế hoạch chuẩn hóa (Excel)"; project_reports.js v1.01, project_management.js v2.17
- [x] G2 Đóng gói bàn giao: POST/GET /api/projects/{pid}/handover-package, chép file theo kế hoạch G1 vào HANDOVER_DIR (kiểm SHA-256, chạy lại bỏ qua file đúng), Metadata_NN-SIP.xlsx + SHA256SUMS.txt + Nhat_ky_dong_goi.xlsx; khóa theo dự án; menu "Đóng gói bàn giao"; project_reports.js v1.02, project_management.js v2.18
- [x] G3 Biên bản bàn giao Bien_ban_ban_giao.docx tự sinh mỗi lần đóng gói (docx_writer.py, không thêm thư viện); GET /api/projects/{pid}/handover-package/report; menu "Tải biên bản bàn giao"; project_reports.js v1.03, project_management.js v2.19
## Đợt B (giao Antigravity, nhánh claude/charming-planck-b2k42f; đặc tả docs/plans/2026-10-08-dot-b-spec.md)
Làm lần lượt; lát trước được reviewer duyệt mới làm lát sau.
- [x] H1a Sổ giao nhận hồ sơ giấy 5 mốc (FR-ARR-02): CSDL + API + Excel, revision 0016_case_paper_handoffs
- [x] H1a-2 Sửa H1a theo review 15ab685: lỗi {code,message}, thời gian bắt buộc múi giờ, schema 422, quyền trước 404, số hộp theo case_key, test đủ ca
- [x] H1a-3 (reviewer) Excel sổ giao nhận đủ 18 cột: "Hộp" là số hộp theo case_key, có lại "Tên hộp" (prompt H1a-2 đếm nhầm 17); mục tài liệu H1 chép đúng; dọn STATUS
- [x] H1b (reviewer) Sổ giao nhận hồ sơ giấy: giao diện (modal #paperHandoffModal, chỉ mốc kế tiếp có nút Ghi, Xóa mốc cuối, giờ VN, lỗi trong modal, Tải Excel); paper_handoff.js v1.00, project_management.js v2.20, admin-page.js v7
- [x] D1 (reviewer) Bảng tiến độ dự án: API GET /api/projects/{pid}/dashboard (hộp theo bước, khối lượng, văn bản, 14 ngày giờ VN, dự kiến xong, người 7 ngày, định mức QC-10)
- [x] D2 (reviewer) Bảng tiến độ dự án: giao diện (3 ô số, bảng hạng mục, thanh 14 ngày, bảng người, Làm mới); project_dashboard.js v1.00, project_management.js v2.21, admin-page.js v8
- [x] R1 (reviewer) Đối soát R1–R4 (Excel, giả định reviewer, chờ BA): GET /api/projects/{pid}/reconciliation; menu "Đối soát R1–R4 (Excel)"; project_reports.js v1.04, project_management.js v2.22
- [x] K1a (reviewer) Khóa sửa hồ sơ sau bàn giao (thay G4): revision 0017_project_handover_lock, POST/DELETE /api/projects/{pid}/handover-lock, 423 project_handed_over ở mọi đường sửa hồ sơ, danh sách dự án có handover_locked_at
- [x] K1b (reviewer) Khóa sửa hồ sơ sau bàn giao: giao diện (menu Khóa/Mở khóa bàn giao, nhãn "Đã bàn giao", mở khóa bắt buộc lý do); project_reports.js v1.05, project_management.js v2.23; auth.js v102.06 (lỗi {code, message} hiện message)
- [x] P1a (reviewer) Chi trả theo sản lượng: đơn giá + bảng tạm tính (API, Excel), revision 0018_project_work_rates; GET/PUT /api/projects/{pid}/work-rates, GET /api/projects/{pid}/payroll-preview
- [x] P1b (reviewer) Chi trả theo sản lượng: giao diện (đơn giá, kỳ, xem tạm tính, Tải Excel); payroll.js v1.00, project_management.js v2.24, admin-page.js v9
- [x] P2 (reviewer) Chi trả: chốt kỳ, lưu kèm tham số, revision 0019_payroll_periods; POST/GET /api/projects/{pid}/payroll-periods, {id}.xlsx, DELETE kỳ mới nhất; payroll.js v1.01, admin-page.js v10
## Sửa lỗi giao hộp (phát hiện khi chạy demo tự động 05/11/2026)
- [x] G1 Giao hộp nhập liệu: service gọi workflow_repo.get_state (trước đây case_stage_state không tồn tại -> 500 khi dự án bật quy trình); tab "Hộp chờ giao nhập" đọc case_id và pdf_count đúng theo API ready-input-cases (trước đây caseItem.id -> 422, Số PDF luôn 0); project_workflow.js?v=1.10. Test: test_assign_case_input_with_workflow_requires_previous_stage_done, case_assignment_selfcheck.js render bảng và bấm Giao hộp.
- [x] G2 Xem trước mục lục: "N hồ sơ trong M hộp" đếm M trên mọi dòng có Hộp số hợp lệ (cùng phạm vi với N), không chỉ dòng không lỗi. Test: test_preview_counts_boxes_over_the_same_rows_as_dossiers.
- [x] G3 Check nhập vòng 1: "đã kiểm x/y" cùng đơn vị phiếu (y = số phiếu của hộp, như vòng 2), trước đây y = số biên bản nên hiện 6/3; nhãn "Phiếu đã kiểm / Phiếu lỗi"; project_entry_qc.js?v=1.07. Test: test_entry_qc_counts_reports_in_one_unit, project_entry_qc_selfcheck.js.
## Check scan xem trang và bôi trắng vết ghim (yêu cầu PM 05/11/2026; hành chính lương cứng, đơn giá scan để 0 trong Chi trả sản lượng, không sửa code)
- [x] CS1 Màn Check scan hai cột (chỉ đọc): cột trái hồ sơ/file (bìa đầu, thứ tự tự nhiên), nhãn số trang so với mục lục "cần Số tờ + 1 đến 2 x Số tờ + 1, có N" (Đủ/Thiếu/Thừa/Chưa đếm được/Không có trong mục lục), dấu ✓ file đã xem trong phiên; cột phải vẽ trang PDF bằng PDF.js, bấm tên hồ sơ để vuốt cả hồ sơ. GET /api/projects/{pid}/cases/{cid}/scan-packages/{pkg}/check-view và .../files/{file_id} (quyền như xem gói scan: admin, thành viên Scan/Check scan, không CTV; chặn gói khác hộp, file ngoài thư mục gói). Nút "Xem so khớp" mở màn này; project_scan_submit.js?v=1.06. Test: test_scan_check.py, project_scan_check_selfcheck.js.
- [x] CS2 Bôi trắng tự do vết ghim, ghi đè file gốc: nút "Bôi trắng vết ghim" trên mỗi trang, lớp phủ vẽ bằng chuột/cảm ứng, 3 cỡ bút, Hoàn tác nét, Hủy, Lưu trang; POST .../scan-packages/{pkg}/files/{file_id}/whiteout ghi nét trắng vào nội dung trang (ảnh scan giữ nguyên, không nén lại; tính đúng trang xoay và CropBox), ghi file tạm rồi thay file gốc, cập nhật sha256/file_size, ghi nhật ký server.audit.scan_whiteout. Chỉ khi Check scan của hộp Đang làm, trên gói mới nhất, người nhận hộp hoặc admin, không CTV, không khi đã khóa bàn giao; SHA-256 lúc mở phải khớp (409 nếu có người vừa lưu). Không giữ bản gốc dự phòng (PM chốt ghi đè). project_scan_submit.js?v=1.07. Test: test_scan_check.py, project_scan_check_selfcheck.js.

## Thu gọn phạm vi đồ án (yêu cầu PM 30/11/2026: giữ phần lõi Scan → Check scan → Nhập liệu → Check nhập liệu → Bàn giao)
- [x] TG1 Xóa code 4 phần phụ làm ngoài phần mềm vẫn được: Chi trả sản lượng (đơn giá, tạm tính, chốt kỳ), Sổ giao nhận hồ sơ giấy, Đối soát R1–R4, Thống kê nhân sự. Xóa router/service/repository/JS/test tương ứng; gỡ endpoint trong projects.py, auth.py, main.py; gỡ modal, bảng thống kê và mục menu trên admin.html/project_management.js/project_reports.js/auth.js. Giữ nguyên model, bảng và migration (case_paper_handoffs, project_work_rates, payroll_periods, payroll_lines; HEAD 0019) để CSDL đang chạy không lỗi. Chấm công (timesheet) giữ vì bảng tiến độ và bàn giao dùng. Khôi phục: lấy lại file từ commit 90f508a. admin-page.js?v=11, auth.js?v=102.07, project_management.js?v=2.25, project_reports.js?v=1.06.
- [x] TG2 Dọn code chết: xóa 12 hàm/phương thức không còn nơi nào gọi (arrangement_repository.dossier_count_for_case, project_assignment_repository.existing_assignment_counts, 4 phương thức project_workspace_repository, submission_repository.list_user_drafts, workflow_repository.count_cases, scan_repository.update_scan_package_match_result, project_manifest_service.project_relative_path_key, template_cache_service.clear_local/get_template_cache_metrics, release_info.release_payload), mô-đun submission_access_service.py và 6 import thừa; xóa trang nháp frontend/temp.html cùng temp-*.js/css và temp_page_csp_selfcheck.js (máy chủ vẫn chặn temp.html); gỡ node_modules (69 MB, gói cũ) khỏi Git, thêm vào .gitignore, cài lại pyright bằng npm install.
- [x] TG3 Script dựng dữ liệu demo scripts/demo_data.py: `seed <thư mục mới>` dựng vào SQLite riêng trong thư mục đó (không đụng CSDL thật) 3 tài khoản admin/nva/nvb và 2 dự án giả lập theo mẫu Mau_Ho_So_Van_Ban.xlsx: "DEMO – Phần lõi" (hộp 1 có sẵn thư mục scan chờ nộp trực tiếp, hồ sơ 3 thiếu trang, 1.pdf có vết đen để bôi trắng; hộp 2 đã scan, lệch mục lục thiếu hồ sơ 3; hộp 3 đã qua Check scan, đã tải PDF và giao Nhân viên A nhập) và "DEMO – Đã bàn giao" (1 hộp đi hết 7 bước, đã đóng gói có SHA256SUMS.txt, biên bản, đã khóa). `serve <thư mục>` chạy máy chủ trên dữ liệu đó. Đã chạy thử luồng demo bằng trình duyệt (nộp S, chặn tự kiểm, lệch mục lục, nhãn thiếu trang, nút bôi trắng, màn nhập liệu, nhãn Đã bàn giao). Test: test_demo_data.py (mutation: bỏ hồ sơ thiếu ở hộp 2, bỏ khóa bàn giao -> FAIL).
- [x] TG4 Giao diện nhập liệu dễ theo dõi (yêu cầu PM 02/12/2026, chỉ sửa hiển thị, không đổi logic lưu/nộp): PDF mở vừa bề ngang và ẩn cột ảnh thu nhỏ (`#view=FitH&navpanes=0` trên blob URL); cột danh sách tệp thu từ 5/12 xuống 26%, PDF 74%; nút và chữ phụ ở cột tệp nhỏ lại; dòng "Đã nhập x/y" phía trên danh sách (theo folder đang mở hoặc cả hàng chờ), huy hiệu folder ghi x/y, xanh khi nhập đủ; tệp đang mở có vạch vàng bên trái và chữ đậm; thanh Lưu nháp/Nộp duyệt/Bìa mới dính đáy cột biểu mẫu; thẻ dự án gọn và chiều cao khung tính theo màn hình để thanh nút luôn thấy được; biểu mẫu giảm khoảng trắng. Nâng index-page.css?v=1.02, windows-ui.css?v=12, pdf_handler.js?v=101.01 (admin.html dùng cùng bản). Đã chụp màn hình Playwright 1366x768 trên dữ liệu demo (bố cục, thanh nút, bộ đếm); Chromium headless không có trình xem PDF nên chưa xem được hiệu ứng FitH. Test: entry_layout_selfcheck.js (mutation: đếm mọi tệp là đã nhập, bỏ nhánh review_status, tiến độ folder tính cả hàng chờ, bỏ huy hiệu xanh, bỏ FitH, bỏ sticky, trả PDF về 58% -> FAIL).
- [x] TG4b Tăng chỗ cho PDF (PM phản hồi TG4: chữ trong PDF vẫn bé): màn rộng chia PDF 70% / biểu mẫu 30% (≥1400px: 72/28) thay cho 8/4 cột; cột tệp còn 22% phần trái; thêm nút "Ẩn danh sách tệp (PDF to)" trên khung PDF bật chế độ PDF toàn khung (ẩn cột tệp, nhớ lựa chọn trong trình duyệt, bộ nhớ bị chặn thì về mặc định) và tên tệp đang mở cạnh nút. Nâng index-page.css?v=1.03, windows-ui.css?v=13, pdf_handler.js?v=101.02, index-page.js?v=1.02; selfcheck đếm data-action 24→25. Đã chụp Playwright 1536x864 trên dữ liệu demo: khung PDF rộng 825px, chế độ toàn khung 1065px, tải lại trang vẫn giữ chế độ. Test: entry_layout_selfcheck.js mục 7–9 (mutation: nút không tắt được, không nhớ lựa chọn, bỏ try/catch khi đọc bộ nhớ, không hiện tên tệp, chế độ toàn khung không ẩn cột tệp, trả phần PDF về 66%, không nạp lại lựa chọn khi mở trang -> FAIL).
- [x] TG4c Cân đối toàn màn nhập (PM: "nhìn hơi thiếu cân đối, thân thiện nhất cho người nhập"): cột tệp gọn (Làm mới + Nhận dạng cùng một hàng, "Nhận dạng lại" thành liên kết nhỏ, chữ OCR và ghi chú gạch ngang ngắn lại), dòng "Đã nhập x/y" kèm thanh tiến độ xanh, dòng "Về danh sách folder" và dòng tệp gọn một hàng (tên dài cắt bằng dấu ba chấm, rê chuột xem đủ); thẻ dự án một hàng; thanh trên khung PDF và tiêu đề biểu mẫu cùng cao 42px để ba cột thẳng hàng; tiêu đề nhóm và trường nhập thấp hơn; thanh nút đáy: Lưu nháp to màu chính, "Bìa mới" thành nút phụ viền nhạt bên cạnh (bỏ d-grid vì !important phá flex); nút Làm mới sau khi tải giữ chữ "Làm mới". Không đổi logic lưu/nộp. Nâng index-page.css?v=1.04, windows-ui.css?v=14, pdf_handler.js?v=101.03. Đã chụp Playwright 1536x864 và 1366x768 trên dữ liệu demo. Test: entry_layout_selfcheck.js mục 10 và thanh tiến độ (mutation: không cập nhật thanh tiến độ, thanh luôn đầy, bỏ lớp dòng quay lại, trả d-grid, 2 nút xếp dọc, thẻ dự án 2 hàng -> FAIL).
- [x] TG4d Không cố định chiều cao màn nhập (PM: "để tôi kéo xuống xem được dài hơn"): màn rộng bỏ chiều cao cố định theo màn đầu; trang cuộn tự do, khung PDF + danh sách tệp ghim dưới thanh trên (top 68px) và cao 100vh − 104px (trừ thanh trên và khoảng đệm cuối trang để không bị đẩy lên khi cuộn hết); biểu mẫu bỏ thanh cuộn riêng, cuộn cùng trang; thanh Lưu nháp ghim đáy màn hình. index-page.css?v=1.05. Playwright 1536x864 trên dữ liệu demo: khung PDF 710px sau khi kéo xuống (trước 494px), thanh nút đáy luôn thấy. Test: entry_layout_selfcheck.js mục 11 (mutation: trả chiều cao cố định, bỏ top 68px, biểu mẫu lại cuộn riêng -> FAIL).
- [x] TG4e Sửa cổng TG4d và PDF mặc định rộng 100% khung (PM: "tỉ lệ mặc định 100% chiều ngang thay vì 50%"). (1) Cổng 153cae7 KHÔNG ĐẠT: dynamic_input_height_selfcheck đòi cột biểu mẫu overflow-y: auto + overflow-x: hidden; nay cột biểu mẫu cuộn cùng trang nên đổi thành overflow-x: clip (vẫn chặn cuộn ngang khi ô nhập giãn dài, không tạo vùng cuộn riêng nên thanh Lưu nháp vẫn ghim đáy màn hình), sửa selfcheck đó theo ý mới; test mục 11 chỉ xét khối màn rộng (mutation (c) trước còn sống vì khớp nhầm khối di động). (2) Chrome tính "vừa bề ngang" lúc cột ảnh thu nhỏ đang mở rồi không tính lại nên trang chỉ ~50–80% khung: mặc định ẩn thanh công cụ trình xem PDF (#toolbar=0&navpanes=0&view=FitH) để trang rộng 100% khung; nút "Hiện công cụ PDF" bật lại thanh công cụ (lật trang, xoay, tải về), nạp lại PDF bằng URL blob mới, nhớ lựa chọn trong trình duyệt; dòng gợi ý "Phóng to: Ctrl + lăn chuột". Nâng index-page.css?v=1.06, pdf_handler.js?v=101.04, index-page.js?v=1.03; selfcheck đếm data-action 25→26. Playwright: iframe nhận đúng tham số, bố cục thanh trên khung PDF đúng; Chromium headless không có trình xem PDF nên chưa xem được độ rộng trang thật. Test: entry_layout_selfcheck.js mục 5 (mutation: biểu mẫu lại cuộn riêng, mặc định không ẩn thanh công cụ, bật công cụ không tạo URL mới, không nhớ lựa chọn, bật công cụ không nạp lại PDF, bỏ try/catch khi đọc -> FAIL).
