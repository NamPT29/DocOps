"""requirements.txt phải đủ thư viện để máy mới chạy được máy chủ, demo và bộ test."""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _requirement_names(path: Path) -> set[str]:
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        match = re.match(r"[A-Za-z0-9_.\-]+", line)
        if match:
            names.add(match.group(0).lower().replace("_", "-"))
    return names


def test_requirements_cover_test_client_and_pdf_tools():
    names = _requirement_names(REPO / "requirements.txt")
    # starlette.testclient cần httpx; thiếu thì mọi test dùng TestClient lỗi lúc nạp.
    # pypdf dùng ở đóng gói bàn giao và scripts/demo_data.py.
    for required in ("fastapi", "pytest", "httpx", "pypdf", "openpyxl"):
        assert required in names, f"requirements.txt thiếu {required}"
