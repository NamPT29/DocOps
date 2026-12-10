# Hướng dẫn triển khai bản mới lên máy chủ (R1)

Áp dụng cho máy chủ chạy từ mã nguồn bằng `host_server.bat` (Windows, PostgreSQL, Caddy).
Viết theo mã thật: `host_server.bat`, `host_console.py`, `server/settings.py`,
`server/migration_runner.py`, `scripts/migrate_database.py`, `scripts/preflight.py`.
Không ghi giá trị thật (mật khẩu, đường dẫn khách hàng) vào tài liệu này.

**Điều quan trọng nhất:** `host_console.py` TỰ ÁP MIGRATION mỗi lần khởi động
(`upgrade_database(..., adopt_existing=True)`). Vì vậy phải sao lưu CSDL (bước 2)
TRƯỚC khi khởi động bản mới lần đầu. Không có bước "chạy thử mà chưa đổi CSDL".

**Bản trước lát PG1 (07/12/2026) không nâng được PostgreSQL qua 0022:** báo
`value too long for type character varying(32)` vì mã revision `0023_remove_catalog_placeholder_boxes`
dài 37 ký tự mà Alembic tạo cột `alembic_version.version_num` VARCHAR(32). Lỗi xảy ra trong một giao dịch
nên CSDL vẫn ở 0022, không mất dữ liệu. Từ PG1, `upgrade_database` tự nới cột lên VARCHAR(64) trước khi nâng.
Máy chủ đã gặp lỗi này: cập nhật mã nguồn tới bản có PG1, sao lưu (bước 2), rồi khởi động lại.

**Migration 0021_remove_scan_stages (thu hẹp phạm vi 04/12/2026) XÓA DỮ LIỆU không lấy lại được:**
cấu hình, thành viên, trạng thái, nhật ký của ba bước Chỉnh lý, Scan, Check scan; bảng gói scan
(case_scan_packages, case_scan_files) và sổ giao nhận hồ sơ giấy (case_paper_handoffs). Hạ về 0020
chỉ tạo lại bảng rỗng. Muốn giữ dữ liệu cũ thì khôi phục từ file sao lưu bước 2.

**Migration 0022_remove_export_profile (05/12/2026)** xóa cột `project_policies.export_profile`
(chuẩn xuất NN-SIP/DANG-HD40; khối Đảng đã bỏ). Giá trị cột này chưa từng có tác dụng: đóng gói
luôn xuất NN-SIP. Các cài đặt khác của dự án (mã cơ quan, ký hiệu, ngưỡng lỗi, hạn hộp) giữ nguyên.

**Migration 0023_remove_catalog_placeholder_boxes (07/12/2026) XÓA DỮ LIỆU không lấy lại được:**
bỏ luồng "nhập mục lục trước, tải PDF sau" (lát X1). Mọi hộp "Chờ PDF" (khóa bắt đầu bằng
`::muc-luc/`) chưa có PDF bị xóa cùng các dòng mục lục, trạng thái quy trình, phân công gắn với
nó. Hạ về 0022 không khôi phục. Sau khi nâng: tải PDF của các hộp đó rồi nhập lại file mục lục.
Kiểm trước khi nâng xem có hộp nào như vậy không:
`select project_id, case_key from project_cases where case_key like '::muc-luc/%';`

**Giao việc theo bộ hồ sơ (từ lát XH2, 07/12/2026): phân công hộp làm trước khi cập nhật HẾT HIỆU LỰC** (D8,
người dùng duyệt: không chuyển dữ liệu). Sau khi cập nhật, ai nhập / ai kiểm một PDF lấy theo bộ hồ sơ chứa PDF;
hộp đã giao từ trước thành "chưa giao": nhân viên KHÔNG còn thấy PDF của hộp đó (bản nhập đã có giữ nguyên).
Từ XH3 Admin giao lại TỪNG BỘ HỒ SƠ, cả người nhập lẫn người kiểm: Quy trình số hóa → tab "Hồ sơ chờ giao"; hệ thống
không tự chia (kể cả khi tải PDF hay Lưu người tham gia); từ XH4 nhân viên tự xin. Danh sách hộp đang giao trước khi
cập nhật (để giao lại):
`select project_id, case_key, assigned_input_user_id, assigned_reviewer_user_id from project_cases
 where assigned_input_user_id is not null or assigned_reviewer_user_id is not null order by project_id, case_key;`

