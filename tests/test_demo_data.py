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

    # Quy trình chỉ còn 4 bước (lát T1): không còn bảng gói scan, không còn trạng thái 3 bước đã bỏ.
    tables = {row[0] for row in db.execute("select name from sqlite_master where type = 'table'")}
    assert not tables & {"case_scan_packages", "case_scan_files", "case_paper_handoffs"}
    assert db.execute(
        "select count(*) from case_stage_states where stage_key in ('arrangement', 'scan', 'scan_qc')"
    ).fetchone()[0] == 0
    assert {row[0] for row in db.execute("select stage_key from project_stages where project_id = ?", (core_id,))} \
        == {"data_entry", "entry_qc", "normalization", "handover"}
    # Hộp 1, 2 có mục lục và chờ tải PDF; hộp 3 đã tải PDF và được giao nhập liệu.
    keys = [row[0] for row in db.execute(
        "select case_key from project_cases where project_id = ? order by id", (core_id,))]
    assert [key.startswith("::muc-luc/") for key in keys] == [True, True, False]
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
    # Số hồ sơ đánh liên tục trong năm (mã hồ sơ không có số hộp, QC-03): không trùng mã khi chuẩn hóa/đóng gói.
    numbers = [row[0] for row in db.execute(
        "select dossier_number from arrangement_dossiers where project_id = ? order by box_number, dossier_number",
        (core_id,))]
    assert numbers == list(range(1, 9))
    db.close()
    assert "core_project" in json.dumps(result.stdout) or "Đã dựng" in result.stdout

    # Bộ tải lên dựng sẵn: thư mục <Năm>/<Hộp>/<Hồ sơ> khớp mục lục kèm theo, và bộ cập nhật PDF cho hộp 1 dự án lõi.
    from openpyxl import load_workbook

    kit = root / "bo_tai_len"
    folders = {pdf.parent.relative_to(kit / "PHONG_DEMO").as_posix() for pdf in (kit / "PHONG_DEMO").rglob("*.pdf")}
    sheet = load_workbook(kit / "muc_luc_PHONG_DEMO.xlsx").active
    header = [cell.value for cell in sheet[1]]
    rows = [dict(zip(header, values)) for values in sheet.iter_rows(min_row=2, values_only=True)]
    assert folders == {f"{row['Năm']}/{row['Hộp số']}/{row['Hồ sơ số']}" for row in rows}
    assert [row["Hồ sơ số"] for row in rows] == [1, 2, 3]
    update = {pdf.parent.relative_to(kit / "DEMO_LOI").as_posix() for pdf in (kit / "DEMO_LOI").rglob("*.pdf")}
    assert update == {"2020/1/1", "2020/1/2", "2020/1/3"}
    assert (kit / "HUONG_DAN.txt").is_file()
    assert "bo_tai_len" in result.stdout


def test_seed_refuses_a_non_empty_directory(tmp_path):
    (tmp_path / "existing.txt").write_text("x", encoding="utf-8")
    result = run_script("seed", str(tmp_path), env_extra={"DOCOPS_DEMO_PASSWORD": "MatKhauDemo2026"})
    assert result.returncode != 0
    assert not (tmp_path / "demo.sqlite3").exists()


def test_seed_rejects_short_password(tmp_path):
    result = run_script("seed", str(tmp_path / "demo"), env_extra={"DOCOPS_DEMO_PASSWORD": "short"})
    assert result.returncode != 0
    assert not (tmp_path / "demo" / "demo.sqlite3").exists()
