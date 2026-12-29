"""Unit tests for upload validation, hashing and local storage."""

from __future__ import annotations

import io
import uuid

import pymupdf
import pytest
from PIL import Image

from app.core.config import get_settings
from app.core.exceptions import BadRequestError, PayloadTooLargeError, UnsupportedMediaTypeError
from app.utils.file_validation import sanitize_filename, validate_upload_file
from app.utils.hashing import sha256_bytes
from app.utils.storage import LocalFileStorage
from app.utils.synthetic import SyntheticInvoice, make_jpg, make_png, make_text_pdf

MAX_SIZE = 10 * 1024 * 1024


def _validate(filename="invoice.pdf", content_type="application/pdf", data=b"", **kwargs):
    settings = get_settings()
    return validate_upload_file(
        filename=filename,
        declared_content_type=content_type,
        data=data,
        max_size_bytes=kwargs.get("max_size_bytes", settings.max_upload_size_bytes),
        max_pdf_pages=kwargs.get("max_pdf_pages", settings.max_pdf_pages),
    )


def test_valid_pdf_is_accepted() -> None:
    data = make_text_pdf(SyntheticInvoice())
    result = _validate("invoice.pdf", "application/pdf", data)
    assert result.extension == ".pdf"
    assert result.mime_type == "application/pdf"
    assert result.page_count == 1
    assert result.size_bytes == len(data)


def test_valid_png_and_jpg_are_accepted() -> None:
    png = _validate("scan.png", "image/png", make_png(SyntheticInvoice()))
    assert png.mime_type == "image/png" and png.page_count is None
    jpg = _validate("scan.jpg", "image/jpeg", make_jpg(SyntheticInvoice()))
    assert jpg.mime_type == "image/jpeg"
    jpeg = _validate("scan.jpeg", "image/jpeg", make_jpg(SyntheticInvoice()))
    assert jpeg.mime_type == "image/jpeg"


def test_generic_content_type_is_allowed() -> None:
    result = _validate("invoice.pdf", "application/octet-stream", make_text_pdf(SyntheticInvoice()))
    assert result.mime_type == "application/pdf"


def test_unsupported_extension_is_rejected() -> None:
    with pytest.raises(UnsupportedMediaTypeError) as exc_info:
        _validate("notes.txt", "text/plain", b"hello world")
    assert exc_info.value.code == "unsupported_file_type"
    assert exc_info.value.status_code == 415


def test_missing_filename_is_rejected() -> None:
    with pytest.raises(UnsupportedMediaTypeError):
        _validate("", "application/pdf", make_text_pdf(SyntheticInvoice()))


def test_empty_file_is_rejected() -> None:
    with pytest.raises(BadRequestError) as exc_info:
        _validate("invoice.pdf", "application/pdf", b"")
    assert exc_info.value.code == "empty_file"


def test_file_too_large_is_rejected() -> None:
    data = make_text_pdf(SyntheticInvoice())
    with pytest.raises(PayloadTooLargeError) as exc_info:
        _validate("invoice.pdf", "application/pdf", data, max_size_bytes=len(data) - 1)
    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "file_too_large"


def test_text_file_with_pdf_extension_is_rejected() -> None:
    with pytest.raises(BadRequestError) as exc_info:
        _validate("invoice.pdf", "application/pdf", b"this is not a pdf")
    assert exc_info.value.code == "invalid_file_content"


def test_extension_content_mismatch_is_rejected() -> None:
    with pytest.raises(BadRequestError) as exc_info:
        _validate("invoice.png", "image/png", make_text_pdf(SyntheticInvoice()))
    assert exc_info.value.code == "file_type_mismatch"


def test_declared_mime_mismatch_is_rejected() -> None:
    with pytest.raises(BadRequestError) as exc_info:
        _validate("invoice.pdf", "image/png", make_text_pdf(SyntheticInvoice()))
    assert exc_info.value.code == "mime_type_mismatch"


def test_corrupted_pdf_is_rejected() -> None:
    data = make_text_pdf(SyntheticInvoice())
    corrupted = data[: len(data) // 3] + b"\x00" * 200
    with pytest.raises(BadRequestError) as exc_info:
        _validate("invoice.pdf", "application/pdf", corrupted)
    assert exc_info.value.code in ("invalid_pdf", "invalid_file_content")


def test_corrupted_png_is_rejected() -> None:
    data = make_png(SyntheticInvoice())
    corrupted = data[:60] + b"\x00" * 300
    with pytest.raises(BadRequestError) as exc_info:
        _validate("invoice.png", "image/png", corrupted)
    assert exc_info.value.code in ("invalid_image", "invalid_file_content")


def test_encrypted_pdf_is_rejected() -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Secret invoice")
    data = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="secret")
    document.close()
    with pytest.raises(BadRequestError) as exc_info:
        _validate("locked.pdf", "application/pdf", data)
    assert exc_info.value.code == "encrypted_pdf"


def test_pdf_page_limit_is_enforced() -> None:
    document = pymupdf.open()
    for _ in range(3):
        document.new_page().insert_text((72, 72), "Invoice page")
    data = document.tobytes()
    document.close()
    with pytest.raises(BadRequestError) as exc_info:
        _validate("long.pdf", "application/pdf", data, max_pdf_pages=2)
    assert exc_info.value.code == "too_many_pages"
    assert _validate("long.pdf", "application/pdf", data, max_pdf_pages=3).page_count == 3


def test_image_magic_bytes_are_checked() -> None:
    # A JPG body with a PNG extension.
    with pytest.raises(BadRequestError) as exc_info:
        _validate("scan.png", "image/png", make_jpg(SyntheticInvoice()))
    assert exc_info.value.code == "file_type_mismatch"


def test_sanitize_filename_removes_paths() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename(r"C:\Users\evil\invoice 1.pdf") == "invoice 1.pdf"
    assert sanitize_filename("inv<oice>?.pdf") == "inv_oice_.pdf"
    assert sanitize_filename("") == "document"


def test_sha256_is_deterministic_and_sensitive_to_changes() -> None:
    assert sha256_bytes(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert sha256_bytes(b"abc") != sha256_bytes(b"abd")


def test_local_storage_round_trip_and_isolation(tmp_path) -> None:
    storage = LocalFileStorage(tmp_path)
    org_id, doc_id = uuid.uuid4(), uuid.uuid4()
    key = storage.save(organization_id=org_id, document_id=doc_id, extension=".pdf", data=b"payload")
    assert key == f"orgs/{org_id}/documents/{doc_id}/original.pdf"
    assert storage.exists(key)
    assert storage.read(key) == b"payload"
    storage.delete(key)
    assert not storage.exists(key)


def test_local_storage_rejects_path_traversal(tmp_path) -> None:
    storage = LocalFileStorage(tmp_path)
    with pytest.raises(ValueError):
        storage.read("../../outside.txt")


def test_png_roundtrip_bytes_are_valid_images() -> None:
    data = make_png(SyntheticInvoice())
    with Image.open(io.BytesIO(data)) as image:
        assert image.format == "PNG"
        assert image.width > 500