**Migration 0024_remove_unused_tables (07/12/2026) XÓA DỮ LIỆU không lấy lại được** của các tính năng đã bỏ
(lát X2): bảng chi trả (`project_work_rates`, `payroll_periods`, `payroll_lines`), check nhập vòng 2
(`case_entry_qc_samplings`, `case_entry_qc_sample_items`), thông báo (`notifications`, `notification_recipients`),
nhập thư mục máy chủ (`server_folder_import_jobs`, `server_folder_import_reviewers`), thành viên bước
(`project_stage_members`), bảng cũ `tasks`, `user_capabilities`; 5 cột của `project_policies` (`sample_rate_percent`,
`entry_qc_round2_enabled`, `bad_paper_factor`, `overtime_factor`, `sunday_factor`). Hạ về 0023 chỉ tạo lại bảng/cột rỗng.

## 1. Chuẩn bị máy

1. Dừng bản đang chạy: đóng cửa sổ "SỐ HÓA • HOST SERVER" (hoặc Ctrl+C trong cửa sổ đó).
   Không để người dùng thao tác trong lúc triển khai.
2. Lấy mã mới về thư mục dự án (git pull đúng nhánh/commit được bàn giao). Ghi lại mã commit
   cũ để quay lại nếu cần: `git rev-parse HEAD` trước khi pull.
3. Cài thư viện: `pip install -r requirements.txt` (gồm `pypdf` cho đóng gói bàn giao).
   Muốn bật OCR gợi ý thông tin văn bản thì cài thêm `pip install -r requirements-ocr.txt`
   (cần Tesseract và dữ liệu tiếng Việt `vie`); thiếu thì nút OCR báo 503, phần khác vẫn chạy.
   Tùy chọn (lát OB5): đọc lại số và ngày viết tay bằng VietOCR. Chép thư mục mô hình VietOCR ONNX
   (vgg_encoder.onnx, vgg_encoder.onnx.data, vgg_decoder.onnx, vocab.json; khoảng 150 MB, không nằm trong Git,
   SHA-256 ở docs/ket-qua-ocr-sohoaocr.md) lên máy chủ rồi đặt biến môi trường `DOCOPS_VIETOCR_DIR=<thư mục đó>`
   và khởi động lại. Không đặt, hoặc thiếu file, thì OCR chạy Tesseract như cũ (nhật ký ghi một cảnh báo khi nạp lỗi).
   Cách đọc của từng dự án chọn trong Cài đặt dự án, mục "Cách đọc OCR gợi ý": ưu tiên lớp chữ PDF (mặc định)
   hoặc luôn đọc ảnh.
   Có thể ghi biến này vào `.env` (ví dụ `DOCOPS_VIETOCR_DIR=D:\DocOps\samples_local\vietocr-onnx`); `pip install onnxruntime`
   phải chạy trong đúng môi trường Python của máy chủ (ví dụ `.venv`). Kiểm:
   `python -c "import server.settings; from server.services import vietocr_service as v; print(v.line_reader() is not None)"`
   phải in `True`.
   Gợi ý Người ký (lát OB8) chạy cùng OCR, không cần cài thêm: đọc khối chữ ký trang 1–3 bằng Tesseract, khớp với tên
   Người ký đã nhập trong cùng dự án (cách khớp và số đo ở docs/ket-qua-ocr-sohoaocr.md, mục "Người ký").
