"""scripts/demo_data.py dựng đúng trạng thái demo trong thư mục tạm."""
import json
import os
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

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
        # Hộp chỉ có khi đã tải PDF (lát X1); khóa hộp là thư mục <Năm>/<Hộp>.
        row, = db.execute(
            "select id from project_cases where project_id = ? and case_key like ?",
            (project_id, f"%{box:03d}")).fetchall()
        return row[0]

    def stage(project_id, key):
        # XH8 (D5): Chuẩn hóa, Bàn giao theo cả dự án.
        row = db.execute(
            "select status from project_stage_states where project_id = ? and stage_key = ?",
            (project_id, key),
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
    # Lát X1: không còn hộp "Chờ PDF"; chỉ hộp 3 đã tải PDF, có mục lục.
    keys = [row[0] for row in db.execute(
        "select case_key from project_cases where project_id = ? order by id", (core_id,))]
    assert keys == ["2020/003"]
    assert [row[0] for row in db.execute(
        "select distinct box_number from arrangement_dossiers where project_id = ?", (core_id,))] == [3]
    # XH9: "DEMO – Phần lõi" không giao sẵn bộ nào (nhân viên tự xin khi demo).
    assert db.execute("select count(*) from dossier_assignments where project_id = ?", (core_id,)).fetchone()[0] == 0
    # Dự án bàn giao đi đúng luồng tự xin: Nhân viên A xin để nhập, Nhân viên B xin để kiểm.
    history = db.execute(
        "select h.assignment_role, h.reason, u.username from project_assignment_history h "
        "join users u on u.id = h.to_user_id where h.project_id = ? order by h.id", (handover_id,)).fetchall()
    assert [tuple(row) for row in history] == [("input", "self_request", "nva"), ("reviewer", "self_request", "nvb")]

    # Dự án bàn giao: đi hết các bước, đã đóng gói có mã băm và đã khóa.
    assert stage(handover_id, "normalization") == "done" and stage(handover_id, "handover") == "done"
    assert db.execute("select handover_locked_at from projects where id = ?", (handover_id,)).fetchone()[0]
    manifest, = (root / "ban_giao").rglob("SHA256SUMS.txt")
    assert len(manifest.read_text(encoding="utf-8").splitlines()) == 2
    statuses = {row[0] for row in db.execute(
        "select s.status from submissions s join project_document_assets a "
        "on a.assigned_document_id = s.assigned_document_id where a.project_id = ?", (handover_id,))}
    assert statuses == {"completed"}
    # Số hồ sơ đánh liên tục trong năm (mã hồ sơ không có số hộp, QC-03): không trùng mã khi chuẩn hóa/đóng gói.
    # Mục lục chỉ có hộp 3 (hộp đã tải PDF); hộp 1–2 giữ số 1–6 nên hộp 3 bắt đầu từ 7.
    numbers = [row[0] for row in db.execute(
        "select dossier_number from arrangement_dossiers where project_id = ? order by box_number, dossier_number",
        (core_id,))]
    assert numbers == [7, 8]
    assert "core_project" in json.dumps(result.stdout) or "Đã dựng" in result.stdout

    # Một cơ quan giả cho mọi dự án demo; dự án đã bàn giao nhập đúng theo đáp án (metadata có nội dung như thật).
    assert {row[0] for row in db.execute("select organ_code from project_policies")} == {"H99.12"}
    entered = " ".join(row[0] for row in db.execute(
        "select s.data_json from submissions s join project_document_assets a "
        "on a.assigned_document_id = s.assigned_document_id where a.project_id = ?", (handover_id,)))
    assert "Công tác văn thư, lưu trữ năm 2019" in entered and "/KH-BM" in entered
    assert "Dữ liệu giả lập" not in entered
    db.close()

    # Bộ dữ liệu tải lên: thư mục <Năm>/<Hộp>/<Hồ sơ> (bù số 0) khớp mục lục kèm theo, số tờ = số PDF.
    from openpyxl import load_workbook

    from server.services.arrangement_catalog_parser import parse_catalog_workbook

    kit = root / "bo_tai_len"
    pdfs = sorted(pdf.relative_to(kit / "PHONG_BO_MAU").as_posix() for pdf in (kit / "PHONG_BO_MAU").rglob("*.pdf"))
    assert pdfs == ["2021/001/01/01.pdf", "2021/001/01/02.pdf", "2021/001/02/01.pdf", "2021/001/02/02.pdf",
                    "2021/002/03/01.pdf"]
    sheet = load_workbook(kit / "muc_luc_PHONG_BO_MAU.xlsx").active
    header = [cell.value for cell in sheet[1]]
    rows = [dict(zip(header, values)) for values in sheet.iter_rows(min_row=2, values_only=True)]
    per_folder = {}
    for path in pdfs:
        year, box, dossier, _name = path.split("/")
        key = (int(year), int(box), int(dossier))
        per_folder[key] = per_folder.get(key, 0) + 1
    assert {(row["Năm"], row["Hộp số"], row["Hồ sơ số"]): row["Số tờ"] for row in rows} == per_folder
    assert [row["Hồ sơ số"] for row in rows] == [1, 2, 3], "số hồ sơ liên tục trong năm"
    assert rows[0]["Tiêu đề hồ sơ"] == "Kế hoạch, báo cáo công tác văn thư, lưu trữ năm 2021"
    # Khối Nhà nước, cấp Bộ, tên giả có ghi "giả lập" (không bị hiểu là tài liệu của một Bộ thật).
    assert {row["Tên phông"] for row in rows} == {"Bộ Mẫu (giả lập)"}
    assert all(row["Thời gian bắt đầu"].endswith("/2021") and row["Thời gian kết thúc"].endswith("/2021")
               for row in rows)
    today = date.today()
    assert parse_catalog_workbook((kit / "muc_luc_PHONG_BO_MAU.xlsx").read_bytes(), today=today).errors == []
    # Mục lục cố ý sai để cho xem Xem trước bắt lỗi: ngày không có thật, đánh lại số hồ sơ ở hộp 2.
    wrong = parse_catalog_workbook((kit / "muc_luc_CO_LOI.xlsx").read_bytes(), today=today).errors
    assert [(error["row"], error["column"]) for error in wrong] == [(3, "Thời gian kết thúc"), (4, "Hồ sơ số")]

    # Phiếu đáp án: mỗi PDF một dòng, ký hiệu giữ "/" đầu như OCR điền.
    answers = load_workbook(kit / "dap_an_nhap_lieu.xlsx")
    kit_sheet = answers["PHONG_BO_MAU"]
    answer_header = [cell.value for cell in kit_sheet[1]]
    kit_rows = [dict(zip(answer_header, values)) for values in kit_sheet.iter_rows(min_row=2, values_only=True)]
    assert [row["File PDF"] for row in kit_rows] == pdfs
    assert kit_rows[0]["Ký hiệu của văn bản"] == "/KH-BM" and kit_rows[0]["Người ký"] == "Nguyễn Văn A"
    assert {row["Tên cơ quan, tổ chức ban hành văn bản"] for row in kit_rows} == {"BỘ MẪU"}
    assert all(row["Ký hiệu của văn bản"].endswith(("-BM", "BM-VP")) for row in kit_rows)
    assert [row["Thể loại văn bản"] for row in kit_rows] == ["Kế hoạch", "Báo cáo", "Tờ trình", "Quyết định", "Công văn"]

    update = {pdf.parent.relative_to(kit / "DEMO_LOI").as_posix() for pdf in (kit / "DEMO_LOI").rglob("*.pdf")}
    assert update == {"2020/001/01", "2020/001/02", "2020/001/03"}
    assert len(answers["DEMO_LOI"]["A"]) - 1 == len(list((kit / "DEMO_LOI").rglob("*.pdf")))
    assert "H99.12" in (kit / "HUONG_DAN.txt").read_text(encoding="utf-8")
    assert "bo_tai_len" in result.stdout


def test_dossier_content_stays_inside_its_year_and_reads_well_with_ocr():
    sys.path.insert(0, str(REPO))
    from scripts import demo_data

    seen = {}
    for number in range(1, 2 * len(demo_data.THEMES) + 1):
        content = demo_data.dossier_content(2021, number)
        dates = [tuple(map(int, doc["issuedDate"].split("/")))[::-1] for doc in content["documents"]]
        assert dates == sorted(dates) and all(year == 2021 for year, _month, _day in dates)
        assert (content["start"], content["end"]) == (content["documents"][0]["issuedDate"],
                                                      content["documents"][-1]["issuedDate"])
        assert content["sheets"] == len(content["documents"])
        for doc in content["documents"]:
            assert doc["code"] not in seen, f"số văn bản trùng: {doc['code']}"
            seen[doc["code"]] = number


def test_ocr_reads_every_document_used_in_the_demo(tmp_path, monkeypatch):
    """Các PDF bấm "Gợi ý thông tin văn bản" khi demo phải được đọc đúng cả 5 trường.

    Đã gặp: công văn ký hiệu "231/SNV" bị đọc thành "231/5NV" và mất trích yếu, nên công văn dùng "SNV-CCVTLT".
    Demo cấp Bộ (NN5): đầu văn bản một dòng "BỘ MẪU"; dòng "Số" phải ngang dòng ngày tháng như thể thức thật
    (cờ code_on_date_row), không thì trích yếu công văn lẫn vào dòng ngày và bị mất; ký hiệu "TTr-BMA" có lúc
    đọc thành "TT-BMA" nên dùng "BM".
    AI1: đo bằng bộ đọc của sản phẩm (VietOCR, OCR_ENGINE=auto khi có mô hình). Tesseract trên Windows đọc sai
    13/18 PDF demo nên không dùng làm chuẩn; VietOCR đọc "chỉnh lý" thành "chính lý" nên tổ công tác là "số hóa".
    Chạy được khi máy có Pillow, font tiếng Việt, onnxruntime, OpenCV (requirements-ocr.txt) và mô hình
    (scripts/download_ocr_models.py); không thì bỏ qua.
    """
    pytest.importorskip("PIL")
    pytest.importorskip("pypdfium2")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("cv2")
    sys.path.insert(0, str(REPO))
    from scripts import demo_data
    from server.services import document_ocr_service as ocr

    if not demo_data.has_vietnamese_pdf():
        pytest.skip("không có font tiếng Việt")
    monkeypatch.setenv("OCR_ENGINE", "vietocr")
    if not ocr.vietocr_available():
        pytest.skip("chưa tải mô hình OCR học sâu (scripts/download_ocr_models.py)")
    documents = (demo_data.box_documents(demo_data.KIT_YEAR, demo_data.KIT_BOXES)
                 + demo_data.box_documents(demo_data.DEMO_YEAR, demo_data.CORE_BOXES))
    wrong = {}
    for path, _content, document in documents:
        target = tmp_path / path.replace("/", "_")
        target.write_bytes(demo_data.document_pdf(document))
        result = ocr.recognize_document(target)
        fields = result.get("fields", result)
        bad = {key: fields.get(key) for key in ocr.FIELDS if (fields.get(key) or "").strip() != document[key]}
        if bad:
            wrong[document["code"]] = bad
    assert wrong == {}


def test_seed_refuses_a_non_empty_directory(tmp_path):
    (tmp_path / "existing.txt").write_text("x", encoding="utf-8")
    result = run_script("seed", str(tmp_path), env_extra={"DOCOPS_DEMO_PASSWORD": "MatKhauDemo2026"})
    assert result.returncode != 0
    assert not (tmp_path / "demo.sqlite3").exists()


def test_seed_rejects_short_password(tmp_path):
    result = run_script("seed", str(tmp_path / "demo"), env_extra={"DOCOPS_DEMO_PASSWORD": "short"})
    assert result.returncode != 0
    assert not (tmp_path / "demo" / "demo.sqlite3").exists()
