"""Project policy (FR-PRJ-01/03) with defaults from QC-01.

A NULL setting means "follow the current QC-01 default": when QC-01 gets a new
version every project that did not set its own value follows it, while values
an admin set for one project stay (QC-01 v0.1.1, "Cách áp dụng giá trị mặc
định"). Results computed from these settings must store the values they used.
"""

import re
from dataclasses import dataclass
from datetime import date, timezone
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from server.models import ProjectPolicy
from server.repositories.project_policy_repository import ProjectPolicyRepository
from server.services.arrangement_catalog_parser import FIRST_VALID_YEAR

QC_VERSION = "QC-01 v0.4.2"

# Single source of the defaults; keep in sync with docs/standards/QC-01.
QC01_DEFAULTS = {
    "error_threshold_percent": Decimal("5"),
    "box_deadline_days": 2,
    "organ_code": None,
    "file_notation": None,
    "fonds_code": None,
    "fonds_name": None,
    "catalog_number": None,
    "default_year": None,
    "ocr_read_mode": "text_layer",
}
# OB5: cách đọc OCR gợi ý. Không thuộc QC-01 (thiết lập kỹ thuật); mặc định giữ cách đọc trước lát OB5.
OCR_READ_MODES = {
    "text_layer": "Ưu tiên lớp chữ PDF, thiếu mới đọc ảnh",
    "image": "Luôn đọc ảnh (Tesseract, có VietOCR thì đọc lại số và ngày)",
}

_ORGAN_CODE = re.compile(r"^[A-Za-z0-9._-]{1,50}$")
_FILE_NOTATION = re.compile(r"^[A-Za-z0-9_-]{1,20}$")


@dataclass(frozen=True)
class PolicyField:
    key: str
    label: str
    qc: str
    kind: str  # percent | days | organ_code | file_notation | text | year | ocr_read_mode
    max_length: int = 0


POLICY_FIELDS = (
    PolicyField("error_threshold_percent", "Ngưỡng lỗi của bộ hồ sơ (BR-07)", "QC-08", "percent"),
    PolicyField("box_deadline_days", "Hạn giữ bộ hồ sơ", "QC-08", "days"),
    PolicyField("organ_code", "Mã cơ quan", "QC-02/03", "organ_code"),
    PolicyField("file_notation", "Ký hiệu hồ sơ", "QC-03", "file_notation"),
    # Ô phông của mục lục tạo từ bìa (QC-16); giới hạn độ dài như cột cùng tên của mục lục.
    PolicyField("fonds_code", "Mã phông", "QC-16", "text", 50),
    PolicyField("fonds_name", "Tên phông", "QC-16", "text", 255),
    PolicyField("catalog_number", "Mục lục số", "QC-16", "text", 50),
    # SN8: chỉ dùng khi thư mục tải lên không có thư mục Năm (<Hộp>/<Hồ sơ>); có thư mục Năm thì lấy theo thư mục.
    PolicyField("default_year", "Năm của hồ sơ", "QC-03", "year"),
    PolicyField("ocr_read_mode", "Cách đọc OCR gợi ý", "OB5", "ocr_read_mode"),
)
# Chuẩn xuất (QC-01) không còn là cài đặt dự án từ QC-01 v0.4.2: chỉ còn hồ sơ xuất Khối Nhà nước
# (NN-SIP), Khối Đảng (DANG-HD40) đã bỏ; cột cũ xóa ở migration 0022.
# Hệ số đơn giá QC-07/09 (giấy xấu, ngoài giờ, Chủ nhật) không còn là chính sách dự án từ QC-01 v0.3.1:
# chi trả tính ngoài phần mềm (TG1). Ba cột cũ trong project_policies giữ lại, không đọc, không ghi.
POLICY_KEYS = tuple(field.key for field in POLICY_FIELDS)


def _decimal(field, value, *, minimum, maximum):
    if isinstance(value, bool):
        raise ValueError(f"{field.label} phải là số.")
    try:
        number = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field.label} phải là số.") from None
    if not number.is_finite():
        raise ValueError(f"{field.label} phải là số.")
    if number.as_tuple().exponent < -2:
        raise ValueError(f"{field.label} chỉ được tối đa 2 chữ số thập phân.")
    if number < minimum or number > maximum:
        raise ValueError(f"{field.label} phải từ {minimum} đến {maximum}.")
    return number