4. Kiểm file `.env` ở thư mục dự án (biến môi trường của Windows thắng `.env`). Các biến cần có:

   | Biến | Ghi chú |
   |---|---|
   | `DATABASE_URL` | Dạng `postgresql+psycopg://<user>:<mật khẩu>@<máy>:5432/<tên CSDL>` |
   | `SECRET_KEY` | Tối thiểu 32 byte, giữ cố định giữa các lần khởi động |
   | `DOCUMENT_SOURCE_ROOT` | Thư mục gốc trên máy chủ mà Admin được duyệt để nhập PDF ("Thư mục máy chủ"); chỉ nhận thư mục nằm bên trong |
   | `PORT` | `host_console.py` mặc định 80. Caddy (cổng 80) chuyển tiếp tới `127.0.0.1:8000`, nên khi chạy qua Caddy đặt `PORT=8000` |
   | `HOST` | Mặc định `0.0.0.0`. Khi chỉ cho truy cập qua Caddy có thể đặt `127.0.0.1` |
   | `APP_ENV` | `production` cho chạy thật. Khi đó bắt buộc thêm `PDF_STORAGE_PATH`, `TEMPLATE_STORAGE_PATH`, `EXPORT_WORK_DIR`, và nếu đặt `REDIS_URL` thì phải là `rediss://` |
   | `PUBLIC_HOSTNAME` | Tên miền cho Caddy (xem `Caddyfile`) |
   | `HANDOVER_DIR` | Thư mục nhận gói bàn giao (Đóng gói, G2). Không đặt thì dùng thư mục `handover` cạnh `PDF_STORAGE_PATH`. Cần chỗ trống bằng dung lượng PDF của dự án; nên trỏ sang ổ dữ liệu lớn |

## 2. Sao lưu PostgreSQL (bắt buộc, trước khi khởi động bản mới)

Lưu file sao lưu NGOÀI thư mục dự án (không để trong repo), ví dụ ổ dữ liệu riêng.

```bat
pg_dump -F c -h 127.0.0.1 -U <user> -d <tên CSDL> -f <thư mục sao lưu>\docops_<YYYYMMDD_HHMM>.dump
```

Kiểm file sao lưu đọc được và ghi lại trạng thái hiện tại:

```bat
pg_restore -l <file .dump> | more
psql -h 127.0.0.1 -U <user> -d <tên CSDL> -c "\dt"
psql -h 127.0.0.1 -U <user> -d <tên CSDL> -c "select version_num from alembic_version"
```

Ghi lại `version_num` hiện tại (ví dụ `0010_case_input_assignment`) vào sổ triển khai.

## 3. Chạy kiểm tra trước (preflight)

```bat
python scripts/preflight.py
```

Chỉ đọc, không sửa gì, không in mật khẩu. Dòng cuối phải là `KẾT QUẢ PREFLIGHT: ĐẠT`.

| Dòng | Xử lý |
|---|---|
| `[LỖI] pypdf` | Chạy lại `pip install -r requirements.txt` |
| `[LỖI] DATABASE_URL` / `[LỖI] Kết nối CSDL` | Kiểm dịch vụ PostgreSQL và `DATABASE_URL` trong `.env` |
| `[LỖI] SECRET_KEY` | Đặt khóa ≥ 32 byte (không đổi khóa đang dùng nếu đã có) |
| `[LỖI] DOCUMENT_SOURCE_ROOT` | Tạo thư mục hoặc sửa đường dẫn; tài khoản chạy dịch vụ phải đọc được |
| `[CẢNH BÁO] Migration: đang ở …` | Bình thường khi lên bản mới: bản mới sẽ tự nâng CSDL khi khởi động. Chỉ tiếp tục khi đã có file sao lưu ở bước 2 |
| `[LỖI] Migration: revision lạ …` | CSDL thuộc bản mã mới hơn mã đang có. Dừng lại, kiểm commit đã pull |
| `[CẢNH BÁO] Cổng: … đang có chương trình khác` | Bản cũ còn chạy, hoặc `PORT` trùng cổng của Caddy (80) |
| `[CẢNH BÁO] Dung lượng trống` | Ổ chứa tài liệu còn dưới 5 GB; dọn trước khi tải PDF lên |

## 4. Nâng CSDL

Hai cách, chọn một:

- **Tự động:** khởi động ở bước 5; cửa sổ host in dòng
  `Database migration: <cũ> -> 0026_project_stage_states` (hoặc revision mới nhất của bản bàn giao).
- **Chạy riêng để xem kết quả trước:** `python scripts/migrate_database.py`. In ra
  `Database upgraded: <cũ> -> <mới>`.

Nếu thấy `KHÔNG THỂ MIGRATE DATABASE` thì dừng, không thử lại nhiều lần, chuyển sang bước 7.

