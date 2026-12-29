"""Invoice text extraction, field parsing, validation and optional LLM assistance.

Strategy:
1. Extract text deterministically: PyMuPDF text layer first, OCR (Tesseract) fallback.
2. Parse fields with regular expressions and deterministic parsers.
3. Validators check formats and arithmetic. Invalid values are rejected.
4. An optional local LLM (Qwen through Ollama) may propose values for missing or
   ambiguous fields. Every LLM value passes the same validators; unvalidated
   values are never accepted.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

import pymupdf
import pytesseract
from PIL import Image

from app.core.config import Settings, get_settings
from app.llm.ollama_client import OllamaClient

logger = logging.getLogger("procuremind.extraction")

TWO_PLACES = Decimal("0.01")
SUPPORTED_CURRENCIES = {"USD", "EUR", "GBP", "INR", "CAD", "AUD", "JPY", "CHF", "SGD", "AED"}
CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY"}
DEFAULT_CURRENCY = "USD"
AMOUNT_TOLERANCE = Decimal("0.01")

LLM_ELIGIBLE_FIELDS = [
    "invoice_number",
    "invoice_date",
    "due_date",
    "vendor_name",
    "vendor_tax_id",
    "po_number",
    "subtotal",
    "tax_amount",
    "total_amount",
    "currency",
]
REQUIRED_FIELDS = ["invoice_number", "invoice_date", "vendor_name", "total_amount"]


class ExtractionError(Exception):
    """Raised when text or required data cannot be extracted from a document."""

    def __init__(self, message: str, *, code: str = "extraction_failed") -> None:
        self.message = message
        self.code = code
        super().__init__(message)


def to_money(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def format_money(value: Decimal) -> str:
    return f"{to_money(value):.2f}"


# ---------------------------------------------------------------------------
# Text extraction (PyMuPDF + OCR fallback)
# ---------------------------------------------------------------------------


@dataclass
class TextExtraction:
    text: str
    method: str  # pdf_text | ocr | pdf_text+ocr
    page_count: int
    ocr_pages: list[int]


def resolve_tesseract_cmd(configured: str) -> str:
    if configured and Path(configured).exists():
        return configured
    default_windows = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if default_windows.exists():
        return str(default_windows)
    import shutil

    return shutil.which("tesseract") or (configured or "tesseract")


def _ocr_image(image: Image.Image, tesseract_cmd: str) -> str:
    try:
        # pytesseract reads the command from its module-level configuration.
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        return pytesseract.image_to_string(image, lang="eng", config="--psm 6", timeout=90)
    except pytesseract.TesseractNotFoundError as exc:
        raise ExtractionError("The OCR engine (Tesseract) is not installed.", code="ocr_unavailable") from exc
    except RuntimeError as exc:
        raise ExtractionError("OCR failed for this document.", code="ocr_failed") from exc


def extract_text(data: bytes, *, mime_type: str, settings: Settings | None = None) -> TextExtraction:
    settings = settings or get_settings()
    if mime_type == "application/pdf":
        try:
            document = pymupdf.open(stream=data, filetype="pdf")
        except Exception as exc:
            raise ExtractionError("The PDF file cannot be opened.", code="invalid_pdf") from exc
        try:
            if document.needs_pass:
                raise ExtractionError("Encrypted PDF files are not supported.", code="encrypted_pdf")
            page_count = document.page_count
            if page_count < 1:
                raise ExtractionError("The PDF has no pages.", code="empty_document")
            if page_count > settings.max_pdf_pages:
                raise ExtractionError(
                    f"The PDF has {page_count} pages. The limit is {settings.max_pdf_pages} pages.",
                    code="too_many_pages",
                )
            page_texts: list[str] = []
            ocr_pages: list[int] = []
            tesseract_cmd: str | None = None
            for index in range(page_count):
                page = document.load_page(index)
                native_text = page.get_text("text") or ""
                if len(native_text.strip()) < settings.ocr_min_text_chars:
                    if tesseract_cmd is None:
                        tesseract_cmd = resolve_tesseract_cmd(settings.tesseract_cmd)
                    pixmap = page.get_pixmap(dpi=settings.ocr_dpi)
                    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
                    ocr_text = _ocr_image(image, tesseract_cmd)
                    if len(ocr_text.strip()) > len(native_text.strip()):
                        page_texts.append(ocr_text)
                        ocr_pages.append(index)
                        continue
                page_texts.append(native_text)
            combined = "\n".join(page_texts).strip()
            if not combined:
                raise ExtractionError("No readable text was found in the document.", code="no_text")
            if not ocr_pages:
                method = "pdf_text"
            elif len(ocr_pages) == page_count:
                method = "ocr"
            else:
                method = "pdf_text+ocr"
            return TextExtraction(text=combined, method=method, page_count=page_count, ocr_pages=ocr_pages)
        finally:
            document.close()

    if mime_type in ("image/png", "image/jpeg"):
        try:
            with Image.open(io.BytesIO(data)) as image:
                image.load()
                tesseract_cmd = resolve_tesseract_cmd(settings.tesseract_cmd)
                text = _ocr_image(image.convert("L"), tesseract_cmd).strip()
        except ExtractionError:
            raise
        except Exception as exc:
            raise ExtractionError("The image cannot be opened.", code="invalid_image") from exc
        if not text:
            raise ExtractionError("No readable text was found in the image.", code="no_text")
        return TextExtraction(text=text, method="ocr", page_count=1, ocr_pages=[0])

    raise ExtractionError("Unsupported document type for extraction.", code="unsupported_type")


# ---------------------------------------------------------------------------
# Field parsers
# ---------------------------------------------------------------------------


@dataclass
class ExtractedLineItem:
    description: str
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None
    line_number: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "line_number": self.line_number,
            "description": self.description,
            "quantity": format_money(self.quantity) if self.quantity is not None else None,
            "unit_price": str(self.unit_price) if self.unit_price is not None else None,
            "line_total": format_money(self.line_total) if self.line_total is not None else None,
        }


@dataclass
class ExtractionResult:
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    vendor_name: str | None = None
    vendor_tax_id: str | None = None
    po_number: str | None = None
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    currency: str | None = None
    line_items: list[ExtractedLineItem] = field(default_factory=list)
    field_sources: dict[str, str] = field(default_factory=dict)
    ambiguous_fields: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    confidence: float = 0.0
    text_method: str = "pdf_text"
    raw_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "fields": {
                "invoice_number": self.invoice_number,
                "invoice_date": self.invoice_date.isoformat() if self.invoice_date else None,
                "due_date": self.due_date.isoformat() if self.due_date else None,
                "vendor_name": self.vendor_name,
                "vendor_tax_id": self.vendor_tax_id,
                "po_number": self.po_number,
                "subtotal": format_money(self.subtotal) if self.subtotal is not None else None,
                "tax_amount": format_money(self.tax_amount) if self.tax_amount is not None else None,
                "total_amount": format_money(self.total_amount) if self.total_amount is not None else None,
                "currency": self.currency,
            },
            "line_items": [item.to_dict() for item in self.line_items],
            "field_sources": dict(self.field_sources),
            "ambiguous_fields": list(self.ambiguous_fields),
            "warnings": list(self.warnings),
            "confidence": self.confidence,
            "text_method": self.text_method,
            "raw_text": self.raw_text,
        }


_NUMBER = r"-?\d[\d,]*(?:\.\d+)?"
_DATE_VALUE = (
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    r"|\d{1,2}\s+[A-Za-z]{3,9}\.?,?\s+\d{4}"
    r"|[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}"
)
_CUR = r"(?:USD|EUR|GBP|INR|CAD|AUD|JPY|CHF|SGD|AED|[$€£₹¥])?\s*"


def parse_decimal(raw: str) -> Decimal | None:
    cleaned = raw.strip().replace(",", "").replace(" ", "")
    try:
        value = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite():
        return None
    return value


def _has_digit(value: str) -> bool:
    return any(char.isdigit() for char in value)


def _first_match(patterns: list[str], text: str, *, require_digit: bool = False) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            value = match.group("value").strip().strip(".,;:")
            if require_digit and not _has_digit(value):
                continue
            return value
    return None


def _find_amount(patterns: list[str], text: str) -> Decimal | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            value = parse_decimal(match.group("value"))
            if value is not None:
                return to_money(value)
    return None


def parse_date_value(raw: str) -> tuple[date | None, bool]:
    """Return ``(date, ambiguous)``. Ambiguous means day/month order is unclear."""
    text = re.sub(r"\s+", " ", raw.strip().replace(",", ", ")).strip()
    text = re.sub(r",\s+", " ", text)
    iso = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3))), False
        except ValueError:
            return None, False
    cleaned = text.replace(".", " ")
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%d %b %y"):
        try:
            return datetime.strptime(cleaned, fmt).date(), False
        except ValueError:
            continue
    numeric = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", text)
    if numeric:
        first, second, year_text = int(numeric.group(1)), int(numeric.group(2)), numeric.group(3)
        year = int(year_text) + (2000 if len(year_text) == 2 else 0)
        day_first = False
        ambiguous = False
        if first > 12 and second <= 12:
            day_first = True
        elif second > 12 and first <= 12:
            day_first = False
        elif first <= 12 and second <= 12:
            ambiguous = True
        else:
            return None, False
        day, month = (first, second) if day_first else (second, first)
        try:
            return date(year, month, day), ambiguous
        except ValueError:
            return None, False
    return None, False


_INVOICE_NUMBER_PATTERNS = [
    r"^\s*(?:invoice|inv)\s*(?:no\.?|number|num\.?|id|#|ref\.?|reference)\s*[:#]?\s*(?P<value>[A-Za-z0-9][A-Za-z0-9\-/_.]{1,39})\b",
]
_VENDOR_NAME_PATTERNS = [
    r"^\s*(?:vendor|supplier|seller|billed\s+by|issued\s+by)\s*[:\-]\s*(?P<value>[^\n|]{2,120})$",
    r"^\s*from\s*[:\-]\s*(?P<value>[^\n|]{2,120})$",
    r"^\s*company\s*[:\-]\s*(?P<value>[^\n|]{2,120})$",
]
_VENDOR_TAX_ID_PATTERNS = [
    r"^\s*(?:(?:vendor|supplier|seller)\s*)?(?:tax\s*id|tax\s*identification(?:\s*number)?|tin|vat\s*(?:no\.?|number|id|reg\.?)|gstin|abn|ein|gst\s*no\.?)\s*[:#]?\s*(?P<value>[A-Za-z0-9][A-Za-z0-9\-]{3,30})\b",
]
_PO_NUMBER_PATTERNS = [
    r"^\s*(?:p\.?\s*o\.?|purchase\s+order)(?:\s*(?:no\.?|number|num\.?|#|ref\.?))?\s*[:#]?\s*(?P<value>[A-Za-z0-9][A-Za-z0-9\-/]{1,39})\b",
]
_INVOICE_DATE_PATTERNS = [
    rf"^\s*(?:invoice\s*date|date\s*of\s*invoice|bill(?:ing)?\s*date|date\s*issued|issued\s*(?:on|date))\s*[:\-]?\s*(?P<value>{_DATE_VALUE})\b",
    rf"^\s*date\s*[:\-]\s*(?P<value>{_DATE_VALUE})\b",
]
_DUE_DATE_PATTERNS = [
    rf"^\s*(?:due\s*date|payment\s*due(?:\s*date)?|due\s*(?:on|by)|net\s*due\s*date|due)\s*[:\-]?\s*(?P<value>{_DATE_VALUE})\b",
]
_TOTAL_PATTERNS = [
    rf"^\s*(?:grand\s+total|total\s+amount|invoice\s+total|amount\s+due|balance\s+due|total\s+due|total\s+payable)\s*(?:\([A-Z]{{3}}\))?\s*[:=]?\s*{_CUR}(?P<value>{_NUMBER})",
    rf"^\s*total\b(?!\s*(?:tax|qty|quantity|items|units|weight|number))(?:\s*\([A-Z]{{3}}\))?\s*[:=]\s*{_CUR}(?P<value>{_NUMBER})",
    rf"^\s*total\b(?!\s*(?:tax|qty|quantity|items|units|weight|number))(?:\s*\([A-Z]{{3}}\))?\s+{_CUR}(?P<value>{_NUMBER})\s*$",
]
_SUBTOTAL_PATTERNS = [
    rf"^\s*(?:sub\s*-?\s*total|net\s+total|net\s+amount|total\s+before\s+tax)\s*(?:\([A-Z]{{3}}\))?\s*[:=]?\s*{_CUR}(?P<value>{_NUMBER})",
]
_TAX_PATTERNS = [
    rf"^\s*(?:sales\s+tax|tax\s+amount|tax|vat|gst|hst|service\s+tax)\s*(?:\([^)\n]*\))?\s*[:=]\s*{_CUR}(?P<value>{_NUMBER})",
    rf"^\s*(?:sales\s+tax|tax\s+amount|vat|gst|hst)\s*(?:\([^)\n]*\))?\s+{_CUR}(?P<value>{_NUMBER})\s*$",
]


def _parse_currency(text: str, result: ExtractionResult) -> None:
    label = re.search(r"^\s*currency\s*[:\-]\s*(?P<value>[A-Za-z]{3})\b", text, flags=re.IGNORECASE | re.MULTILINE)
    if label:
        code = label.group("value").upper()
        if code in SUPPORTED_CURRENCIES:
            result.currency = code
            result.field_sources["currency"] = "pattern"
            return
        result.warnings.append(f"Unsupported currency code '{code}' in document; defaulted.")
    code_match = re.search(r"\b(USD|EUR|GBP|INR|CAD|AUD|JPY|CHF|SGD|AED)\b", text)
    if code_match:
        result.currency = code_match.group(1)
        result.field_sources["currency"] = "pattern"
        return
    for symbol, code in CURRENCY_SYMBOLS.items():
        if symbol in text:
            result.currency = code
            result.field_sources["currency"] = "symbol"
            return


def _parse_dates(text: str, result: ExtractionResult) -> None:
    raw_invoice_date = _first_match(_INVOICE_DATE_PATTERNS, text)
    if raw_invoice_date:
        parsed, ambiguous = parse_date_value(raw_invoice_date)
        if parsed is not None:
            result.invoice_date = parsed
            result.field_sources["invoice_date"] = "pattern"
            if ambiguous:
                result.ambiguous_fields.append("invoice_date")
    raw_due_date = _first_match(_DUE_DATE_PATTERNS, text)
    if raw_due_date:
        parsed, ambiguous = parse_date_value(raw_due_date)
        if parsed is not None:
            result.due_date = parsed
            result.field_sources["due_date"] = "pattern"
            if ambiguous:
                result.ambiguous_fields.append("due_date")


_ITEM_TERMINATORS = re.compile(
    r"^\s*(?:sub\s*-?\s*total|subtotal|total|tax|vat|gst|hst|amount\s+due|balance\s+due|grand\s+total|notes?|payment|bank|thank|currency)\b",
    re.IGNORECASE,
)


def _parse_item_line(line: str) -> ExtractedLineItem | None:
    if "|" in line:
        parts = [part.strip() for part in line.split("|") if part.strip()]
        if len(parts) == 5 and re.fullmatch(r"\d+[.)]?", parts[0]):
            parts = parts[1:]
        if len(parts) == 4:
            description, quantity_text, price_text, total_text = parts
            if not re.search(r"[A-Za-z]", description):
                return None
            quantity = parse_decimal(quantity_text)
            unit_price = parse_decimal(price_text)
            line_total = parse_decimal(total_text)
            if quantity is None or unit_price is None or line_total is None:
                return None
            return ExtractedLineItem(description=description, quantity=quantity, unit_price=unit_price, line_total=line_total)
        return None

    match = re.match(
        r"^(?:(\d+)[.)]?\s+)?(?P<description>.+?)\s+"
        rf"(?P<quantity>{_NUMBER})\s+(?P<price>{_NUMBER})\s+(?P<total>{_NUMBER})\s*$",
        line.strip(),
    )
    if not match:
        return None
    description = match.group("description").strip(" -:")
    if len(description) < 2 or not re.search(r"[A-Za-z]", description):
        return None
    quantity = parse_decimal(match.group("quantity"))
    unit_price = parse_decimal(match.group("price"))
    line_total = parse_decimal(match.group("total"))
    if quantity is None or unit_price is None or line_total is None:
        return None
    return ExtractedLineItem(description=description, quantity=quantity, unit_price=unit_price, line_total=line_total)


def _parse_line_items(lines: list[str]) -> list[ExtractedLineItem]:
    start: int | None = None
    for index, line in enumerate(lines):
        lowered = line.lower()
        if (
            "description" in lowered
            and ("qty" in lowered or "quantity" in lowered)
            and ("price" in lowered or "rate" in lowered)
            and ("amount" in lowered or "total" in lowered)
        ):
            start = index + 1
            break
    if start is None:
        return []

    items: list[ExtractedLineItem] = []
    for raw_line in lines[start:]:
        stripped = raw_line.strip()
        if not stripped:
            if items:
                break
            continue
        if _ITEM_TERMINATORS.match(stripped):
            break
        parsed = _parse_item_line(stripped)
        if parsed is None:
            if items:
                break
            continue
        items.append(parsed)
        if len(items) >= 200:
            break
    for number, item in enumerate(items, start=1):
        item.line_number = number
    return items


def parse_invoice_text(text: str, *, text_method: str = "pdf_text") -> ExtractionResult:
    """Parse invoice fields from raw text using deterministic patterns."""
    normalized = text.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    result = ExtractionResult(text_method=text_method)
    result.raw_text = normalized[:50000]

    invoice_number = _first_match(_INVOICE_NUMBER_PATTERNS, normalized, require_digit=True)
    if invoice_number:
        result.invoice_number = invoice_number
        result.field_sources["invoice_number"] = "pattern"

    vendor_name = _first_match(_VENDOR_NAME_PATTERNS, normalized)
    if vendor_name and re.search(r"[A-Za-z]", vendor_name):
        result.vendor_name = re.sub(r"\s+", " ", vendor_name).strip()[:120]
        result.field_sources["vendor_name"] = "pattern"

    vendor_tax_id = _first_match(_VENDOR_TAX_ID_PATTERNS, normalized)
    if vendor_tax_id:
        result.vendor_tax_id = vendor_tax_id
        result.field_sources["vendor_tax_id"] = "pattern"

    po_number = _first_match(_PO_NUMBER_PATTERNS, normalized, require_digit=True)
    if po_number:
        result.po_number = po_number
        result.field_sources["po_number"] = "pattern"

    _parse_dates(normalized, result)
    _parse_currency(normalized, result)

    total = _find_amount(_TOTAL_PATTERNS, normalized)
    if total is not None:
        result.total_amount = total
        result.field_sources["total_amount"] = "pattern"
    subtotal = _find_amount(_SUBTOTAL_PATTERNS, normalized)
    if subtotal is not None:
        result.subtotal = subtotal
        result.field_sources["subtotal"] = "pattern"
    tax_amount = _find_amount(_TAX_PATTERNS, normalized)
    if tax_amount is not None:
        result.tax_amount = tax_amount
        result.field_sources["tax_amount"] = "pattern"

    result.line_items = _parse_line_items(normalized.split("\n"))
    return result


# ---------------------------------------------------------------------------
# Normalization, validation and confidence
# ---------------------------------------------------------------------------


def issue(code: str, field_name: str | None, message: str, observed: Any = None, expected: Any = None) -> dict[str, Any]:
    return {
        "code": code,
        "field": field_name,
        "message": message,
        "observed": observed,
        "expected": expected,
    }


def normalize_extraction(result: ExtractionResult) -> list[dict[str, Any]]:
    """Apply deterministic defaults and return validation issues (warnings + errors)."""
    issues: list[dict[str, Any]] = []

    for field_name in REQUIRED_FIELDS:
        if getattr(result, field_name) is None:
            issues.append(issue(f"missing_{field_name}", field_name, f"{field_name.replace('_', ' ').title()} was not found."))

    # Amount defaults. Values are derived from other extracted values only.
    if result.total_amount is not None:
        if result.subtotal is None and result.tax_amount is not None:
            result.subtotal = to_money(result.total_amount - result.tax_amount)
            result.field_sources["subtotal"] = "derived"
            issues.append(issue("missing_subtotal", "subtotal", "Subtotal was derived as total minus tax.", str(result.total_amount), str(result.subtotal)))
        elif result.subtotal is None:
            result.subtotal = to_money(result.total_amount)
            result.field_sources["subtotal"] = "derived"
            issues.append(issue("missing_subtotal", "subtotal", "Subtotal was not found; total was used.", str(result.total_amount), str(result.subtotal)))
        if result.tax_amount is None:
            result.tax_amount = to_money(result.total_amount - result.subtotal)
            result.field_sources["tax_amount"] = "derived"
            issues.append(issue("missing_tax", "tax_amount", "Tax was derived as total minus subtotal.", str(result.total_amount), str(result.tax_amount)))

    if result.currency is None:
        result.currency = DEFAULT_CURRENCY
        result.field_sources["currency"] = "default"
        if "currency" not in result.ambiguous_fields:
            result.ambiguous_fields.append("currency")
        issues.append(issue("missing_currency", "currency", f"Currency was not found; defaulted to {DEFAULT_CURRENCY}."))

    for field_name in ("subtotal", "tax_amount", "total_amount"):
        value = getattr(result, field_name)
        if value is not None and value < 0:
            issues.append(issue("negative_amount", field_name, f"{field_name.replace('_', ' ').title()} is negative.", format_money(value), ">= 0"))

    if result.invoice_date is not None:
        today = date.today()
        if result.invoice_date.year < 2000 or result.invoice_date > date(today.year + 1, 12, 31):
            issues.append(issue("invalid_invoice_date", "invoice_date", "Invoice date is outside the accepted range.", result.invoice_date.isoformat()))
    if result.invoice_date is not None and result.due_date is not None and result.due_date < result.invoice_date:
        issues.append(issue("invalid_due_date", "due_date", "Due date is before the invoice date.", result.due_date.isoformat(), f">= {result.invoice_date.isoformat()}"))
        # The database rejects due_date < invoice_date. Keep the raw value in raw_extraction.
        result.warnings.append("Due date was before the invoice date and was not stored.")
        result.due_date = None

    if result.currency is not None and result.currency not in SUPPORTED_CURRENCIES:
        issues.append(issue("unsupported_currency", "currency", "Currency is not supported.", result.currency))

    # Line item validation
    valid_items: list[ExtractedLineItem] = []
    for item in result.line_items:
        if item.quantity is None or item.unit_price is None or item.line_total is None:
            continue
        if item.quantity <= 0:
            issues.append(issue("invalid_line_quantity", f"line_items[{item.line_number}].quantity", f"Line {item.line_number} has a non-positive quantity.", str(item.quantity), "> 0"))
            continue
        if item.unit_price < 0 or item.line_total < 0:
            issues.append(issue("negative_amount", f"line_items[{item.line_number}]", f"Line {item.line_number} has a negative amount."))
            continue
        if item.line_total == 0 and item.quantity is not None and item.unit_price is not None:
            item.line_total = to_money(item.quantity * item.unit_price)
            issues.append(issue("missing_line_total", f"line_items[{item.line_number}].line_total", f"Line {item.line_number} total was calculated from quantity and unit price."))
        expected_line = to_money(item.quantity * item.unit_price)
        if abs(item.line_total - expected_line) > AMOUNT_TOLERANCE:
            issues.append(
                issue(
                    "line_calculation_mismatch",
                    f"line_items[{item.line_number}]",
                    f"Line {item.line_number} total does not equal quantity times unit price.",
                    format_money(item.line_total),
                    format_money(expected_line),
                )
            )
        valid_items.append(item)
    result.line_items = valid_items

    if result.line_items and result.subtotal is not None:
        items_sum = to_money(sum((item.line_total for item in result.line_items if item.line_total is not None), Decimal("0")))
        if abs(items_sum - to_money(result.subtotal)) > AMOUNT_TOLERANCE:
            issues.append(issue("line_sum_mismatch", "subtotal", "The sum of line items does not equal the subtotal.", format_money(items_sum), format_money(result.subtotal)))

    if result.subtotal is not None and result.tax_amount is not None and result.total_amount is not None:
        expected_total = to_money(result.subtotal + result.tax_amount)
        if abs(to_money(result.total_amount) - expected_total) > AMOUNT_TOLERANCE:
            issues.append(
                issue(
                    "arithmetic_total_mismatch",
                    "total_amount",
                    "Subtotal plus tax does not equal the total amount.",
                    format_money(result.total_amount),
                    format_money(expected_total),
                )
            )

    result.confidence = compute_confidence(result)
    return issues


_CONFIDENCE_WEIGHTS = {
    "invoice_number": 20,
    "invoice_date": 15,
    "vendor_name": 15,
    "total_amount": 25,
    "subtotal": 5,
    "tax_amount": 10,
    "currency": 5,
    "line_items": 5,
}


def compute_confidence(result: ExtractionResult) -> float:
    score = 0
    if result.invoice_number:
        score += _CONFIDENCE_WEIGHTS["invoice_number"]
    if result.invoice_date:
        score += _CONFIDENCE_WEIGHTS["invoice_date"]
    if result.vendor_name:
        score += _CONFIDENCE_WEIGHTS["vendor_name"]
    if result.total_amount is not None:
        score += _CONFIDENCE_WEIGHTS["total_amount"]
    if result.subtotal is not None:
        score += _CONFIDENCE_WEIGHTS["subtotal"]
    if result.tax_amount is not None:
        score += _CONFIDENCE_WEIGHTS["tax_amount"]
    if result.currency:
        score += _CONFIDENCE_WEIGHTS["currency"]
    if result.line_items:
        score += _CONFIDENCE_WEIGHTS["line_items"]
    score -= 5 * len(result.ambiguous_fields)
    return float(max(0, min(100, score)))


# ---------------------------------------------------------------------------
# Optional LLM assistance (every value is re-validated)
# ---------------------------------------------------------------------------


def validate_llm_value(field_name: str, value: Any) -> Any:
    """Validate one LLM-proposed field value. Returns None when the value is not acceptable."""
    if value is None or isinstance(value, bool):
        return None
    if field_name == "invoice_number":
        text = str(value).strip()
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\-/_.]{1,39}", text) and _has_digit(text):
            return text
        return None
    if field_name in ("invoice_date", "due_date"):
        parsed, _ = parse_date_value(str(value))
        return parsed
    if field_name == "vendor_name":
        text = " ".join(str(value).split())
        if 2 <= len(text) <= 120 and re.search(r"[A-Za-z]", text):
            return text
        return None
    if field_name == "vendor_tax_id":
        text = str(value).strip()
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\-]{3,30}", text):
            return text
        return None
    if field_name == "po_number":
        text = str(value).strip()
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\-/]{1,39}", text) and _has_digit(text):
            return text
        return None
    if field_name in ("subtotal", "tax_amount", "total_amount"):
        if isinstance(value, (int, Decimal)):
            number = Decimal(value)
        elif isinstance(value, str) and re.fullmatch(r"-?\d[\d,]*(?:\.\d{1,2})?", value.strip()):
            number = parse_decimal(value)  # type: ignore[assignment]
        else:
            return None
        if number is None or not number.is_finite():
            return None
        return to_money(number)
    if field_name == "currency":
        text = str(value).strip().upper()
        return text if text in SUPPORTED_CURRENCIES else None
    return None


def assist_with_llm(
    result: ExtractionResult,
    *,
    llm_client: OllamaClient | None,
    raw_text: str,
) -> list[str]:
    """Try to fill missing/ambiguous fields with a local LLM. Returns accepted field names."""
    if llm_client is None:
        return []
    candidates = [
        name
        for name in LLM_ELIGIBLE_FIELDS
        if getattr(result, name) is None or name in result.ambiguous_fields
    ]
    if not candidates:
        return []
    if not result.raw_text and raw_text:
        result.raw_text = raw_text[:50000]
    try:
        if not llm_client.is_available():
            logger.info("llm.unavailable", extra={"event": "llm.unavailable"})
            return []
        proposed = llm_client.extract_invoice_fields(text=result.raw_text[:6000], fields=candidates)
    except Exception as exc:
        logger.warning("llm.assist_failed", extra={"event": "llm.assist_failed", "error": str(exc)})
        result.warnings.append("Local LLM assistance was unavailable; deterministic extraction was used.")
        return []

    accepted: list[str] = []
    for field_name in candidates:
        if field_name not in proposed:
            continue
        validated = validate_llm_value(field_name, proposed[field_name])
        if validated is None:
            result.warnings.append(f"LLM value for '{field_name}' was rejected by validation.")
            continue
        setattr(result, field_name, validated)
        result.field_sources[field_name] = "llm_validated"
        if field_name in result.ambiguous_fields:
            result.ambiguous_fields.remove(field_name)
        accepted.append(field_name)
    return accepted


@dataclass
class ExtractionOutcome:
    extraction: TextExtraction
    result: ExtractionResult
    issues: list[dict[str, Any]]
    llm_fields_used: list[str] = field(default_factory=list)

    @property
    def has_core_fields(self) -> bool:
        return self.result.invoice_number is not None and self.result.total_amount is not None


def extract_invoice(
    data: bytes,
    *,
    mime_type: str,
    llm_client: OllamaClient | None = None,
    settings: Settings | None = None,
) -> ExtractionOutcome:
    """Full pipeline: text extraction, parsing, optional LLM assistance, validation."""
    settings = settings or get_settings()
    text_extraction = extract_text(data, mime_type=mime_type, settings=settings)
    result = parse_invoice_text(text_extraction.text, text_method=text_extraction.method)
    llm_fields_used = assist_with_llm(result, llm_client=llm_client, raw_text=text_extraction.text)
    issues = normalize_extraction(result)
    result.confidence = compute_confidence(result)
    return ExtractionOutcome(
        extraction=text_extraction,
        result=result,
        issues=issues,
        llm_fields_used=llm_fields_used,
    )
