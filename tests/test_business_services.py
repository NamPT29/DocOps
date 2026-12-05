from io import BytesIO
from types import SimpleNamespace
import zipfile

import pytest
from fastapi import HTTPException, UploadFile

from server.models import User
from server.routers import auth
from server.services.upload_service import save_validated_upload


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("report.pdf", b"%PDF-1.7\nbody"),
        ("scan.png", b"\x89PNG\r\n\x1a\nbody"),
        ("photo.jpg", b"\xff\xd8\xffbody"),
        ("photo.jpeg", b"\xff\xd8\xffbody"),
        ("scan.webp", b"RIFF\x04\x00\x00\x00WEBPbody"),
    ],
)
def test_valid_document_upload_is_saved_atomically(tmp_path, filename, content):
    destination = tmp_path / filename
    upload = UploadFile(filename=f"../{filename}", file=BytesIO(content))

    original_name = save_validated_upload(
        upload,
        str(destination),
        kind="document",
    )

    assert original_name == filename
    assert destination.read_bytes() == content
    assert list(tmp_path.glob("*.part")) == []


def test_upload_rejects_unsupported_extension_without_creating_file(tmp_path):
    destination = tmp_path / "payload.exe"
    upload = UploadFile(filename="payload.exe", file=BytesIO(b"MZ"))

    with pytest.raises(HTTPException) as error:
        save_validated_upload(upload, str(destination), kind="document")

    assert error.value.status_code == 400
    assert not destination.exists()


@pytest.mark.parametrize(
    ("filename", "content"),
    [("empty.pdf", b""), ("fake.pdf", b"not-a-pdf")],
)
def test_upload_rejects_empty_or_mismatched_document_and_cleans_staging_file(
    tmp_path,
    filename,
    content,
):
    destination = tmp_path / filename
    upload = UploadFile(filename=filename, file=BytesIO(content))

    with pytest.raises(HTTPException) as error:
        save_validated_upload(upload, str(destination), kind="document")

    assert error.value.status_code == 400
    assert not destination.exists()
    assert list(tmp_path.glob("*.part")) == []


def test_oversized_upload_preserves_existing_destination_and_cleans_staging(tmp_path):
    destination = tmp_path / "report.pdf"
    destination.write_bytes(b"existing-content")
    upload = UploadFile(filename="report.pdf", file=BytesIO(b"%PDF-too-large"))

    with pytest.raises(HTTPException) as error:
        save_validated_upload(
            upload,
            str(destination),
            kind="document",
            max_bytes=5,
        )

    assert error.value.status_code == 413
    assert destination.read_bytes() == b"existing-content"
    assert list(tmp_path.glob("*.part")) == []


def _excel_bytes() -> bytes:
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr("xl/workbook.xml", "<workbook />")
    return stream.getvalue()


def test_excel_upload_requires_a_valid_office_zip(tmp_path):
    valid_destination = tmp_path / "valid.xlsx"
    valid_content = _excel_bytes()

    save_validated_upload(
        UploadFile(filename="valid.xlsx", file=BytesIO(valid_content)),
        str(valid_destination),
        kind="excel",
    )

    assert valid_destination.read_bytes() == valid_content

    invalid_destination = tmp_path / "invalid.xlsx"
    with pytest.raises(HTTPException) as error:
        save_validated_upload(
            UploadFile(filename="invalid.xlsx", file=BytesIO(b"PK-not-a-zip")),
            str(invalid_destination),
            kind="excel",
        )

    assert error.value.status_code == 400
    assert not invalid_destination.exists()
    assert list(tmp_path.glob("*.part")) == []


def test_upload_has_no_default_size_limit(tmp_path):
    destination = tmp_path / "large-report.pdf"
    content = b"%PDF-1.7\n" + (b"x" * (25 * 1024 * 1024))

    save_validated_upload(
        UploadFile(filename="large-report.pdf", file=BytesIO(content)),
        str(destination),
        kind="document",
    )

    assert destination.stat().st_size == len(content)
    assert list(tmp_path.glob("*.part")) == []


def test_password_hashes_are_salted_and_malformed_hashes_fail_closed():
    first = auth.hash_password("strong-password")
    second = auth.hash_password("strong-password")

    assert first != second
    assert auth.verify_password("strong-password", first)
    assert not auth.verify_password("wrong-password", first)
    assert not auth.verify_password("strong-password", "scrypt$broken")
    assert not auth.verify_password("strong-password", None)
    with pytest.raises(ValueError):
        auth.hash_password("")


@pytest.mark.parametrize(
    ("role", "can_input", "can_review", "expected"),
    [
        (
            "admin",
            False,
            False,
            {
                "can_input": True,
                "can_review": True,
                "roles": ["admin", "input", "reviewer"],
            },
        ),
        (
            "user",
            True,
            True,
            {
                "can_input": True,
                "can_review": True,
                "roles": ["input", "reviewer"],
            },
        ),
        (
            "user",
            False,
            False,
            {"can_input": False, "can_review": False, "roles": []},
        ),
    ],
)
def test_capability_profile_matches_work_assigned_to_user(
    role,
    can_input,
    can_review,
    expected,
):
    user = User(username="tester", password="hash", role=role)
    assert auth._capability_profile(
        user,
        can_input=can_input,
        can_review=can_review,
    ) == expected
