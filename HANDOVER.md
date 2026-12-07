# HANDOVER – DocOps (bàn giao ngữ cảnh cho phiên Claude Code mới)

Viết ngày 07/12/2026, đối chiếu với code trên `main` tại commit **`0a8f25f`** (đã push, cây sạch).
**Cập nhật cùng ngày ở lát XH9c**, đối chiếu commit **`6385bb0`** (sau các lát giao việc theo bộ hồ sơ XH0–XH9b): mục 1.4,
2.2–2.4, 3.1, 4, 5.2, 6, 7, 10.2 và danh sách cuối. Số liệu ghi [XN XH9c] đo lại trong phiên này; mục khác giữ nội dung viết ở `0a8f25f`.

**Ký hiệu độ tin cậy** (dùng trong cả file):
- **[XN]** đã xác nhận: đọc code, chạy lệnh hoặc chạy test trong phiên này.
- **[TL]** lấy từ tài liệu trong repo (`docs/plans/STATUS.md`, tài liệu thiết kế…) hoặc lời người dùng; chưa tự kiểm lại.
- **[?]** chưa biết hoặc chưa ai kiểm.

Tài liệu gốc của dự án vẫn là `AGENTS.md` (luật làm việc) và `docs/plans/STATUS.md` (nhật ký từng lát). File này
tóm tắt và chỉ đường, **không thay thế** hai file đó. Khi hai bên mâu thuẫn, code là căn cứ cuối cùng.

---

## 1. TỔNG QUAN DỰ ÁN

### 1.1 Mục đích
- DocOps ("Số hóa All in One", tên gói cũ "Scan To Excel") là web quản lý quy trình số hóa tài liệu lưu trữ
  cho một đơn vị dịch vụ số hóa. Đồng thời là đồ án "Hệ thống số hóa tài liệu tích hợp AI". [XN: `AGENTS.md`, `README.md`]
- Khách hàng chạy thật: Duy Vũ (mốc chạy thật 10/10/2026). [TL: `AGENTS.md`]
- **Chỉ phục vụ khối Nhà nước**, demo ở cấp Bộ (người dùng chốt 06/12/2026). [TL: STATUS "Khối Nhà nước"; XN: code chỉ xuất `Metadata_NN-SIP.xlsx`]
- Quy trình thực tế ngoài đời có 7 bước (chỉnh lý → scan → check scan → nhập liệu → check nhập liệu → chuẩn hóa →
  bàn giao). **Từ 04/12/2026 phần mềm chỉ quản lý 4 bước**: Nhập liệu → Check nhập liệu (một vòng) → Chuẩn hóa → Bàn giao.
  Chỉnh lý và scan làm ngoài phần mềm; kết quả vào hệ thống dưới dạng **PDF đã scan** (thư mục `<Năm>/<Hộp>/<Hồ sơ>/*.pdf`)
  và **mục lục Excel** (mẫu QC-16). [XN: `server/services/workflow_engine.py`, `STAGE_CATALOG`]

### 1.2 Kiến trúc [XN]
```
Trình duyệt: HTML + JS thuần, CSP chặt (frontend/login.html, admin.html, index.html)
   │  HTTP 127.0.0.1:8000 khi phát triển / HTTPS qua Caddy khi triển khai
FastAPI (server/main.py)
   ├─ routers/       nhận request, kiểm quyền, gọi service
   ├─ services/      quy tắc nghiệp vụ, quyết định commit
   ├─ repositories/  truy vấn SQLAlchemy, KHÔNG commit/rollback
   └─ models.py, models_workflow.py, models_entry_qc.py   (ORM SQLAlchemy 2.x)
PostgreSQL (triển khai) / SQLite (phát triển, test, demo)
File: kho PDF, thư mục biểu mẫu (TEMPLATE_STORAGE_PATH), thư mục bàn giao, thư mục xuất, log
```
- Máy chủ tự nâng migration khi khởi động (`server/migration_runner.py`, `upgrade_database(..., adopt_existing=True)`).
- Tác vụ nặng chạy nền: đóng gói bàn giao (luồng riêng), xuất Excel (tiến trình riêng `server/export_worker.py`).
- Triển khai: máy chủ Windows, `host_server.bat` → `host_console.py` (PostgreSQL + Uvicorn + Caddy). [TL: runbook; chưa chạy thử trong phiên này]

### 1.3 Công nghệ và phiên bản
| Thành phần | Sandbox Linux của phiên này [XN] | Bản đóng gói Windows `requirements-package.lock` [XN đọc file] |
|---|---|---|
| Python | 3.11.18 | CPython 3.12 (`pyrightconfig.json` khai 3.12) |
| FastAPI / Uvicorn | 0.165.1 / 0.55.0 | 0.141.1 / 0.52.1 |
| SQLAlchemy / Alembic | 2.1.9 / 1.20.1 | 2.0.51 / 1.19.1 |
| psycopg (v3) / Pydantic | 3.3.9 / 2.14.4 | 3.3.4 / 2.13.4 |
| openpyxl / pandas | 3.1.5 / 3.1.2 | 3.1.5 / 3.0.5 |
| PyJWT / redis / pytest | 2.15.1 / 8.2.0 / 9.2.0 | 2.13.0 / 8.0.0 / 9.1.1 |
| OCR (`requirements-ocr.txt`) | pypdf 7.2.0, pypdfium2 5.15.2, tesserocr 2.13.0, Pillow 13.0.0 | pypdf 6.19.0 |
| Node (selfcheck JS) | v22.23.5 | – |
- `requirements.txt` **không ghim phiên bản** (trừ alembic `>=1.13,<2`), có `httpx` cho TestClient. [XN]
- Frontend: JS thuần, không framework/bundler; thư viện để sẵn trong `frontend/vendor/`: Bootstrap 5.3.0, Font Awesome 6.4.0,
  PDF.js 6.3.289, Tesseract.js 7.0.0 + dữ liệu `vie`. [XN ở phiên trước, không đổi]
- CI GitHub (`.github/workflows/build.yml`) chỉ chạy SonarQube, **không chạy test**. [XN]

