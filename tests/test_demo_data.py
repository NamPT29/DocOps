"""scripts/demo_data.py dựng đúng trạng thái demo trong thư mục tạm."""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def run_script(*args, env_extra=None):
    env = {k: v for k, v in os.environ.items() if k not in {"DATABASE_URL", "SECRET_KEY"}}
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, str(REPO / "scripts" / "demo_data.py"), *args],
        capture_output=True, text=True, encoding="utf-8", env=env, timeout=300,
    )


def test_seed_builds_core_and_locked_handover_projects(tmp_path):
    root = tmp_path / "demo"
    result = run_script("seed", str(root), env_extra={"DOCOPS_DEMO_PASSWORD": "MatKhauDemo2026"})
    assert result.returncode == 0, result.stderr[-2000:]

    db = sqlite3.connect(root / "demo.sqlite3")
    users = {row[0] for row in db.execute("select username from users")}
    assert users == {"admin", "nva", "nvb"}

    core_id, handover_id = (db.execute("select id from projects where name = ?", (name,)).fetchone()[0]
                            for name in ("DEMO – Phần lõi", "DEMO – Đã bàn giao"))

    def case_id(project_id, box):
        # Hộp tạo theo thứ tự mục lục; tên hiển thị đổi theo thư mục khi tải PDF lên.
        ids = [row[0] for row in db.execute(
            "select id from project_cases where project_id = ? order by id", (project_id,))]
        return ids[box - 1]

    def stage(project_id, box, key):
        row = db.execute(
            "select status from case_stage_states where case_id = ? and stage_key = ?",
            (case_id(project_id, box), key),
        ).fetchone()
        return row[0] if row else "pending"

    # Hộp 1 chờ nộp scan trực tiếp khi demo; thư mục scan đã có sẵn, hồ sơ 3 thiếu trang.
    assert stage(core_id, 1, "arrangement") == "done"
    assert stage(core_id, 1, "scan") == "pending"
    box1 = root / "scan" / "DEMO_LOI" / "nva" / "1"
    assert sorted(p.name for p in box1.iterdir()) == ["1", "2", "3"]
    assert len(list((box1 / "3").glob("*.pdf"))) == 3
    # Hộp 2 đã scan và lệch mục lục; hộp 3 đã qua Check scan và được giao nhập liệu.
    matches = dict(db.execute(
        "select p.case_id, p.match_status from case_scan_packages p "
        "join project_cases c on c.id = p.case_id where c.project_id = ?", (core_id,)))
    assert matches == {case_id(core_id, 2): "mismatch", case_id(core_id, 3): "matched"}
    assert stage(core_id, 3, "scan_qc") == "done"
    assert db.execute(
        "select count(*) from case_input_assignments where case_id = ? and ended_at is null",
        (case_id(core_id, 3),),
    ).fetchone()[0] == 1

    # Dự án bàn giao: đi hết các bước, đã đóng gói có mã băm và đã khóa.
    assert stage(handover_id, 1, "handover") == "done"
    assert db.execute("select handover_locked_at from projects where id = ?", (handover_id,)).fetchone()[0]
    manifest, = (root / "ban_giao").rglob("SHA256SUMS.txt")
    assert len(manifest.read_text(encoding="utf-8").splitlines()) == 2
    statuses = {row[0] for row in db.execute(
        "select s.status from submissions s join project_document_assets a "
        "on a.assigned_document_id = s.assigned_document_id where a.project_id = ?", (handover_id,))}
    assert statuses == {"completed"}
    db.close()
    assert "core_project" in json.dumps(result.stdout) or "Đã dựng" in result.stdout


def test_seed_refuses_a_non_empty_directory(tmp_path):
    (tmp_path / "existing.txt").write_text("x", encoding="utf-8")
    result = run_script("seed", str(tmp_path), env_extra={"DOCOPS_DEMO_PASSWORD": "MatKhauDemo2026"})
    assert result.returncode != 0
    assert not (tmp_path / "demo.sqlite3").exists()


def test_seed_rejects_short_password(tmp_path):
    result = run_script("seed", str(tmp_path / "demo"), env_extra={"DOCOPS_DEMO_PASSWORD": "short"})
    assert result.returncode != 0
    assert not (tmp_path / "demo" / "demo.sqlite3").exists()
