"""Upload validation: extension, MIME type, magic bytes, size and PDF/image contents."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

import pymupdf
from PIL import Image, UnidentifiedImageError

from app.core.exceptions import (
    BadRequestError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
_IMAGE_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
_GENERIC_MIME_TYPES = {"", "application/octet-stream"}
_MAX_IMAGE_PIXELS = 40_000_000


@dataclass(frozen=True)
class ValidatedFile:
    extension: str
    mime_type: str
    size_bytes: int
    page_count: int | None  # PDF page count; None for images


def sanitize_filename(filename: str) -> str:
    """Reduce a client-supplied file name to a safe display name (no path parts)."""
    name = PurePosixPath(filename.replace("\\", "/")).name
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", name).strip(" .")
    return (cleaned or "document")[:200]


def detect_magic_type(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def _validate_pdf(data: bytes, max_pdf_pages: int) -> int:
    # A complete PDF ends with an %%EOF marker. PyMuPDF can repair truncated files,
    # so check the marker first and reject files that were cut short.
    if b"%%EOF" not in data[-2048:]:
        raise BadRequestError("The PDF file is incomplete or damaged.", code="invalid_pdf")
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several internal error types
        raise BadRequestError(
            "The PDF file is damaged or cannot be read.", code="invalid_pdf"
        ) from exc
    try:
        if not document.is_pdf:
            raise BadRequestError("The file is not a valid PDF document.", code="invalid_pdf")
        if document.needs_pass or document.is_encrypted:
            raise BadRequestError(
                "Encrypted PDF files are not supported.", code="encrypted_pdf"
            )
        page_count = document.page_count
        if page_count < 1:
            raise BadRequestError("The PDF file has no pages.", code="invalid_pdf")
        if page_count > max_pdf_pages:
            raise BadRequestError(
                f"The PDF has {page_count} pages. The limit is {max_pdf_pages} pages.",
                code="too_many_pages",
            )
        for index in range(page_count):
            page = document.load_page(index)
            if page.rect.is_empty:
                raise BadRequestError(
                    f"Page {index + 1} of the PDF has no visible area.", code="invalid_pdf"
                )
        return page_count
    finally:
        document.close()


def _validate_image(data: bytes, extension: str) -> None:
    expected_format = _IMAGE_FORMATS[extension]
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            if width * height > _MAX_IMAGE_PIXELS:
                raise BadRequestError(
                    "The image dimensions are too large.", code="image_too_large"
                )
            if image.format != expected_format:
                raise BadRequestError(
                    "The file extension does not match the image format.",
                    code="file_type_mismatch",
                )
            image.verify()
    except BadRequestError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise BadRequestError(
            "The image file is damaged or cannot be read.", code="invalid_image"
        ) from exc


def validate_upload_file(
    *,
    filename: str | None,
    declared_content_type: str | None,
    data: bytes,
    max_size_bytes: int,
    max_pdf_pages: int,
) -> ValidatedFile:
    """Validate an uploaded invoice file. Raises AppError subclasses on failure."""
    if not filename or not filename.strip():
        raise UnsupportedMediaTypeError("A file name is required.")
    extension = PurePosixPath(filename.replace("\\", "/")).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise UnsupportedMediaTypeError(
            "Only PDF, PNG and JPG files are allowed.",
            code="unsupported_file_type",
            details={"allowed_extensions": sorted(ALLOWED_EXTENSIONS)},
        )
    if not data:
        raise BadRequestError("The file is empty.", code="empty_file")
    if len(data) > max_size_bytes:
        raise PayloadTooLargeError(
            f"The file is larger than the {max_size_bytes // (1024 * 1024)} MB limit."
        )

    detected = detect_magic_type(data)
    if detected is None:
        raise BadRequestError(
            "The file content is not a supported PDF or image.", code="invalid_file_content"
        )
    expected_mime = ALLOWED_EXTENSIONS[extension]
    if detected != expected_mime:
        raise BadRequestError(
            "The file extension does not match the file content.", code="file_type_mismatch"
        )

    declared = (declared_content_type or "").split(";")[0].strip().lower()
    if declared == "image/jpg":
        declared = "image/jpeg"
    if declared not in _GENERIC_MIME_TYPES and declared != detected:
        raise BadRequestError(
            "The declared content type does not match the file content.",
            code="mime_type_mismatch",
        )

    page_count: int | None = None
    if detected == "application/pdf":
        page_count = _validate_pdf(data, max_pdf_pages)
    else:
        _validate_image(data, extension)

    return ValidatedFile(
        extension=extension,
        mime_type=detected,
        size_bytes=len(data),
        page_count=page_count,
    )