### 1.4 Cấu trúc thư mục quan trọng [XN]
| Đường dẫn | Nội dung |
|---|---|
| `server/main.py` | Tạo app, gắn router, mount frontend, `/health/live`, `/health/ready` |
| `server/settings.py` | Đọc biến môi trường (danh sách ở mục 8.4) |
| `server/migration_runner.py` | `HEAD_REVISION`, tự nâng/adopt CSDL, kiểm khớp lược đồ 0001 |
| `server/routers/` | `auth, templates, submissions, documents, dictionaries, projects, project_uploads, workflow, arrangement, analytics` (+ `project_access.py` chỉ là dependency) |
| `server/services/` | 36 service (xem mục 4.4) |
| `server/repositories/` | Truy vấn; có test chặn `commit`/`rollback` ở đây |
| `server/utils/template_storage.py` | Đường dẫn biểu mẫu theo `TEMPLATE_STORAGE_PATH` (lát F1) |
| `migrations/versions/` | Alembic 0001 → 0026 [XN XH9c] |
| `migrations/schema_0001.py` | Ảnh chụp lược đồ gốc, **đóng băng** (gate kiểm không đổi) |
| `frontend/` | `admin.html` (Admin), `index.html` (nhân viên), `login.html`, `js/` 21 module, `vendor/` |
| `scripts/gate.py` | Cổng kiểm tra bắt buộc |
| `scripts/demo_data.py` | Dựng/chạy dữ liệu demo giả lập (SQLite riêng) |
| `scripts/preflight.py`, `migrate_database.py` | Kiểm trước triển khai, nâng CSDL riêng |
| `scripts/ocr_eval.py`, `make_ocr_samples.py` | Đo OCR theo trường, sinh văn bản giả lập |
| `tests/` | 87 file `test_*.py`, 84 file `*_selfcheck.js` [XN XH9c], `conftest.py` (fixture `db` dùng chung), `js_helpers.js` (`withTimeout`) |
| `docs/plans/` | `STATUS.md`, thiết kế, kế hoạch thu hẹp phạm vi, runbook, kịch bản demo, đề xuất làm gọn giao diện |
| `docs/standards/` | `QC-01_quy_chuan_mac_dinh.md`, `Mau_Ho_So_Van_Ban.xlsx` (biểu mẫu demo), `Mau_Muc_luc_chinh_ly.xlsx` |
| `thesis/` | File .docx đề cương/mô tả đồ án (10/2026) và script JS sinh chúng; không phải code chạy |
| `packaging/`, `app_launcher.py`, `wizard.py`, `scan_to_excel.spec` | Đóng gói Windows (PyInstaller, Inno Setup) [?: chưa build thử] |
| `templates/` | Thư mục biểu mẫu khi chạy, **bị .gitignore**, gate chặn mọi file bị theo dõi trong đó |
| `samples_local/` | Dữ liệu mẫu thật, **bị .gitignore**, không bao giờ commit |

---

## 2. YÊU CẦU NGHIỆP VỤ

### 2.1 Vai trò [XN]
| Vai trò | Trong CSDL | Được làm |
|---|---|---|
| Admin | `users.role = 'admin'` | Mọi việc quản trị; Chuẩn hóa, Bàn giao chỉ Admin; Admin được phân làm người nhập |
| Hành chính | `role='user'`, `account_type='staff'` | Nhập liệu, kiểm duyệt, check nhập liệu |
| CTV | `role='user'`, `account_type='ctv'` | **Chỉ nhập liệu**; tài khoản có hạn `expires_on` (dùng hết ngày theo giờ VN); không được làm người kiểm tra |
- `users.role` là cờ quyền; loại tài khoản ở `users.account_type`. Đổi sang CTV bị chặn (409) khi người đó đang là người kiểm tra
  của dự án nào (từ X2 chỉ còn điều kiện này). [XN]

### 2.2 Chức năng hiện có [XN: code + test, gate đạt]
1. Đăng nhập JWT, phiên lưu CSDL, giới hạn số phiên, đếm đăng nhập sai, giới hạn tần suất API nặng, khóa/mở khóa tài khoản có nhật ký.
2. Biểu mẫu nhập liệu (Excel) + cấu hình trường, từ điển.
3. Dự án: tạo từ thư mục PDF tải lên (upload theo phiên, chia khúc, SHA-256) hoặc tạo trước khi có PDF (nhập tên folder gốc) rồi
   "Tải thêm / cập nhật PDF". Thêm dự án tự nhận cấp Hộp (U1).
4. Chính sách dự án: ngưỡng lỗi, hạn giao (từ XH3 áp cho từng bộ hồ sơ), mã cơ quan, ký hiệu hồ sơ (4 trường; trống = mặc định QC-01).
5. Mục lục chỉnh lý (Excel QC-16): Xem trước rồi mới ghi (mã xem trước chống ghi đè), lỗi theo dòng/cột.
6. Giao việc theo **bộ hồ sơ** (XH1–XH7): người nhập bấm "Xin hồ sơ mới", người kiểm bấm "Xin hồ sơ để kiểm" (mỗi lần 1 bộ);
   Admin vẫn giao / thu hồi / chuyển giao từng bộ, có hạn; "Hồ sơ cần xử lý".
7. Nhập liệu theo hồ sơ: PDF bên trái, biểu mẫu bên phải; bìa nhập một lần cho mỗi thư mục hồ sơ.
8. OCR gợi ý thông tin văn bản (cơ quan ban hành, số/ký hiệu, ngày ký, thể loại, trích yếu), Tesseract tiếng Việt trên máy chủ;
   nút "Gợi ý cả hồ sơ" quét trước mọi PDF chưa nhập trong thư mục hồ sơ, điền sẵn, **không tự lưu**. Không đọc Người ký.
9. Kiểm duyệt có khóa xem/sửa, người nhập xác nhận phần bị sửa, đếm lỗi theo trường.
10. Check nhập liệu **một vòng theo bộ hồ sơ** (BR-07, XH5); bộ không đạt trả về người nhập (ô sai gạch ngang, ô sửa tô sáng), người
    nhập xác nhận (XH6, XH6d); bộ đã chốt bị khóa, Admin "Mở lại bộ" có lý do (XH6b). Đã bỏ "Admin duyệt ngoại lệ".
11. Quy trình 4 bước: Nhập liệu, Check nhập **bắt buộc** (XH7a); Chuẩn hóa, Bàn giao bật/tắt theo dự án và chạy **theo cả dự án** (XH8);
    bảng hộp × bước (Nhập liệu, Check nhập), nhật ký chỉ ghi thêm; tab "Việc của tôi".
12. Chuẩn hóa: "Xem trước đóng gói (Excel)" (tên cũ "Kế hoạch chuẩn hóa"), mã hồ sơ QC-03, cây thư mục QC-04.
13. Bàn giao: đóng gói (chép file, `Metadata_NN-SIP.xlsx`, `SHA256SUMS.txt`, biên bản `.docx`), khóa sửa sau bàn giao (khóa tay).
14. Bảng tiến độ dự án, tab Thống kê (tiến độ, sản lượng nhân viên, bộ đang giữ / quá hạn theo bộ hồ sơ (XH9a), tỉ lệ lỗi, CSV), xuất Excel kèm sheet "Chấm công theo ngày".
15. Dữ liệu demo giả lập (`scripts/demo_data.py`) và kịch bản demo trước hội đồng (`docs/plans/kich-ban-demo-hoi-dong.md`).

### 2.3 Quy tắc nghiệp vụ [XN trong code, trừ khi ghi khác]
- **BR-04 bốn mắt**: không ai kiểm/duyệt việc của chính mình, kể cả Admin.
- **BR-07**: check nhập liệu xét tỉ lệ lỗi **của từng bộ hồ sơ** (từ XH5) so với ngưỡng; mặc định QC-01 `error_threshold_percent = 5`.
- Hạn giao (từ XH3 tính **theo bộ hồ sơ**, cho cả người nhập lẫn người kiểm): `box_deadline_days` mặc định **2** ngày (48 giờ lịch,
  không trừ cuối tuần); `due_at` tính lúc giao / chuyển giao và lưu kèm số ngày trong `dossier_assignments`.
