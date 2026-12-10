"""Gợi ý "Người ký" bằng OCR (lát OB8, người dùng đồng ý 10/12/2026).

Đọc khối chữ ký (góc dưới bên phải trang 1; trang 2, 3 đọc cả chiều cao vì chữ ký văn bản 2 trang thường ở
đầu trang 2): dòng chức vụ in hoa ("KT. BỘ TRƯỞNG", "THỨ TRƯỞNG", "VỤ TRƯỞNG"...) rồi họ tên ở dòng cuối.
Chỉ lấy họ tên (không lấy "KT.", "TL.", "TUQ.", chức vụ, học hàm "GS.TS.").

Khớp tên (người dùng chốt 10/12/2026): tên OCR đọc được so với tên "Người ký" đã nhập trong cùng dự án.
- Chỉ khớp khi khác rất ít: từng chữ khác nhau tối đa 1 ký tự (bỏ dấu), so từ cuối lên, ít nhất 2 chữ trùng
  ("Ắnh Đình Cần" -> "Trịnh Đình Cần"; "Chí Liêm" -> "Trần Chí Liêm").
- Nhiều người khác nhau cùng khớp như nhau: không đoán, điền đúng chữ OCR (nếu đủ 3 chữ) hoặc để trống.
- Nhiều cách viết của cùng một người (khác dấu): lấy cách viết được nhập nhiều nhất trong dự án.
- Không khớp được: chỉ điền khi OCR ra đủ 3 chữ trở lên (tên 2 chữ hay là địa danh "Hà Nội", "Việt Nam").
Đo trên 111 văn bản thật Bộ Y tế: docs/ket-qua-ocr-sohoaocr.md, mục "Người ký".
"""

from collections import Counter
import json
import re
import unicodedata

from server.repositories.document_repository import DocumentRepository
from server.repositories.normalization_repository import NormalizationRepository
from server.repositories.submission_quality_repository import SubmissionQualityRepository

SIGNER_LABEL = "Người ký"
# Dòng chức vụ của khối chữ ký. OCR hay đọc "TRƯỞNG" thành "TRƯỚNG", "TRUONG".
TITLE = re.compile(r"TR[ƯU][ỞỚỜỎ]NG|GIÁM ĐỐC|CHÁNH|CHỦ TỊCH|\bKT\b|\bTL\b|\bTUQ\b")
SPLIT = re.compile(r"[\s.,;:>=\"'”“_\-—…/\\|*#~`^]+")
# Chữ viết hoa đầu nhưng không phải họ tên: chức vụ, đơn vị ("Phó Trưởng Ban"), địa danh ("Tp Hồ Chí Minh").
NOT_NAME_WORDS = {"pho", "truong", "ban", "giam", "doc", "chu", "tich", "thu", "bo", "vu", "cuc", "so", "vien",
                  "tp", "tinh", "thanh", "huyen", "quan", "xa", "phuong"}
PLACES = ("ho chi minh", "ha noi", "viet nam", "da nang", "hai phong", "can tho")
MIN_RAW_WORDS = 3  # điền chữ OCR khi không khớp được tên nào: cần đủ 3 chữ
MIN_MATCH_WORDS = 2


def plain(value) -> str:
    text = unicodedata.normalize("NFD", str(value or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def _name_word(token: str) -> bool:
    return len(token) >= 2 and token.isalpha() and token[0].isupper() and token[1:].islower()


def name_tail(line: str) -> str:
    """Họ tên ở cuối một dòng: các chữ viết hoa chữ cái đầu liền nhau ở cuối dòng, 2 đến 5 chữ."""
    words = []
    for token in reversed([token for token in SPLIT.split(line.strip()) if token]):
        if not _name_word(token):
            break
        words.append(token)
    name = " ".join(reversed(words))
    if not 2 <= len(words) <= 5 or any(plain(word) in NOT_NAME_WORDS for word in words):
        return ""
    return "" if plain(name).endswith(PLACES) else name


def signer_from_text(text: str) -> str:
    """Họ tên người ký trong chữ OCR của vùng chữ ký: dòng họ tên cuối cùng sau dòng chức vụ đầu tiên."""
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    title = next((index for index, line in enumerate(lines) if TITLE.search(line.upper())), None)
    if title is None:
        return ""
    names = [name for name in (name_tail(line) for line in lines[title + 1:]) if name]
    return names[-1] if names else ""


def _edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def matched_words(raw: str, name: str) -> int:
    """Số chữ cuối khớp (mỗi chữ khác tối đa 1 ký tự, bỏ dấu); dưới 2 chữ thì 0."""
    got, known = plain(raw).split(), plain(name).split()
    for count in range(min(len(got), len(known)), MIN_MATCH_WORDS - 1, -1):
        if all(_edit_distance(a, b) <= 1 for a, b in zip(got[-count:], known[-count:])):
            return count
    return 0


def snap_signer(raw: str, known: Counter) -> str | None:
    """Tên đã nhập khớp với chữ OCR; không khớp hoặc khớp nhiều người như nhau thì None."""
    scored = [(matched_words(raw, name), count, name) for name, count in known.items() if name]
    scored = [item for item in scored if item[0]]
    if not scored:
        return None
    top = max(item[0] for item in scored)
    best = [item for item in scored if item[0] == top]
    if len({plain(name) for _words, _count, name in best}) > 1:
        return None
    return max(best, key=lambda item: item[1])[2]


def choose_signer(candidates, known: Counter) -> tuple[str, bool]:
    """(Người ký gợi ý, có khớp tên đã nhập không). Ứng viên theo thứ tự đọc; ứng viên đầu khớp được thì lấy."""
    candidates = [candidate for candidate in candidates or [] if candidate]
    for candidate in candidates:
        snapped = snap_signer(candidate, known)
        if snapped:
            return snapped, True
    raw = next((candidate for candidate in candidates if len(candidate.split()) >= MIN_RAW_WORDS), "")
    return raw, False


def known_signers(db, *, document_id: int | None) -> Counter:
    """Số lần mỗi cách viết "Người ký" đã được lưu trong dự án của file (bản lưu mới nhất của từng file)."""
    from server.services.handover_package_service import clean_text, vb_field_columns

    project = SubmissionQualityRepository(db).project_for_document(document_id)
    if project is None:
        return Counter()
    try:
        schema = json.loads(project.form_schema_json_snapshot or "[]")
    except (TypeError, ValueError):
        return Counter()
    column = vb_field_columns(schema).get(SIGNER_LABEL)
    if not column:
        return Counter()
    repository = NormalizationRepository(db)
    documents = {asset.assigned_document_id for asset in repository.active_assets(project.id)
                 if asset.assigned_document_id is not None and asset.assigned_document_id != document_id}
    names = Counter()
    for raw in repository.latest_submission_data_by_document(documents).values():
        try:
            data = json.loads(raw or "{}")
        except (TypeError, ValueError):
            continue
        name = clean_text(data.get(column, "")) if isinstance(data, dict) else ""
        if name:
            names[name] += 1
    return names


def signer_for_document(db, *, uuid_filename: str, candidates) -> tuple[str, bool]:
    """Người ký gợi ý cho file: khớp ứng viên OCR với tên đã nhập trong dự án của file."""
    if not any(candidates or []):
        return "", False
    document = DocumentRepository(db).get_by_uuid(uuid_filename)
    return choose_signer(candidates, known_signers(db, document_id=document.id if document else None))
