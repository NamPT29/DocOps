"""Bộ hồ sơ (kế hoạch giao việc theo bộ hồ sơ, D1).

Bộ hồ sơ = thư mục ngay dưới thư mục hộp chứa PDF; khóa ``folder_key`` = đường dẫn thư mục đó trong dự án
(``2020/003/0007``). PDF nằm thẳng trong thư mục hộp thì cả hộp là một bộ (``folder_key`` = khóa hộp).
"""

import re
import unicodedata


def dossier_folder_key(relative_path, case_key) -> str:
    """Khóa bộ hồ sơ chứa PDF: khóa hộp + thư mục kế tiếp; PDF thẳng trong hộp (hoặc lệch hộp) thì là khóa hộp."""
    case_parts = [part for part in str(case_key or "").replace("\\", "/").split("/") if part]
    path = unicodedata.normalize("NFC", str(relative_path or "")).replace("\\", "/")
    folders = [part.casefold() for part in path.split("/")[:-1] if part not in ("", ".")]
    depth = len(case_parts)
    if len(folders) > depth and folders[:depth] == [part.casefold() for part in case_parts]:
        return "/".join([*case_parts, folders[depth]])
    return "/".join(case_parts)


def dossier_label(case_display_name, case_key, folder_key) -> str:
    """Tên hiển thị của bộ: tên hộp, thêm "Hồ sơ <thư mục>" khi hộp có cấp hồ sơ."""
    box = str(case_display_name or case_key or "")
    if folder_key and folder_key != case_key and "/" in folder_key:
        return f"{box} / Hồ sơ {folder_key.rsplit('/', 1)[1]}"
    return box


def natural_key(text) -> tuple:
    """Khóa sắp xếp tự nhiên (Năm → Hộp → Hồ sơ): ``2020/9`` đứng trước ``2020/10``, không phân biệt hoa thường."""
    return tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part)
        for part in re.split(r"(\d+)", str(text or "").casefold()) if part
    )