- **Kết quả tính toán phải lưu kèm tham số đã dùng** (ví dụ `case_entry_qc_results.threshold_percent`).
- Chính sách dự án chỉ đọc qua `project_policy_service.get_effective_policy(db, project_id=...)`; `QC_VERSION = "QC-01 v0.4.2"`.
- Phân cấp thư mục: **Năm → Hộp → Hồ sơ → Văn bản** (`1997\001\0001\*.pdf`); mỗi năm đánh số hộp lại từ 001, nên hộp là (năm, hộp);
  dự án dùng mục lục phải có cấp hộp ≥ 2.
- **Số hồ sơ đánh liên tục trong năm** (N1): mục lục trùng số hồ sơ trong cùng năm (kể cả khác hộp) bị chặn lúc Xem trước.
- Mã hồ sơ QC-03: `{Mã cơ quan}.{Năm}.{Số HS 2 chữ số}[.{Ký hiệu}]`; {Năm} là năm của hộp; mã cơ quan bắt buộc khi sinh mã.
  Cây bàn giao QC-04 dùng viết tắt thời hạn bảo quản `01→VV`, `02→LD`.
- **Tải PDF trước, nhập mục lục sau** (X1, 07/12/2026): mục lục chỉ nhận hộp đã có thư mục PDF trong dự án; hộp chưa có → lỗi
  ở cột "Hộp số" lúc Xem trước. Mục lục không tạo hộp.
- Nhập lại mục lục: chỉ đụng các hộp có trong file; hồ sơ bị bỏ khỏi file thì xóa nếu hộp không còn PDF, giữ lại + gắn cờ nếu hộp đang có PDF.
- **Nộp duyệt cả hồ sơ**: máy chủ chặn nộp lẻ (R-API1); nộp lẻ một bản chỉ bị chặn khi hồ sơ còn bản nháp khác (R-API1b). [TL: STATUS]
- Sau bàn giao: sửa hồ sơ của dự án đã khóa trả **423** `project_handed_over`.
- **Không tự chia việc** (D6, XH3): tải PDF hay Lưu người tham gia đều không giao bộ hồ sơ cho ai; bỏ một người khỏi nhóm thì
  các bộ người đó đang giữ ở nhóm ấy về "chưa giao" (`end_reason = member_removed`).
- Bộ hồ sơ chỉ có khi đã có PDF; giao bộ không có PDF trả 404.
- **Từ XH2 (07/12/2026)**: ai nhập / ai kiểm một PDF lấy theo **bộ hồ sơ** chứa PDF (`dossier_assignments`, thư mục ngay dưới
  hộp), do đồng bộ văn bản (`sync_project_assets_to_documents`) ghi vào văn bản của PDF; cột hộp `assigned_*_user_id` không còn
  quyết định quyền. Hộp giao trước XH2 không mang sang (D8): nhân viên không thấy PDF tới khi Admin giao lại. [XN XH2]
- **Từ XH3 (07/12/2026)**: Admin giao / thu hồi / chuyển giao **từng bộ hồ sơ**, cho cả người nhập lẫn người kiểm (người dùng
  chọn), ở Quy trình số hóa → tab **Hồ sơ chờ giao**; API `GET /api/projects/{id}/dossiers`, `POST .../dossiers/assign`,
  `POST .../dossiers/revoke`. BR-04 theo bộ (người nhập ≠ người kiểm của cùng bộ); CTV không làm người kiểm (D10); dự án đã
  khóa bàn giao trả 423 (D9). Chuyển giao / thu hồi người kiểm kéo theo các phiếu chưa kiểm (nháp / chờ duyệt, chưa xác nhận
  kiểm) của bộ. **Hồ sơ cần xử lý** (`GET /api/projects/action-needed-dossiers`): người giữ bị khóa / CTV hết hạn, hoặc quá hạn
  mà chưa xong (người nhập: chưa nộp đủ PDF văn bản; người kiểm: bộ chưa có kết quả trong `dossier_entry_qc_results`, mà
  kết quả này XH5 mới ghi, nên trước XH5 mọi bộ quá hạn của người kiểm đều hiện). Cột hộp `assigned_*_user_id` và bảng
  `case_input_assignments` không còn được ghi (giữ lại làm lịch sử, D8). [XN XH3: test + mutation + chạy demo]
- **Từ XH4 (07/12/2026)**: người nhập tự **Xin hồ sơ mới** ở trang nhập (`GET/POST /api/projects/{id}/dossiers/request-input`):
  nhận 1 bộ nguyên vẹn theo Năm → Hộp → Hồ sơ (sắp xếp tự nhiên), chỉ khi mọi bộ đang giữ trong dự án đã nộp xong (mọi PDF
  văn bản có bản mới nhất Chờ duyệt / Đã duyệt). Bỏ qua bộ đã có người nhập, bộ đã nộp xong, bộ người xin đang kiểm (BR-04).
  [XN XH4: test + mutation + chạy demo]
- **XH5–XH9** (07/12/2026, chi tiết ở `docs/plans/STATUS.md` và mục "Giao việc theo bộ hồ sơ (XH1–XH9)" của tài liệu thiết kế):
  Check nhập theo bộ (XH5); bộ không đạt trả về người nhập xác nhận, bỏ Admin duyệt ngoại lệ (XH6); khóa bộ sau khi chốt,
  Admin "Mở lại bộ" có lý do (XH6b); bộ chỉ có bìa là lỗi dữ liệu, trang nhập tách "đang giữ" / "Lịch sử" (XH6c); gạch giá trị
  sai, tô sáng giá trị sửa (XH6d); Nhập liệu, Check nhập bắt buộc (XH7a); người kiểm tự xin (XH7); Chuẩn hóa, Bàn giao theo
  cả dự án, migration 0026 (XH8); thống kê theo bộ (XH9a); demo theo luồng tự xin (XH9b). [XN: gate ĐẠT từng lát]

### 2.4 Luồng chính [XN XH9c]
1. Admin tạo dự án (biểu mẫu, nhóm người nhập, nhóm người kiểm) và tải thư mục PDF `<Năm>/<Hộp>/<Hồ sơ>/*.pdf`.
2. Admin nhập mã cơ quan (Cài đặt dự án), nhập mục lục Excel (Xem trước → Xác nhận ghi); Nhập liệu, Check nhập luôn bật,
   bật thêm Chuẩn hóa, Bàn giao nếu cần.
3. Người nhập bấm **Xin hồ sơ mới** (1 bộ) → mở PDF, dùng OCR gợi ý, lưu nháp, nộp cả hồ sơ → xin bộ tiếp.
4. Người kiểm bấm **Xin hồ sơ để kiểm** (bộ đã nhập xong) → duyệt từng phiếu, ghi lỗi theo trường → **chốt Check nhập của bộ**;
   bộ không đạt trả về người nhập xác nhận → xin bộ tiếp.
5. Mọi bộ qua Check nhập → Admin chạy Chuẩn hóa (xem trước đóng gói Excel) → Bàn giao (đóng gói) cho cả dự án → khóa dự án.

