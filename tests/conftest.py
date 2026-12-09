"""Cấu hình chung cho test.

Nạp server.main là gắn handler ghi log vào settings.log_dir (mặc định logs/ của repo).
Đặt LOG_DIR sang thư mục tạm TRƯỚC khi test nào import server, rồi xóa khi chạy xong.
"""
import os
import shutil
import tempfile

import pytest

TEST_LOG_DIR = tempfile.mkdtemp(prefix="docops-test-logs-")
os.environ["LOG_DIR"] = TEST_LOG_DIR
# Lát AI1: OCR mặc định "auto" dùng VietOCR khi máy đã tải mô hình (ocr_models/); test cố định Tesseract, test nào
# cần VietOCR thì tự đặt OCR_ENGINE / giả bộ đọc.
os.environ["OCR_ENGINE"] = "tesseract"


def pytest_sessionfinish(session, exitstatus):
    from server.logging_config import close_managed_logging_handlers

    close_managed_logging_handlers()
    shutil.rmtree(TEST_LOG_DIR, ignore_errors=True)


@pytest.fixture()
def db(tmp_path):
    """Phiên SQLite tạm, đủ bảng theo models, đóng và giải phóng sau mỗi test.

    Dùng chung cho các file test; file nào cần thêm (khóa ngoại, biến môi trường...) thì tự định nghĩa fixture riêng.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from server.database import Base

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
