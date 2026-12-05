# DocOps – Hệ thống số hóa tài liệu lưu trữ

Phần mềm hỗ trợ số hóa hồ sơ lưu trữ: tải PDF theo cấu trúc `<Năm>/<Hộp>/<Hồ sơ>/*.pdf`,
nhập metadata văn bản theo biểu mẫu Excel (có OCR tiếng Việt gợi ý), kiểm tra chất lượng nhập liệu,
chuẩn hóa mã hồ sơ và đóng gói bàn giao (SHA-256, metadata, biên bản).

Quy trình (từ 04/12/2026): **Nhập liệu → Check nhập liệu → Chuẩn hóa → Bàn giao**.

## Thành phần
- `server/`: FastAPI + SQLAlchemy, chia router → service → repository.
- `migrations/`: Alembic (schema 0001 đóng băng; revision mới nhất ở `server/migration_runner.py`).
- `frontend/`: HTML/JS thuần, tuân thủ CSP (`admin.html`, `index.html` cho nhân viên, `login.html`).
- `scripts/`: cổng kiểm tra `gate.py`, `preflight.py`, `migrate_database.py`, dữ liệu demo `demo_data.py`, đo OCR.
- `docs/`: thiết kế, quy chuẩn QC-01, runbook triển khai, trạng thái công việc (`docs/plans/STATUS.md`).

## Chạy nhanh (máy phát triển)
```
pip install -r requirements.txt
npm install
python scripts/gate.py                     # toàn bộ kiểm tra, dùng SQLite trong bộ nhớ
python scripts/demo_data.py seed ../demo   # dữ liệu demo trong SQLite riêng
python scripts/demo_data.py serve ../demo  # http://127.0.0.1:8000
```
OCR thật cần thêm `pip install -r requirements-ocr.txt` (Tesseract, dữ liệu `vie`).

## Triển khai
Máy chủ Windows + PostgreSQL + Caddy: xem `docs/plans/runbook-trien-khai.md`
(sao lưu CSDL trước: máy chủ tự áp migration khi khởi động).

## Cho người/AI tiếp nhận
Đọc `AGENTS.md` trước tiên.