### 2.5 Ngoại lệ, yêu cầu đặc biệt
- Dữ liệu khách hàng nhạy cảm: không commit, không gửi ra dịch vụ ngoài; mọi ảnh/báo cáo/demo dùng dữ liệu giả lập. [XN: `AGENTS.md`]
- Demo: cơ quan giả "Bộ Mẫu (giả lập)", ký hiệu `…-BM`, bố cục theo NĐ 30/2020, mã cơ quan `H99.12`. [XN: `scripts/demo_data.py`]

---

## 3. CÁC QUYẾT ĐỊNH ĐÃ THỐNG NHẤT

### 3.1 Quyết định nghiệp vụ (theo thời gian)
| Ngày | Quyết định | Nguồn |
|---|---|---|
| 02/12 | Check nhập liệu (và check scan) chỉ **một vòng**; bỏ lấy mẫu 30%/vòng 2 | [TL: thiết kế, TG18] |
| 03/12 | Thêm cột Năm vào mục lục; hộp = (năm, hộp) | [TL] |
| 04/12 | Thu hẹp phạm vi: chỉ giữ Nhập liệu, Check nhập, Thống kê, Bàn giao (+ Chuẩn hóa, OCR, Quản lý dự án & phân công); **xóa hẳn code và test** các bước bỏ; đầu vào bằng "Tạo dự án và tải PDF"; **giữ nhập mục lục Excel** làm nguồn thông tin hồ sơ | [Người dùng trong hội thoại; `docs/plans/2026-12-04-thu-hep-pham-vi.md`] |
| 05/12 | Bỏ khối Đảng (DANG-HD40), chỉ NN-SIP (K1, migration 0022) | [TL] |
| 05/12 | Số hồ sơ đánh liên tục trong năm (N1) | [TL] |
| 05/12 | Nhánh làm việc chuyển sang `main` (M1); giữ `experiment/docops-abc-closeout` làm lưu trữ, không gộp (M2) | [TL] |
| 05/12 | Duyệt làm gọn giao diện U1–U5, V1–V2; rà soát R1–R3; máy chủ chặn nộp lẻ (R-API1) | [TL] |
| 06/12 | Chỉ khối Nhà nước; duyệt lát NN1, NN2, NN3, NN5; **N4 (danh mục dựng sẵn) chưa duyệt** | [TL: STATUS] |
| 06/12 | "Gợi ý cả hồ sơ" cách A: quét trước, điền sẵn, không tự lưu | [TL] |
| 07/12 | Ngoài phạm vi 4 bước thì xóa hết: bỏ hộp "Chờ PDF" (X1) và xóa bảng/cột tính năng đã bỏ + `tasks`, `user_capabilities` (X2); **push thẳng lên `main`** | [Người dùng trong hội thoại] |
| 07/12 | **Giao việc theo bộ hồ sơ, nhân viên tự xin** (Q1–Q10, D1–D15): Check nhập theo bộ; bộ không đạt trả về người nhập xác nhận; khóa bộ sau chốt; Nhập liệu, Check nhập bắt buộc; Chuẩn hóa, Bàn giao theo cả dự án (trạng thái cũ theo hộp tính sang dự án); thống kê theo bộ, cả hai vai; demo không giao sẵn, kịch bản cho nhân viên tự xin | [Người dùng trong hội thoại; `docs/plans/2026-12-07-giao-viec-theo-bo-ho-so.md`] |

### 3.2 Quyết định kỹ thuật [XN]
- Tách tầng router → service → repository; router/service không gọi `.query(`; repository không `commit`/`rollback` (có test).
- **Schema 0001 đóng băng**; mọi thay đổi CSDL bằng migration mới, nâng `HEAD_REVISION`, không import `server.*`, chạy cả SQLite và PostgreSQL.
- Bảng/cột sau baseline gắn `info={"revision": ...}`.
- Tính năng bị bỏ: xóa code + test, rồi xóa bảng bằng **migration mới** (0021, 0022, 0023, 0024), không sửa migration cũ.
  Bước xuống tạo lại bảng/cột **rỗng** (dữ liệu không lấy lại được).
- Thứ tự gỡ tính năng: từ chỗ dùng tới chỗ định nghĩa (xóa tính năng trước, gỡ engine/xóa bảng sau) — rút ra khi làm T1/T2.
- Frontend JS thuần theo CSP: không inline script/handler; sự kiện qua `data-admin-action` / `data-admin-change`; hiển thị bằng
  `textContent`; sửa JS thì nâng `?v=` trong HTML.
- Selfcheck JS chỉ dùng module có sẵn của Node, mọi `await` có thể treo đi qua `withTimeout` dùng chung, in dòng cuối OK/passed/ready.

### 3.3 Phương án đã thử / đã loại bỏ
| Phương án | Kết quả |
|---|---|
| Làm T1 (gỡ engine) trước | Không khả thi (backend Scan, demo, thống kê, mục lục vỡ cùng lúc) → đổi thứ tự T2→T3→T4→T5→T6→T1 [XN, phiên trước] |
| Hộp "Chờ PDF" (nhập mục lục trước, tải PDF sau) | Giữ ở T5, **bỏ ở X1** theo lựa chọn của người dùng 07/12 |
| Giữ bảng tính năng đã bỏ "vì schema đóng băng" | **Bỏ ở X2**: xóa bằng migration 0024; `schema_0001.py` vẫn không đổi, test so lược đồ gốc trừ 6 bảng 0024 đã xóa |
| Chi trả sản lượng, sổ giao nhận giấy, đối soát R1–R4, thống kê nhân sự, check vòng 2, khối Đảng, thông báo, nhập thư mục máy chủ, điều phối tài liệu cũ, code địa chính | Đã xóa (TG1, TG18, K1, R1, R2, NN2, T1–T8, X1, X2) [TL + XN không còn trong code] |
| Gộp nhánh `experiment/docops-abc-closeout` | Không gộp (M2) |

### 3.4 Nguyên tắc không được tự ý thay đổi
- Không sửa `migrations/schema_0001.py`, `scripts/verify_packaging_lock.py` (gate kiểm "Tệp đóng băng").
- Không sửa migration đã có; thay đổi CSDL = migration mới.
- Không tạo PR, không force push, không sửa lịch sử đã push. [XN: `AGENTS.md`]
- Không commit dữ liệu thật; không chép SĐT/CCCD/số tài khoản vào code, test, tài liệu.
- Chỗ nghiệp vụ chưa rõ: **hỏi người dùng**, không tự đoán.
- Không tự đổi kiến trúc (tách tầng, CSP, cách chạy migration).

---

## 4. TRẠNG THÁI SOURCE CODE

### 4.1 Đã hoàn thành [XN XH9c: gate ĐẠT trên `6385bb0`, 780 pytest + 1 bỏ qua, 85 selfcheck theo cách đếm của gate]
Toàn bộ chức năng mục 2.2. Lát mới nhất: XH0–XH9b (giao việc theo bộ hồ sơ), đều đã push lên `main`; XH9c (tài liệu) là lát này.

### 4.2 Đang triển khai
- **Không có lát nào làm dở trong code.** Cây làm việc sạch.

