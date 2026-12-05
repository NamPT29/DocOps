"""F1: mọi chỗ đọc biểu mẫu dùng TEMPLATE_STORAGE_PATH (trước đây vài router đọc cứng "templates/" theo thư mục làm việc,
nên trên dữ liệu demo màn Kiểm duyệt báo "Không thể tự nhận diện biểu mẫu Excel")."""
import asyncio
import re
import shutil
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.database import Base
from server.models import Template
from server.routers import processing, templates
from server.services.template_cache_service import template_artifact_cache

REPO = Path(__file__).resolve().parents[1]
SAMPLE = REPO / "docs" / "standards" / "Mau_Ho_So_Van_Ban.xlsx"


@pytest.fixture()
def setup(tmp_path, monkeypatch):
    storage = tmp_path / "kho_bieu_mau"
    storage.mkdir()
    shutil.copy2(SAMPLE, storage / "Mau.xlsx")
    workdir = tmp_path / "noi_chay"  # thư mục làm việc KHÔNG có templates/
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    monkeypatch.setenv("TEMPLATE_STORAGE_PATH", str(storage))
    engine = create_engine(f"sqlite:///{(tmp_path / 'db.sqlite3').as_posix()}")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    template = Template(name="Mau.xlsx", filename="Mau.xlsx", is_active=True)
    db.add(template)
    db.commit()
    template_artifact_cache.invalidate(template.id)
    try:
        yield db, template, workdir
    finally:
        template_artifact_cache.invalidate(template.id)
        db.close()
        engine.dispose()


def test_schema_is_read_from_configured_storage(setup):
    db, template, workdir = setup
    result = asyncio.run(templates.get_template_schema(template.id, db=db))
    assert result["status"] == "ok"
    labels = [field["label"] for group in result["data"] for field in group.get("fields", [])]
    assert "Người ký" in labels
    assert not (workdir / "templates").exists()


def test_mappings_are_read_from_configured_storage(setup):
    db, template, _ = setup
    # Trước đây: 404 "Template file not found" vì tìm ở ./templates.
    processing.get_mappings(template.id, db)


def test_no_router_hardcodes_the_templates_folder():
    pattern = re.compile(r"""os\.path\.join\(\s*["']templates["']""")
    offenders = [
        str(path.relative_to(REPO))
        for path in (REPO / "server").rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