Kiểm sau khi nâng: chạy lại `python scripts/preflight.py`, dòng `Migration` phải là `[ĐẠT]`.
Hoặc trong psql: `select version_num from alembic_version` phải là `0026_project_stage_states`;
`\dt` phải thấy `case_entry_qc_results` và KHÔNG còn `case_scan_packages`, `case_scan_files`,
`case_paper_handoffs` (0021 đã xóa); `\d project_policies` không còn cột `export_profile` (0022);
`select count(*) from project_cases where case_key like '::muc-luc/%'` chỉ còn hộp đã có PDF (0023), thường là 0;
`\dt` không còn `notifications`, `tasks`, `payroll_periods`, `project_stage_members` (0024);
`\dt` có `dossier_assignments`, `dossier_entry_qc_results` (0025, rỗng: không chuyển phân công theo hộp cũ sang)
và `\d project_assignment_history` có cột `folder_key` (trống ở các dòng cũ). 0025 chỉ thêm bảng/cột, không xóa
hay sửa dữ liệu; hạ về 0024 thì mất dữ liệu trong hai bảng và cột này.
`\dt` có `project_stage_states`, `project_stage_events` (0026): Chuẩn hóa / Bàn giao theo cả dự án, tính từ trạng thái
các hộp cũ (mọi hộp Xong -> Xong; có hộp đang làm / xong -> Đang làm; còn lại Chờ). Dòng cũ trong `case_stage_states` giữ nguyên;
hạ về 0025 thì mất hai bảng mới (trạng thái theo hộp cũ vẫn còn).

## 5. Khởi động

Chạy `host_server.bat` ở thư mục dự án. Tệp này:
1. kiểm kết nối PostgreSQL theo `DATABASE_URL`;
2. bật Caddy ở cổng 80 nếu chưa chạy;
3. chạy `host_console.py` (tự áp migration, rồi khởi động máy chủ ứng dụng).

Không đóng cửa sổ host trong suốt thời gian làm việc.

## 6. Kiểm tra sau triển khai (khoảng 10 phút)

Dùng một **dự án thử** để không lẫn dữ liệu thật.

1. Mở trang đăng nhập qua Caddy, đăng nhập Admin.
2. Mở dự án thử → Quy trình số hóa: tab Tổng quan và Hồ sơ chỉ hiện 4 bước
   Nhập liệu, Check nhập liệu, Chuẩn hóa, Bàn giao.
3. Tải một thư mục PDF thử dạng `<Năm>\<Hộp>\<Hồ sơ>\*.pdf` vào dự án thử. Quy trình số hóa → tab
   "Hồ sơ chờ giao": mỗi thư mục hồ sơ là một dòng với số PDF đúng; giao một bộ cho người nhập và
   người kiểm thử (hệ thống không tự chia việc).
4. Đăng nhập tài khoản người nhập (hoặc CTV thử) ở trình duyệt khác: bấm "Xin hồ sơ mới" (nếu chưa
   được giao) nhận 1 bộ, mở được PDF, lưu nháp, nộp duyệt cả hồ sơ.
5. Tab Thống kê (Admin) mở được, không lỗi.
6. Xem cửa sổ host không có dòng lỗi đỏ.

## 7. Quay lại bản cũ khi lỗi

CSDL đã nâng thì mã cũ KHÔNG chạy được nữa (mã cũ không biết revision mới), nên phải
khôi phục cả CSDL lẫn mã.

1. Dừng máy chủ (đóng cửa sổ host).
2. Khôi phục CSDL từ file sao lưu bước 2:
   ```bat
   pg_restore --clean --if-exists -h 127.0.0.1 -U <user> -d <tên CSDL> <file .dump>
   ```
3. Đưa mã về commit cũ đã ghi ở bước 1: `git checkout <mã commit cũ>`.
4. Chạy `python scripts/preflight.py`: dòng `Migration` phải `[ĐẠT]` với revision cũ.
5. Khởi động lại bằng `host_server.bat`, kiểm như bước 6.
6. Ghi lại lỗi gặp phải (ảnh chụp cửa sổ host, thời điểm) gửi người phụ trách kỹ thuật.

## Đã kiểm trên PostgreSQL thật