### 4.3 Chưa triển khai / còn treo
| Việc | Trạng thái |
|---|---|
| NN3 | Người dùng đã duyệt (06/12) nhưng **repo không có mô tả nội dung**, STATUS chưa ghi làm. [?] Phải hỏi người dùng |
| N4 "danh mục dựng sẵn" | Chưa được duyệt [TL] |
| Tự khóa bàn giao khi ký biên bản | Chưa làm (hiện khóa tay) [TL: thiết kế "Việc sau 10/10"] |
| Bìa: khung bìa riêng có nút Lưu, tự cộng Số tờ | Chưa làm [TL: thiết kế "Việc sau 10/10"] |
| Đo OCR theo trường trên tài liệu thật có đáp án soát tay | Chưa có kết quả trong repo [TL: `docs/ket-qua-ocr.md`] |

### 4.4 File quan trọng [XN]
| File | Chức năng |
|---|---|
| `server/services/workflow_engine.py` | Máy trạng thái thuần Python, `STAGE_CATALOG` 4 bước (`data_entry`, `entry_qc` suy ra từ dữ liệu nhập; `normalization`, `handover` chỉ Admin) |
| `server/services/workflow_service.py` | Cấu hình bước theo dự án, bảng hộp × bước, Chuẩn hóa / Bàn giao theo dự án (XH8), nhật ký, "Việc của tôi" |
| `server/services/entry_qc_service.py` | Check nhập một vòng theo bộ hồ sơ: tính, chốt, xác nhận, mở lại; cổng Chuẩn hóa của dự án |
| `server/services/dossier_lock_service.py` | Chặn sửa / nộp / tải PDF vào bộ đã chốt (XH6b) |
| `server/services/arrangement_catalog_parser.py` / `_service.py` | Đọc mục lục QC-16; xem trước/ghi; kiểm cấu trúc thư mục khi tải PDF |
| `server/services/project_upload_service.py` | Upload theo phiên, tạo hộp/đơn vị báo cáo/tài sản PDF |
| `server/services/dossier_assignment_service.py` | Bộ hồ sơ; giao/thu hồi/chuyển giao, Hồ sơ cần xử lý (XH3); tự xin nhập (XH4) / kiểm (XH7); bộ đang giữ cho thống kê (XH9a) |
| `server/services/submission_service.py`, `review_workflow_service.py`, `submission_quality_service.py` | Bản nhập, kiểm duyệt, lỗi theo trường |
| `server/services/document_ocr_service.py` | OCR máy chủ (endpoint duy nhất `POST /api/files/{uuid}/ocr`) |
| `server/services/normalization_plan_service.py` | Mã hồ sơ QC-03, cây QC-04 |
| `server/services/handover_package_service.py`, `docx_writer.py`, `handover_lock_service.py` | Đóng gói, biên bản, khóa |
| `server/services/project_policy_service.py` | Chính sách dự án, `QC01_DEFAULTS`, `QC_VERSION` |
| `server/services/account_policy_service.py` | Quy tắc tài khoản, hạn CTV, giờ VN |
| `frontend/js/project_management.js`, `project_workflow.js`, `project_entry_qc.js`, `arrangement_catalog.js`, `submission.js`, `form_renderer.js`, `employee_ocr.js`, `my_work.js` | Giao diện chính |

### 4.5 Thay đổi gần đây (mới nhất trước) [XN: `git log`]
- `6385bb0` … `366ab2c` (07/12, XH0–XH9b): giao việc và Check nhập theo bộ hồ sơ, nhân viên tự xin; migration 0025, 0026.
  `7428c24` (XH9b) đã lỡ push khi cổng báo KHÔNG ĐẠT (selfcheck lúc qua lúc hỏng, lỗi từ XH8), sửa ở `6385bb0`.
- `9aaab1c` TB1 (thông báo lưu thành công), `a785b20` PG1 (nâng CSDL PostgreSQL: mã revision dài hơn 32 ký tự).
- `0a8f25f` X2: migration 0024 xóa 12 bảng + 5 cột của tính năng đã bỏ; xóa model và code dọn đi kèm.
- `a7392c0` X1: bỏ hộp "Chờ PDF"; migration 0023; mục lục chỉ nhận hộp đã có PDF; demo tải PDF rồi mới nhập mục lục.
- `6490c57` X0: ghi kế hoạch X1/X2 vào STATUS.
- `886c646` … `65e31d5` (05–06/12, phiên khác): NN1 (gỡ `templates/UBND.xlsx` có dữ liệu thật khỏi Git), NN2 (xóa code địa chính),
  NN5 (demo cấp Bộ), OCR-HS, đổi tên "Xem trước đóng gói", R1–R3 rà soát, K1 (khối Đảng), U1–U5/V1–V2 giao diện, N1, D2/DEMO1
  (demo), F1/F3, W1 (gate chạy trên Windows), M1/M2, R-API1, R-OCR, R-MIG, T7, T8, H1.
- `4ca98fd` và trước (04/12): T0–T6, T1 thu hẹp phạm vi (migration 0021).

---

## 5. LỖI VÀ VẤN ĐỀ TỒN ĐỌNG

