"""Synthetic invoice sample generator used by tests and the sample script."""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import pymupdf
from PIL import Image


@dataclass
class SyntheticInvoice:
    invoice_number: str = "INV-2026-0042"
    invoice_date: str = "2026-03-12"
    due_date: str = "2026-04-11"
    vendor_name: str = "Acme Industrial Supplies Inc."
    vendor_tax_id: str = "US-94-1234567"
    po_number: str = "PO-2026-1001"
    currency: str = "USD"
    items: list[tuple[str, str, str, str]] = field(
        default_factory=lambda: [
            ("Industrial Bearings", "10", "25.00", "250.00"),
            ("Steel Fasteners Kit", "20", "12.50", "250.00"),
        ]
    )
    subtotal: str = "500.00"
    tax: str = "50.00"
    tax_label: str = "Tax (10%)"
    total: str = "550.00"
    extra_header_lines: list[str] = field(default_factory=list)

    def to_text(self) -> str:
        lines = [
            "INVOICE",
            f"Vendor: {self.vendor_name}",
            f"Vendor Tax ID: {self.vendor_tax_id}",
            f"Invoice Number: {self.invoice_number}",
            f"Invoice Date: {self.invoice_date}",
            f"Due Date: {self.due_date}",
            f"Purchase Order: {self.po_number}",
            f"Currency: {self.currency}",
            *self.extra_header_lines,
            "",
            "Description | Qty | Unit Price | Amount",
        ]
        for description, quantity, unit_price, line_total in self.items:
            lines.append(f"{description} | {quantity} | {unit_price} | {line_total}")
        lines += [
            "",
            f"Subtotal: {self.subtotal}",
            f"{self.tax_label}: {self.tax}",
            f"Total Amount: {self.total}",
            "",
        ]
        return "\n".join(lines)


def _draw_text_page(document: pymupdf.Document, invoice: SyntheticInvoice) -> None:
    page = document.new_page(width=595, height=842)
    y = 56.0
    for line in invoice.to_text().splitlines():
        if line.strip():
            page.insert_text((40, y), line, fontsize=10, fontname="helv")
        y += 16.0


def render_invoice_image(invoice: SyntheticInvoice, *, dpi: int = 220) -> Image.Image:
    document = pymupdf.open()
    try:
        _draw_text_page(document, invoice)
        pixmap = document[0].get_pixmap(dpi=dpi)
        image = Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGB")
    finally:
        document.close()
    return image


def make_text_pdf(invoice: SyntheticInvoice) -> bytes:
    """Digital PDF with an embedded text layer."""
    document = pymupdf.open()
    try:
        _draw_text_page(document, invoice)
        return document.tobytes()
    finally:
        document.close()


def make_scanned_pdf(invoice: SyntheticInvoice) -> bytes:
    """Image-only PDF: no text layer, so OCR fallback is required."""
    image = render_invoice_image(invoice)
    # JPEG keeps the sample small; embedding a PNG stream makes PyMuPDF store
    # the raw pixels uncompressed (over 10 MB for one letter-size page).
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=92)
    document = pymupdf.open()
    try:
        page = document.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=buffer.getvalue())
        return document.tobytes()
    finally:
        document.close()


def make_png(invoice: SyntheticInvoice) -> bytes:
    buffer = io.BytesIO()
    render_invoice_image(invoice).save(buffer, format="PNG")
    return buffer.getvalue()


def make_jpg(invoice: SyntheticInvoice) -> bytes:
    buffer = io.BytesIO()
    render_invoice_image(invoice).save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()
