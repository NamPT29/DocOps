"""Thư mục chứa file biểu mẫu Excel (TEMPLATE_STORAGE_PATH, mặc định "templates").

Mọi chỗ đọc/ghi biểu mẫu đi qua đây để cùng một thư mục với project_service, export_worker...
Đọc biến môi trường mỗi lần gọi (giống các service khác) để máy chủ đóng gói, dữ liệu demo và test
đổi thư mục được mà không phải nạp lại module.
"""
from __future__ import annotations

import os
from pathlib import Path


def template_storage_dir() -> Path:
    return Path(os.getenv("TEMPLATE_STORAGE_PATH") or "templates")


def template_file_path(filename: str) -> str:
    return str(template_storage_dir() / filename)