### 5.1 Lỗi đã gặp và cách xử lý (trong các phiên gần đây)
| Lỗi | Xử lý |
|---|---|
| `test_demo_data` lỗi vì thiếu `templates/Mau_Ho_So_Van_Ban.xlsx` (thư mục bị ignore) | H1: demo lấy biểu mẫu từ `docs/standards/` [TL] |
| Thiếu `httpx` làm 15 file test lỗi khi nạp TestClient | H1: thêm vào `requirements.txt` [TL] |
| Gate trên Windows lỗi vì CRLF và dấu `\` | W1 [TL] |
| Route `scan-packages` đã xóa trả 405 cho POST (do route tĩnh bắt mọi đường dẫn) chứ không phải 404 | Test kiểm 405 cho POST, 404 cho GET [XN phiên trước] |
| Mutation "không xóa `arrangement_dossiers`" ở migration 0023 vẫn sống | Do khóa ngoại CASCADE tự xóa; đổi mutation sang bảng không CASCADE (`project_assignment_history`) [XN] |
| Test lược đồ gốc 0001 vỡ khi xóa 6 bảng gốc | Test so `build_snapshot()` với `SCHEMA` trừ `BASELINE_TABLES` của 0024; CSDL ở head chỉ thiếu đúng 6 bảng đó [XN] |
| `git add docs/...` báo bị ignore kể cả file đã theo dõi | Dùng `git add -f` [XN] |

### 5.2 Chưa giải quyết / cần kiểm lại
| # | Vấn đề | Mức | Căn cứ |
|---|---|---|---|
| 1 | Migration **0021, 0023, 0024 xóa dữ liệu**; 0025 không chuyển phân công theo hộp (nhân viên phải xin lại việc), 0026 tính trạng thái Chuẩn hóa / Bàn giao từ các hộp; máy chủ tự nâng khi khởi động. Máy chủ thật đang ở revision nào: **[?]** | Cao | runbook |
| 2 | Chưa nâng thử trên **bản sao CSDL thật** của khách. Lát PG1 (07/12) sửa lỗi PostgreSQL dừng ở 0022 (mã revision 0023 dài 37 > 32 ký tự) và đã nâng thử trên PostgreSQL 16 thật: CSDL trống lên 0024, CSDL đang ở 0022 lên 0024 (CSDL không có dữ liệu nghiệp vụ) | Cao | [XN PG1: PostgreSQL 16.15 trong sandbox] |
| 3 | `templates/UBND.xlsx` (dữ liệu thật) đã gỡ khỏi Git nhưng **lịch sử Git cũ vẫn còn**; xóa khỏi lịch sử = sửa lịch sử đã push, cần người dùng quyết | TB | [TL: NN1] |
| 4 | `server/settings.py` có giá trị mặc định `DATABASE_URL` dev chứa tên/mật khẩu PostgreSQL cục bộ (chỉ dùng khi không phải production). Chưa kiểm máy chủ thật có dùng cùng mật khẩu không | TB | [XN đọc code; giá trị không chép ra đây] |
| 5 | `requirements.txt` không ghim phiên bản; test chỉ chạy trên phiên bản mới nhất của sandbox, khác bản đóng gói | TB | [XN] |
| 6 | CI không chạy test; 3 file test cần tkinter (`test_export_process_safety`, `test_packaging_runtime`, `test_server_runtime`) chỉ chạy trên Windows, gate trên Linux bỏ qua | TB | [XN] |
| 7 | Báo cáo đồ án (Google Docs của người dùng, **không nằm trong repo**) còn số liệu cũ: "~115 API", 47 bảng, 21 migration; vài hình chụp trước khi thu hẹp phạm vi | TB | [XN phiên trước; số mới ở mục 7] |
| 8 | ~~Tài liệu thiết kế mục "Việc sau 10/10" còn câu về "luồng cũ"~~: đã xóa câu đó ở XH9c | – | [XN] |
| 9 | `docs/handover/` (6 file nháp viết theo commit `4ca98fd`, chưa từng commit) đã xóa theo yêu cầu người dùng 07/12/2026 | – | [XN] |
| 10 | Đóng gói Windows (PyInstaller/Inno Setup), host console, Caddy chưa chạy thử trong các phiên gần đây | [?] | |
| 11 | ~~Hộp đã tải nhưng bị xóa hết PDF vẫn được tự giao~~: hết từ XH3 (bỏ tự chia) | – | [XN] |

---

## 6. CÔNG VIỆC ĐANG DỞ

- **Bước hiện tại:** đã xong XH0–XH9 (giao việc theo bộ hồ sơ). Không có code dở.
- **Việc kế tiếp chưa có lát nào được giao.** Ứng viên, theo thứ tự ưu tiên đề xuất (đều cần người dùng xác nhận):
  1. Tập dượt kịch bản demo (`docs/plans/kich-ban-demo-hoi-dong.md` mục E): bảng C chưa chạy lại cả lượt sau XH9b.
  2. Chuẩn bị cập nhật máy chủ thật: sao lưu CSDL, chạy câu kiểm hộp `::muc-luc/` trong runbook, xác nhận chấp nhận mất dữ liệu
     0023/0024 và việc phân công theo hộp cũ hết hiệu lực (0025, nhân viên xin lại việc).
  3. Hỏi người dùng nội dung **NN3** (đã duyệt, chưa làm, không có mô tả trong repo).
  4. Chạy gate trên laptop Windows (3 file test tkinter).
  5. Cập nhật báo cáo đồ án theo số liệu mới (mục 7) — báo cáo ở Google Docs của người dùng.
  6. Cột `project_cases.assigned_*_user_id`, bảng `case_input_assignments` không còn dùng (D8): xóa hay giữ là việc của người dùng quyết.

---

## 7. DATABASE VÀ API

### 7.1 Cấu trúc [XN trên `0a8f25f`]
- **39 bảng** [XN XH9c: đếm trên SQLite ở head], migration **0001 → 0026**, `HEAD_REVISION = "0026_project_stage_states"`.

| Nhóm | Bảng |
|---|---|
| Tài khoản, phiên | `users`, `user_login_sessions`, `user_lock_events`, `api_rate_limit_buckets` |
| Biểu mẫu, từ điển | `templates`, `dictionaries`, `dictionary_items` |
| Dự án | `projects`, `project_policies`, `project_members`, `project_stages`, `project_stage_states`, `project_stage_events` (XH8: Chuẩn hóa, Bàn giao theo dự án) |
| Hộp, quy trình | `project_cases`, `case_stage_states`, `case_stage_events`, `case_input_assignments` (không còn dùng), `project_assignment_history`, `dossier_assignments` (giao theo bộ, từ XH2) |
| Mục lục | `arrangement_imports`, `arrangement_dossiers` |
| PDF, tải lên | `project_report_units`, `project_document_assets`, `project_upload_sessions`, `project_upload_files`, `project_pdf_deletion_audit` |
| Tài liệu gắn PDF | `assigned_documents`, `assigned_document_paths`, `assigned_document_folders`, `assigned_document_review_assignments` |
| Bản nhập, kiểm duyệt | `submissions`, `submission_quality_assessments`, `submission_review_histories`, `submission_review_field_histories`, `submission_review_seen`, `submission_review_assignments`, `submission_view_presence` |
| Check nhập | `case_entry_qc_results` (theo hộp, không còn ghi), `dossier_entry_qc_results` (theo bộ, từ XH5) |

### 7.2 Quan hệ chính [XN]
- `projects` 1–n `project_cases` (hộp, `case_key` = thư mục, ví dụ `2020/003`).
- `project_cases` 1–n `project_report_units` 1–n `project_document_assets` (PDF) → `assigned_documents` → `submissions`.
- `project_cases` 1–n `arrangement_dossiers` (khóa dự án–năm–hộp–hồ sơ–hậu tố), `case_stage_states`, `case_stage_events`,
  `case_input_assignments`, `case_entry_qc_results` (đều `ON DELETE CASCADE`); `project_assignment_history`, `project_pdf_deletion_audit`
  tham chiếu hộp **không** CASCADE.
- Bộ hồ sơ (XH): `dossier_assignments`, `dossier_entry_qc_results` gắn (`case_id` CASCADE theo hộp, `folder_key`); `project_stage_states`,
  `project_stage_events` CASCADE theo dự án. [XN XH9c: thử trên PostgreSQL 16 sandbox ở XH1, XH8]
- `project_policies.project_id` CASCADE theo dự án; cột còn: `error_threshold_percent`, `box_deadline_days`, `organ_code`, `file_notation`.

### 7.3 Migration gần đây và lưu ý
| Rev | Nội dung |
|---|---|
| 0021 | Xóa dữ liệu 3 bước Chỉnh lý/Scan/Check scan; xóa bảng gói scan, sổ giao nhận giấy |
| 0022 | Xóa cột `project_policies.export_profile` (khối Đảng) |
| 0023 | Xóa hộp "Chờ PDF" (`case_key LIKE '::muc-luc/%'`) chưa có đơn vị báo cáo/PDF, cùng dòng gắn theo; bước xuống không làm gì |
| 0024 | Xóa 12 bảng (chi trả 3, check vòng 2 2, thông báo 2, nhập thư mục máy chủ 2, `project_stage_members`, `tasks`, `user_capabilities`) và 5 cột chính sách; bước xuống tạo lại rỗng |
| 0025 | XH1: thêm `dossier_assignments` (giao theo bộ hồ sơ, một dòng hiệu lực mỗi (bộ, vai trò)), `dossier_entry_qc_results` (Check nhập theo bộ, có người/thời điểm xác nhận), cột `project_assignment_history.folder_key`; chỉ thêm, không chuyển dữ liệu (D8); dùng từ XH2 |
| 0026 | XH8: thêm `project_stage_states`, `project_stage_events`; tính trạng thái Chuẩn hóa / Bàn giao của dự án từ các hộp (mọi hộp Xong → Xong; có hộp đã bắt đầu → Đang làm; còn lại Chờ) bằng một câu SQL; dòng theo hộp giữ nguyên; bước xuống bỏ hai bảng. Đã thử trên PostgreSQL 16 (sandbox) |
- Lưu ý khi đổi CSDL: migration mới + nâng `HEAD_REVISION`; không import `server.*`; test cả SQLite (`PRAGMA foreign_keys=ON` khi xóa dữ liệu)
  lẫn SQL PostgreSQL ngoại tuyến (`tests/test_migrations_postgres_offline.py`); thêm câu cảnh báo vào runbook nếu xóa dữ liệu.
- CSDL ở head **thiếu 6 bảng gốc so với `schema_0001`** (đúng thiết kế). `validate_existing_database` chỉ dùng khi adopt CSDL chưa có `alembic_version`.

### 7.4 API [XN qua OpenAPI]
**109 thao tác** (phương thức + đường dẫn) dưới `/api` trong OpenAPI [XN XH9c]; theo đoạn đầu đường dẫn: `projects` 48 (gồm quy trình
và bộ hồ sơ của dự án), `submissions` 14, `users` 9, `templates` 9, `dictionaries` 4, `export-jobs` 3, `project-upload-sessions` 3,
`session` 2, `files` 2, `documents` 2, `workflow` 2, còn lại 1 mỗi loại. (Số 102 trước đây đếm theo router, cách đếm khác.) Danh sách đầy đủ: chạy app rồi mở OpenAPI
(nếu `API_DOCS_ENABLED`) hoặc `app.openapi()`.

### 7.5 Xác thực, phân quyền [XN]
- JWT `Authorization: Bearer`, phiên lưu `user_login_sessions` (heartbeat, đóng phiên, hết hạn khi rảnh), giới hạn số phiên mỗi tài khoản.
- Đăng nhập sai đếm bằng Redis nếu có `REDIS_URL`, không thì CSDL; khóa tài khoản thu hồi mọi phiên ngay.
- Dependency trong `server/routers/auth.py`: `get_current_user` trả `{id, username, full_name, role, session_id}` (không có `account_type`),
  `get_admin_user`, `get_input_user`; quyền theo dự án qua `project_access_service`.

---

## 8. QUY TẮC LÀM VIỆC

### 8.1 Quy trình (bắt buộc, từ `AGENTS.md`) [XN]
- Nhánh làm việc: **`main`**. Mỗi nhiệm vụ chia **lát** ghi ở `docs/plans/STATUS.md`. Mỗi lát: sửa → **commit** → `python scripts/gate.py`
  phải in **"KẾT QUẢ CỔNG: ĐẠT"** → push. Cây chưa commit thì gate đầy đủ báo KHÔNG ĐẠT.
- Lúc làm chỉ chạy test mục tiêu; gate đầy đủ cuối lát. Mỗi lát thử **mutation** (sửa code cho sai, test phải FAIL; mutation sống = thiếu test).
- Báo cáo cuối lát theo mẫu trong `AGENTS.md` (LÁT / Commit / Checklist / Mutation / đầu ra gate nguyên văn). Chỉ ghi ✅ cho việc có trong commit.
- Sau mỗi nhiệm vụ chỉ người dùng các bước bấm trên web; không viết bước web cho phần không có giao diện; không nói đã kiểm trình duyệt nếu chưa chạy.
- `docs/`, `AGENTS.md`, `CLAUDE.md` nằm trong `.gitignore`: thêm/sửa file ở đó phải `git add -f`.

### 8.2 Quy ước code [XN]
- Python: tách tầng như mục 3.2; service quyết định commit.
- Test: SQLite tạm; dùng fixture `db` trong `tests/conftest.py`; cấm `create_all/drop_all` trên engine toàn cục; cấm ghi file vào repo (dùng `tmp_path`).
  Người dùng giả giống hệt `get_current_user`.
- Frontend: CSP như mục 3.2; `index.html` (nhân viên) không có `project_management.js`, `project_workflow.js`, `formatVietnamDateTime`;
  không chép khối HTML/script giữa trang; nâng `?v=` khi sửa JS.
- Đặt tên: mã lát dạng chữ + số (T1, R2, NN1, X2…); migration `NNNN_mo_ta_tieng_anh.py`; chữ hiển thị, comment nghiệp vụ, commit message tiếng Việt.

### 8.3 Chạy dự án [XN]
```
pip install -r requirements.txt          # OCR thật: thêm requirements-ocr.txt + Tesseract, gói vie
npm install                              # pyright (tùy chọn)
python scripts/gate.py                   # cổng đầy đủ (tự ép DATABASE_URL=sqlite:///:memory:)
python scripts/gate.py --static          # chỉ luật tĩnh
python scripts/gate.py tests/test_x.py   # luật tĩnh + selfcheck + pytest các file này
DOCOPS_DEMO_PASSWORD=<từ 12 ký tự> python scripts/demo_data.py seed <thư mục mới>
python scripts/demo_data.py serve <thư mục đó>      # http://127.0.0.1:8000, tài khoản admin / nva / nvb
python run_server.py                     # dev: 127.0.0.1:8000, tự nâng migration; cần DATABASE_URL (mặc định trỏ PostgreSQL cục bộ)
```
### 8.4 Biến môi trường (tên, không có giá trị) [XN một phần từ `server/settings.py`]
`APP_ENV`, `DATABASE_URL`, `SECRET_KEY` (production bắt buộc, ≥ 32 byte), `REDIS_URL`, `PDF_STORAGE_PATH`, `TEMPLATE_STORAGE_PATH`,
`DOCUMENT_SOURCE_ROOT`, `EXPORT_WORK_DIR`, `LOG_DIR`, `LOG_MAX_BYTES`, `LOG_BACKUP_COUNT`, `CORS_ORIGINS`, `DB_POOL_SIZE`,
`DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_POOL_RECYCLE`, `HEAVY_API_RATE_LIMIT`, `LOGIN_MAX_FAILURES`, `HOST`, `PORT`, `MULTIPROCESS_LOGGING`.
Phiên trước còn ghi thêm (chưa kiểm lại trong phiên này): `HANDOVER_DIR`, `LOG_LEVEL`, `API_DOCS_ENABLED`, `DOCUMENT_UPLOAD_MAX_BYTES`,
`ACCESS_TOKEN_EXPIRE_MINUTES`, `SESSION_IDLE_TIMEOUT_MINUTES`, `UVICORN_WORKERS`, `PUBLIC_HOSTNAME`… [TL]

### 8.5 Không làm nếu chưa có đồng ý của người dùng
- Push lên nhánh khác `main`, tạo PR, force push, sửa lịch sử (kể cả để xóa `UBND.xlsx` khỏi lịch sử).
- Xóa/đổi dữ liệu hoặc bảng (migration xóa dữ liệu), đổi kiến trúc, đổi quy tắc nghiệp vụ, thêm/bỏ chức năng.
- Gửi dữ liệu dự án ra dịch vụ ngoài; sửa báo cáo Google Docs của người dùng.
- Xóa file người dùng tạo (ví dụ `thesis/`).

---

## 9. THÔNG TIN CẦN LƯU Ý

### 9.1 Dễ bị bỏ sót
- Nhánh `claude/nice-hamilton-7pg8bk` **là lịch sử**: trên GitHub đứng ở `4ca98fd` (cũ hơn `main` 38+ commit), bản cục bộ ở `886c646`.
  Hook của môi trường có thể nhắc "push nhánh này" — người dùng chưa yêu cầu; đừng làm tiếp trên đó.
- Môi trường cloud của phiên mới có thể ghi một nhánh khác trong lời nhắc hệ thống; `AGENTS.md` nói `main` và người dùng đã cho push
  `main` trong phiên 07/12. Nếu hai chỉ dẫn mâu thuẫn, **hỏi người dùng** trước khi push.
- Sau `git pull` trên máy có biểu mẫu `templates/UBND.xlsx`, file bị xóa khỏi thư mục làm việc (NN1); lệnh lấy lại ghi trong STATUS (NN1, commit `886c646`).
- `test_demo_data` cần biểu mẫu demo; script lấy từ `docs/standards/Mau_Ho_So_Van_Ban.xlsx`.
- Gate báo "Selfcheck JS (82 file)" còn `node tests/run_selfchecks.js` báo 81/81 (khác cách đếm). [XN]
- Báo cáo đồ án ở Google Docs của người dùng (ngoài repo); `thesis/` chỉ chứa đề cương cũ 10/2026.

### 9.2 Giả định chưa xác nhận
- Số liệu "OCR gợi ý 6 ô, dưới 1 giây/văn bản", "khoảng 167.000 dòng .py/.js/.html trong Git" lấy từ bản tóm tắt người dùng dán vào hội thoại;
  phiên này **chưa đo lại**. [TL]
- Máy chủ thật đang chạy commit/revision nào; PostgreSQL thật phiên bản mấy (tài liệu ghi đã thử trên PostgreSQL 16). [?]
- Có hộp `::muc-luc/` nào trên CSDL thật không (sẽ bị 0023 xóa). [?]

### 9.3 Cần hỏi người dùng trước khi làm
1. Nội dung lát **NN3** (và có duyệt **N4** không).
2. Thời điểm và cách cập nhật máy chủ thật (đã sao lưu chưa; chấp nhận mất dữ liệu 0023/0024).
3. Có xóa `UBND.xlsx` khỏi lịch sử Git không (phải sửa lịch sử đã push).
4. Có cập nhật báo cáo đồ án/slide theo số liệu mới không.

---

## 10. HƯỚNG DẪN TIẾP TỤC

### 10.1 Đọc trước (theo thứ tự)
1. `HANDOVER.md` (file này) — bức tranh chung.
2. `AGENTS.md` — luật làm việc, bài học review, mẫu báo cáo (bắt buộc).
3. `docs/plans/STATUS.md` — đọc phần cuối: "Thu hẹp phạm vi 04/12", các lát 05/12, "Khối Nhà nước", "Xóa phần còn sót… (X1, X2)",
   các lát XH0–XH9 (giao việc theo bộ hồ sơ); kế hoạch `docs/plans/2026-12-07-giao-viec-theo-bo-ho-so.md`.
4. `docs/plans/2026-12-04-thu-hep-pham-vi.md` — phạm vi giữ/bỏ.
5. `docs/plans/2026-10-01-digitization-pipeline-design.md` (khung "Phạm vi hiện tại", "Quyết định đã chốt") và
   `docs/standards/QC-01_quy_chuan_mac_dinh.md` — quy tắc nghiệp vụ.
6. `docs/plans/runbook-trien-khai.md` — trước mọi việc liên quan máy chủ thật.
7. `git log -8 --stat`.

### 10.2 Các bước bắt đầu phiên mới
1. `git fetch origin && git checkout main && git pull --ff-only origin main`; kiểm `git log -1` ≥ `6385bb0` (XH9c sau đó).
2. Cài môi trường (mục 8.3), chạy `python scripts/gate.py`; phải thấy "Cổng chạy trên commit … (cây sạch)" và "KẾT QUẢ CỔNG: ĐẠT".
3. Hỏi người dùng việc tiếp theo (mục 9.3); không tự chọn lát.
4. Với mỗi lát: ghi vào STATUS.md → sửa → test mục tiêu → mutation → commit → gate → push `main` → báo cáo theo mẫu → bước kiểm trên web.

---

## DANH SÁCH QUAN TRỌNG NHẤT (đọc nếu chỉ có 1 phút)
1. Phần mềm chỉ còn **4 bước**: Nhập liệu → Check nhập liệu (một vòng, ngưỡng mặc định 5%) → Chuẩn hóa → Bàn giao; **chỉ khối Nhà nước**.
2. Làm trên **`main`**, theo **lát** ghi ở `docs/plans/STATUS.md`; commit **trước**, rồi `python scripts/gate.py` phải in **"KẾT QUẢ CỔNG: ĐẠT"**, rồi mới push.
3. **Schema 0001 đóng băng**; thay đổi CSDL = migration mới (head hiện `0026_project_stage_states`), không import `server.*`, test cả SQLite (bật khóa ngoại) và SQL PostgreSQL.
4. Migration 0021/0023/0024 **xóa dữ liệu** và máy chủ tự nâng khi khởi động → **sao lưu CSDL trước** khi cập nhật máy chủ thật.
5. **Tải PDF trước, nhập mục lục sau** (X1); số hồ sơ đánh liên tục trong năm; hộp = (năm, hộp); mã hồ sơ `{Mã cơ quan}.{Năm}.{Số HS}`.
6. Tách tầng router → service → repository (repository không commit; router/service không `.query(`); frontend JS thuần theo CSP, nâng `?v=`.
7. **Không** commit dữ liệu thật, không PR, không force push, không sửa lịch sử; nghiệp vụ chưa rõ thì **hỏi**.
8. Việc treo: **NN3 chưa rõ nội dung**, N4 chưa duyệt, chưa nâng thử bản sao CSDL thật của khách, chưa chạy gate trên Windows sau X1/X2/XH, chưa tập dượt lại kịch bản demo sau XH9, báo cáo đồ án còn số cũ.
9. Số liệu hiện tại [XN XH9c]: 39 bảng, 26 migration, 109 thao tác API, 780 pytest + 85 selfcheck (gate ĐẠT trên `6385bb0`).
   Giao việc **theo bộ hồ sơ, nhân viên tự xin**; Check nhập theo bộ; Chuẩn hóa, Bàn giao theo cả dự án.
10. Nhánh `claude/nice-hamilton-7pg8bk` chỉ là lịch sử; `HANDOVER.md` này đã commit trên `main`.