def _year(field, value):
    """Năm 4 chữ số, cùng khoảng với thư mục Năm (từ FIRST_VALID_YEAR tới năm nay)."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError(f"{field.label} phải là năm 4 chữ số.")
    text = str(value).strip()
    if not re.fullmatch(r"\d{4}", text):
        raise ValueError(f"{field.label} phải là năm 4 chữ số.")
    year = int(text)
    if not FIRST_VALID_YEAR <= year <= date.today().year:
        raise ValueError(f"{field.label} phải từ {FIRST_VALID_YEAR} đến {date.today().year}.")
    return year


def clean_policy_value(field: PolicyField, value):
    """Return the value to store (``None`` = follow QC-01) or raise ``ValueError``."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if field.kind == "percent":
        return _decimal(field, value, minimum=Decimal(0), maximum=Decimal(100))
    if field.kind == "days":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{field.label} phải là số ngày nguyên.")
        if not 1 <= value <= 365:
            raise ValueError(f"{field.label} phải từ 1 đến 365 ngày.")
        return value
    if field.kind == "year":
        return _year(field, value)
    if field.kind == "ocr_read_mode":
        if not isinstance(value, str) or value.strip() not in OCR_READ_MODES:
            raise ValueError(f"{field.label} chỉ nhận: {', '.join(OCR_READ_MODES)}.")
        return value.strip()
    text = str(value).strip()
    if field.kind == "text":
        text = " ".join(text.split())
        if len(text) > field.max_length:
            raise ValueError(f"{field.label} dài quá {field.max_length} ký tự.")
        return text
    if field.kind == "organ_code" and not _ORGAN_CODE.match(text):
        raise ValueError(
            f"{field.label} chỉ gồm chữ không dấu, số và . _ - (tối đa 50 ký tự, không khoảng trắng)."
        )
    if field.kind == "file_notation" and not _FILE_NOTATION.match(text):
        raise ValueError(
            f"{field.label} chỉ gồm chữ không dấu, số và _ - (tối đa 20 ký tự)."
        )
    return text


def _plain(value):
    if isinstance(value, Decimal):
        return float(value)
    return value


def _overrides(row):
    return {key: (getattr(row, key) if row is not None else None) for key in POLICY_KEYS}


def effective_policy(row) -> dict:
    """Settings to apply: a project value when set, otherwise the QC-01 default."""
    overrides = _overrides(row)
    return {
        key: overrides[key] if overrides[key] is not None else QC01_DEFAULTS[key]
        for key in POLICY_KEYS
    }


def get_effective_policy(db, *, project_id) -> dict:
    """For later stages (box deadline, round-2 sampling, KPI, packaging)."""
    return effective_policy(ProjectPolicyRepository(db).for_project(project_id))


def ocr_read_mode_for_document(db, *, uuid_filename) -> str:
    """Cách đọc OCR gợi ý của dự án chứa file (OB5); file chưa thuộc dự án nào thì mặc định."""
    from server.repositories.document_repository import DocumentRepository
    from server.repositories.submission_quality_repository import SubmissionQualityRepository

    document = DocumentRepository(db).get_by_uuid(uuid_filename)
    project = SubmissionQualityRepository(db).project_for_document(document.id if document else None)
    if project is None:
        return QC01_DEFAULTS["ocr_read_mode"]
    return get_effective_policy(db, project_id=project.id)["ocr_read_mode"]


def _payload(repository, row) -> dict:
    updated_by = None
    if row is not None and row.updated_by_user_id is not None:
        updated_by = repository.username(row.updated_by_user_id)
    return {
        "qc_version": QC_VERSION,
        "values": {key: _plain(value) for key, value in effective_policy(row).items()},
        "overrides": {key: _plain(value) for key, value in _overrides(row).items()},
        "defaults": {key: _plain(value) for key, value in QC01_DEFAULTS.items()},
        "fields": [
            {"key": field.key, "label": field.label, "qc": field.qc} for field in POLICY_FIELDS
        ],
        "updated_at": (
            row.updated_at.replace(tzinfo=timezone.utc).isoformat() if row is not None else None
        ),
        "updated_by": updated_by,
    }


def _repository_for(db, project_id):
    repository = ProjectPolicyRepository(db)
    if not repository.project_exists(project_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    return repository


def get_project_policy(db, *, project_id) -> dict:
    repository = _repository_for(db, project_id)
    return _payload(repository, repository.for_project(project_id))


def update_project_policy(db, *, project_id, values: dict, actor_user_id) -> dict:
    """Replace every setting; a missing or empty value means "follow QC-01"."""
    repository = _repository_for(db, project_id)
    cleaned, errors = {}, []
    for field in POLICY_FIELDS:
        try:
            cleaned[field.key] = clean_policy_value(field, values.get(field.key))
        except ValueError as error:
            errors.append(str(error))
    if errors:
        raise HTTPException(status_code=400, detail="\n".join(errors))

    row = repository.for_project(project_id)
    if row is None:
        row = repository.add(ProjectPolicy(project_id=project_id))
    for key, value in cleaned.items():
        setattr(row, key, value)
    row.updated_by_user_id = actor_user_id
    db.commit()
    return _payload(repository, row)