07/12/2026, PostgreSQL 16 (sandbox), mã lát XH8 (head `0026_project_stage_states`), dữ liệu giả lập: CSDL ở `0025` có
4 dự án và trạng thái Chuẩn hóa / Bàn giao theo hộp; nâng lên `0026`: dự án mọi hộp xong -> Xong, dự án một hộp xong -> Đang làm,
chỉ có dòng Chờ -> không ghi; 5 dòng theo hộp giữ nguyên; model khớp CSDL (0 khác biệt bảng/cột); trùng bước, trạng thái sai bị chặn;
xóa dự án xóa theo trạng thái; hạ về `0025` rồi nâng lại thành công.

07/12/2026, PostgreSQL 16.15 (sandbox), mã lát XH1 (head `0025_dossier_assignments`), dữ liệu giả lập:
- CSDL trống: `scripts/migrate_database.py` lên `0025`; mọi bảng/cột trong model khớp CSDL (0 khác biệt);
  có `uq_dossier_assignments_active ... (case_id, folder_key, role) WHERE (ended_at IS NULL)`,
  `uq_dossier_entry_qc_round`, các ràng buộc CHECK và khóa ngoại `ON DELETE CASCADE` theo hộp/dự án.
- CSDL đang ở `0024` có dự án, 2 hộp, phân công hộp, lịch sử phân công: `scripts/migrate_database.py` lên `0025`;
  phân công và lịch sử cũ giữ nguyên (`folder_key` trống), hai bảng mới rỗng. Phân công thứ hai đang hiệu lực
  cùng bộ/vai trò bị chặn (UniqueViolation), dòng đã kết thúc và vai trò kiểm cùng bộ được nhận; vai trò sai,
  hạn 0 ngày, trùng vòng, tỉ lệ > 100, xác nhận thiếu người bị chặn; xóa hộp thì phân công theo bộ của hộp mất theo.
- Hạ về `0024`: hai bảng và cột `folder_key` bị bỏ, phân công/lịch sử cũ giữ nguyên. Nâng lại `head`: thành công,
  0 khác biệt.

05/12/2026, PostgreSQL 16, mã tại commit `c06037c` (head `0021_remove_scan_stages`), CSDL thử có dữ liệu
giả lập (không phải dữ liệu khách hàng):
- Nâng `<none>` → `0020_arrangement_box_year`, ghi dữ liệu đủ 7 bước cũ (cấu hình, thành viên, trạng thái,
  nhật ký), một gói scan, một file scan, một mốc sổ giao nhận; nâng lên `0021`: ba bảng scan/sổ giao nhận đã
  xóa, bốn bảng quy trình chỉ còn 4 bước giữ lại, dự án và hộp giữ nguyên.
- Hạ về `0020`: ba bảng được tạo lại, rỗng. Nâng lại `head`: thành công.
- Mọi bảng/cột trong model khớp CSDL sau khi nâng (0 khác biệt, không bảng thừa).
Vẫn chưa kiểm: nâng một bản sao CSDL thật của khách hàng (làm theo bước 2 và 7 trên một CSDL tạm, cần người
có quyền truy cập máy chủ thật).

07/10/2026, PostgreSQL 16, mã tại commit `53ddb4f` (head `0015_entry_qc_round2`):
- Hạ từ `0015_entry_qc_round2` về `0010_case_input_assignment` rồi nâng lại `head`: thành công.
- Mọi bảng/cột trong model khớp CSDL sau khi nâng (0 khác biệt); có cột
  `project_policies.entry_qc_round2_enabled`, ràng buộc `chk_sampling_round_2`,
  `chk_sampling_sample_size_pos`, `uq_case_entry_qc_sample_item`.

06/10/2026:

Trên PostgreSQL 16 trống, mã tại commit `133f6af`:
- `scripts/migrate_database.py`: `<none> -> 0014_entry_qc_resolution`.
- Hạ về `0010_case_input_assignment` rồi nâng lại `head`: thành công.
- Mọi bảng/cột trong model khớp CSDL sau khi nâng (0 khác biệt), chỉ mục duy nhất
  `uq_case_scan_packages_active_case ... WHERE status = 'processing'` và ràng buộc
  `ck_entry_qc_resolution` có mặt.
Chưa kiểm: nâng một bản sao CSDL thật đang có dữ liệu. Nên làm trên bản sao
(`pg_restore` vào CSDL tạm) trước ngày chạy thật.
