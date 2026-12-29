"""PDF text extraction for knowledge documents. Keeps text grouped by page."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings, get_settings


class KnowledgeExtractionError(Exception):
    def __init__(self, message: str, *, code: str = "extraction_failed") -> None:
        self.message = message
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class PdfExtraction:
    pages: list[str]
    page_count: int


def extract_pdf_pages(data: bytes, *, settings: Settings | None = None) -> PdfExtraction:
    """Read the text layer of each PDF page.

    Knowledge documents are policies and contracts, so OCR is not used here: a
    page without a text layer raises an error instead of storing noise.
    """
    settings = settings or get_settings()
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise KnowledgeExtractionError("PyMuPDF is not installed.", code="dependency_missing") from exc

    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise KnowledgeExtractionError("The PDF file cannot be opened.", code="invalid_pdf") from exc
    try:
        if document.needs_pass:
            raise KnowledgeExtractionError(
                "Encrypted PDF files are not supported.", code="encrypted_pdf"
            )
        page_count = document.page_count
        if page_count < 1:
            raise KnowledgeExtractionError("The PDF has no pages.", code="empty_document")
        if page_count > settings.max_pdf_pages:
            raise KnowledgeExtractionError(
                f"The PDF has {page_count} pages. The limit is {settings.max_pdf_pages} pages.",
                code="too_many_pages",
            )
        pages = [document.load_page(index).get_text("text") or "" for index in range(page_count)]
    finally:
        document.close()

    if not any(page.strip() for page in pages):
        raise KnowledgeExtractionError(
            "No readable text layer was found in the document. Scanned PDFs are not supported.",
            code="no_text",
        )
    return PdfExtraction(pages=pages, page_count=page_count)
