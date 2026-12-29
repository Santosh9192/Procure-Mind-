"""Deterministic invoice-to-PO matching and risk rule evaluation.

All money and quantity calculations use Decimal. No LLM is involved here.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.enums import InvoiceStatus, MatchStatus
from app.models.invoice import Invoice, InvoiceItem
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from app.models.vendor import Vendor
from app.models.vendor_profile_change import VendorProfileChange
from app.services import risk_rules, risk_service
from app.services.extraction_service import format_money, to_money
from app.services.risk_service import AlertDraft, InvoiceEvaluation
from app.services.vendor_service import normalize_tax_id, normalize_vendor_name

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")


def _signed_money(value: Decimal) -> str:
    text = f"{to_money(value):.2f}"
    return f"+{text}" if value > 0 else text


def _format_qty(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text


def _format_price(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _signed_price(value: Decimal) -> str:
    text = _format_price(value)
    return f"+{text}" if value > 0 else text


def normalize_invoice_number(value: str) -> str:
    return re.sub(r"\s+", "", value.strip()).upper()


def evaluate_invoice(
    db: Session, *, invoice: Invoice, actor_user_id: uuid.UUID | None = None
) -> InvoiceEvaluation:
    """Run every enabled deterministic rule for one invoice and persist the alerts."""
    organization_id = invoice.organization_id
    now = datetime.now(timezone.utc)
    effective = risk_rules.get_effective_rules(db, organization_id)
    drafts: list[AlertDraft] = []
    triggered: list[str] = []

    def param(rule_id: str, name: str) -> Any:
        rule = effective.get(rule_id)
        if rule is not None and name in rule.parameters:
            return rule.parameters[name]
        return risk_rules.default_parameters(risk_rules.RULES[rule_id])[name]

    def add(
        rule_id: str,
        *,
        observed: str | None,
        expected: str | None,
        difference: str | None,
        subject_key: str = "",
        explanation: str | None = None,
        evidence: list[dict[str, Any]] | None = None,
    ) -> None:
        rule = effective.get(rule_id)
        if rule is None or not rule.enabled:
            return
        definition = risk_rules.RULES[rule_id]
        drafts.append(
            AlertDraft(
                rule_id=rule_id,
                category=definition.category,
                severity=rule.severity,
                title=definition.title,
                explanation=explanation or definition.description,
                observed_value=observed,
                expected_value=expected,
                difference=difference,
                evidence=evidence or [],
                subject_key=subject_key,
                vendor_id=invoice.vendor_id,
            )
        )
        if rule_id not in triggered:
            triggered.append(rule_id)

    def evidence(item_type: str, item_id: uuid.UUID, label: str, field: str | None = None, value: str | None = None) -> dict[str, Any]:
        return {"type": item_type, "id": str(item_id), "label": label, "field": field, "value": value}

    invoice_ref = evidence("invoice", invoice.id, invoice.invoice_number)
    vendor = db.get(Vendor, invoice.vendor_id)
    items = list(
        db.scalars(
            select(InvoiceItem)
            .where(InvoiceItem.invoice_id == invoice.id)
            .order_by(InvoiceItem.line_number)
        )
    )
    subtotal = to_money(invoice.subtotal or ZERO)
    tax = to_money(invoice.tax_amount or ZERO)
    total = to_money(invoice.total_amount or ZERO)

    # ------------------------------------------------------------------
    # Internal validation rules
    # ------------------------------------------------------------------
    arithmetic_tolerance = Decimal(param("INV_ARITHMETIC_TOTAL", "amount_tolerance"))
    expected_total = to_money(subtotal + tax)
    total_difference = to_money(total - expected_total)
    if abs(total_difference) > arithmetic_tolerance:
        add(
            "INV_ARITHMETIC_TOTAL",
            observed=format_money(total),
            expected=format_money(expected_total),
            difference=_signed_money(total_difference),
            explanation=(
                f"Subtotal {format_money(subtotal)} plus tax {format_money(tax)} equals "
                f"{format_money(expected_total)}, but the invoice total is {format_money(total)}."
            ),
            evidence=[
                evidence("invoice", invoice.id, invoice.invoice_number, "total_amount", format_money(total)),
                evidence("invoice", invoice.id, invoice.invoice_number, "subtotal", format_money(subtotal)),
                evidence("invoice", invoice.id, invoice.invoice_number, "tax_amount", format_money(tax)),
            ],
        )

    if items:
        line_sum_tolerance = Decimal(param("INV_LINE_SUM_MISMATCH", "amount_tolerance"))
        items_sum = to_money(sum((to_money(item.line_total) for item in items), Decimal("0")))
        sum_difference = to_money(subtotal - items_sum)
        if abs(sum_difference) > line_sum_tolerance:
            add(
                "INV_LINE_SUM_MISMATCH",
                observed=format_money(subtotal),
                expected=format_money(items_sum),
                difference=_signed_money(sum_difference),
                explanation=(
                    f"The {len(items)} line items sum to {format_money(items_sum)}, "
                    f"but the invoice subtotal is {format_money(subtotal)}."
                ),
                evidence=[
                    evidence("invoice", invoice.id, invoice.invoice_number, "subtotal", format_money(subtotal)),
                    *[
                        evidence("invoice_item", item.id, f"Invoice line {item.line_number}", "line_total", format_money(item.line_total))
                        for item in items[:20]
                    ],
                ],
            )

        line_calc_tolerance = Decimal(param("INV_LINE_CALC_MISMATCH", "amount_tolerance"))
        for item in items:
            expected_line = to_money(item.quantity * item.unit_price)
            observed_line = to_money(item.line_total)
            line_difference = to_money(observed_line - expected_line)
            if abs(line_difference) > line_calc_tolerance:
                add(
                    "INV_LINE_CALC_MISMATCH",
                    subject_key=f"line:{item.line_number}",
                    observed=format_money(observed_line),
                    expected=format_money(expected_line),
                    difference=_signed_money(line_difference),
                    explanation=(
                        f"Line {item.line_number} '{item.description}': {_format_qty(item.quantity)} x "
                        f"{_format_price(item.unit_price)} equals {format_money(expected_line)}, "
                        f"but the line total is {format_money(observed_line)}."
                    ),
                    evidence=[
                        evidence("invoice_item", item.id, f"Invoice line {item.line_number}", "line_total", format_money(observed_line)),
                        evidence("invoice_item", item.id, f"Invoice line {item.line_number}", "quantity", _format_qty(item.quantity)),
                        evidence("invoice_item", item.id, f"Invoice line {item.line_number}", "unit_price", _format_price(item.unit_price)),
                    ],
                )

    min_year = int(param("INV_DATE_INVALID", "min_year"))
    max_future_days = int(param("INV_DATE_INVALID", "max_future_days"))
    today = now.date()
    max_invoice_date = today + timedelta(days=max_future_days)
    date_problem: str | None = None
    date_difference: str | None = None
    if invoice.invoice_date.year < min_year or invoice.invoice_date > max_invoice_date:
        date_problem = (
            f"Invoice date {invoice.invoice_date.isoformat()} is outside the accepted range "
            f"({min_year}-01-01 to {max_invoice_date.isoformat()})."
        )
        if invoice.invoice_date > max_invoice_date:
            date_difference = f"{(invoice.invoice_date - max_invoice_date).days} day(s) beyond the accepted range"
        else:
            date_difference = f"{(date(min_year, 1, 1) - invoice.invoice_date).days} day(s) before the accepted range"
    elif invoice.due_date is not None and invoice.due_date < invoice.invoice_date:
        date_problem = (
            f"Due date {invoice.due_date.isoformat()} is before invoice date {invoice.invoice_date.isoformat()}."
        )
        date_difference = f"{(invoice.due_date - invoice.invoice_date).days} day(s)"
    if date_problem is not None:
        add(
            "INV_DATE_INVALID",
            observed=(
                f"invoice_date={invoice.invoice_date.isoformat()}, "
                f"due_date={invoice.due_date.isoformat() if invoice.due_date else 'none'}"
            ),
            expected=(
                f"invoice_date between {min_year}-01-01 and {max_invoice_date.isoformat()}, "
                "due_date on or after invoice_date"
            ),
            difference=date_difference,
            explanation=date_problem,
            evidence=[evidence("invoice", invoice.id, invoice.invoice_number, "invoice_date", invoice.invoice_date.isoformat())],
        )

    # ------------------------------------------------------------------
    # Purchase order resolution
    # ------------------------------------------------------------------
    po: PurchaseOrder | None = None
    if invoice.purchase_order_id is not None:
        candidate = db.get(PurchaseOrder, invoice.purchase_order_id)
        if candidate is not None and candidate.organization_id == organization_id:
            po = candidate
    if po is None and invoice.po_number_raw and invoice.po_number_raw.strip():
        po = db.scalar(
            select(PurchaseOrder)
            .where(
                PurchaseOrder.organization_id == organization_id,
                func.upper(func.trim(PurchaseOrder.po_number)) == invoice.po_number_raw.strip().upper(),
            )
            .order_by(PurchaseOrder.created_at.desc())
            .limit(1)
        )
    invoice.purchase_order_id = po.id if po is not None else None
    if po is None:
        if invoice.po_number_raw:
            missing_observed = f"purchase order {invoice.po_number_raw}"
            missing_explanation = (
                f"The invoice references purchase order {invoice.po_number_raw}, "
                "but no such purchase order exists in this organization."
            )
        else:
            missing_observed = "no purchase order reference"
            missing_explanation = "The invoice does not reference any purchase order."
        add(
            "INV_MISSING_PO",
            observed=missing_observed,
            expected="an existing purchase order for this invoice",
            difference="no matching purchase order",
            explanation=missing_explanation,
            evidence=[evidence("invoice", invoice.id, invoice.invoice_number, "po_number", invoice.po_number_raw)],
        )

    # ------------------------------------------------------------------
    # Vendor identity and profile rules
    # ------------------------------------------------------------------
    if vendor is not None:
        if vendor.tax_id_normalized and invoice.vendor_tax_id_raw:
            invoice_tax = normalize_tax_id(invoice.vendor_tax_id_raw)
            if invoice_tax and invoice_tax != vendor.tax_id_normalized:
                add(
                    "VENDOR_TAX_ID_MISMATCH",
                    observed=invoice.vendor_tax_id_raw,
                    expected=vendor.tax_id or "not recorded",
                    difference="different tax IDs",
                    explanation=(
                        f"The invoice shows tax ID {invoice.vendor_tax_id_raw}, but the vendor master "
                        f"for {vendor.name} has {vendor.tax_id or 'no tax ID'}."
                    ),
                    evidence=[
                        evidence("invoice", invoice.id, invoice.invoice_number, "vendor_tax_id", invoice.vendor_tax_id_raw),
                        evidence("vendor", vendor.id, vendor.name, "tax_id", vendor.tax_id),
                    ],
                )
        if invoice.vendor_name_raw and vendor.name:
            min_similarity = int(param("VENDOR_NAME_MISMATCH", "min_similarity"))
            similarity = fuzz.token_set_ratio(
                normalize_vendor_name(invoice.vendor_name_raw), normalize_vendor_name(vendor.name)
            )
            if similarity < min_similarity:
                add(
                    "VENDOR_NAME_MISMATCH",
                    observed=invoice.vendor_name_raw,
                    expected=vendor.name,
                    difference=f"{similarity:.0f}% similarity (minimum {min_similarity}%)",
                    explanation=(
                        f"The invoice shows vendor name '{invoice.vendor_name_raw}', which is only "
                        f"{similarity:.0f}% similar to the vendor master name '{vendor.name}'."
                    ),
                    evidence=[
                        evidence("invoice", invoice.id, invoice.invoice_number, "vendor_name", invoice.vendor_name_raw),
                        evidence("vendor", vendor.id, vendor.name, "name", vendor.name),
                    ],
                )

        window_days = int(param("VENDOR_PROFILE_RECENTLY_CHANGED", "window_days"))
        if window_days > 0:
            threshold = now - timedelta(days=window_days)
            changes = list(
                db.scalars(
                    select(VendorProfileChange)
                    .where(
                        VendorProfileChange.organization_id == organization_id,
                        VendorProfileChange.vendor_id == vendor.id,
                        VendorProfileChange.created_at >= threshold,
                        VendorProfileChange.created_at <= now,
                    )
                    .order_by(VendorProfileChange.created_at.desc(), VendorProfileChange.id.desc())
                    .limit(5)
                )
            )
            if changes:
                latest = changes[0]
                reference_time = invoice.created_at or now
                days_before = max(0, (reference_time - latest.created_at).days)
                add(
                    "VENDOR_PROFILE_RECENTLY_CHANGED",
                    observed=(
                        f"{latest.field_name}: '{latest.old_value or 'empty'}' -> '{latest.new_value or 'empty'}' "
                        f"({days_before} day(s) before the invoice)"
                    ),
                    expected=f"no vendor profile changes in the last {window_days} day(s)",
                    difference=f"{days_before} day(s) before the invoice (window {window_days} day(s))",
                    explanation=(
                        f"Vendor {vendor.name} field '{latest.field_name}' changed from '{latest.old_value or 'empty'}' "
                        f"to '{latest.new_value or 'empty'}' {days_before} day(s) before the invoice was received."
                    ),
                    evidence=[
                        *[
                            evidence("vendor_profile_change", change.id, f"{change.field_name} changed", change.field_name, change.new_value)
                            for change in changes
                        ],
                        evidence("vendor", vendor.id, vendor.name, "profile", None),
                    ],
                )

    # ------------------------------------------------------------------
    # Purchase order matching rules
    # ------------------------------------------------------------------
    line_matches: list[dict[str, Any]] = []
    unmatched_lines: list[dict[str, Any]] = []
    totals_summary: dict[str, Any] = {"invoice_total": format_money(total), "po_number": None}

    if po is not None:
        po_vendor = db.get(Vendor, po.vendor_id)
        if po.vendor_id != invoice.vendor_id:
            add(
                "PO_VENDOR_MISMATCH",
                observed=vendor.name if vendor else "unknown vendor",
                expected=po_vendor.name if po_vendor else "unknown vendor",
                difference="different vendors",
                explanation=(
                    f"The invoice vendor '{vendor.name if vendor else 'unknown'}' differs from the vendor "
                    f"'{po_vendor.name if po_vendor else 'unknown'}' on purchase order {po.po_number}."
                ),
                evidence=[
                    evidence("purchase_order", po.id, po.po_number, "vendor_id", str(po.vendor_id)),
                    evidence("vendor", invoice.vendor_id, vendor.name if vendor else "unknown", "vendor", None),
                ],
            )
        else:
            po_items = list(
                db.scalars(
                    select(PurchaseOrderItem)
                    .where(PurchaseOrderItem.purchase_order_id == po.id)
                    .order_by(PurchaseOrderItem.line_number)
                )
            )
            min_description_similarity = int(param("PO_LINE_UNMATCHED", "min_description_similarity"))
            candidates: list[tuple[float, int, int, InvoiceItem, PurchaseOrderItem]] = []
            for inv_item in items:
                inv_description = normalize_vendor_name(inv_item.description)
                for po_item in po_items:
                    score = fuzz.token_set_ratio(inv_description, normalize_vendor_name(po_item.description))
                    if score >= min_description_similarity:
                        candidates.append((score, inv_item.line_number, po_item.line_number, inv_item, po_item))
            candidates.sort(key=lambda c: (-c[0], c[1], c[2]))
            used_invoice: set[uuid.UUID] = set()
            used_po: set[uuid.UUID] = set()
            matched: dict[uuid.UUID, tuple[PurchaseOrderItem, float]] = {}
            for score, _inv_no, _po_no, inv_item, po_item in candidates:
                if inv_item.id in used_invoice or po_item.id in used_po:
                    continue
                used_invoice.add(inv_item.id)
                used_po.add(po_item.id)
                matched[inv_item.id] = (po_item, score)

            quantity_tolerance_pct = Decimal(param("PO_QUANTITY_EXCEEDED", "quantity_tolerance_pct"))
            price_tolerance_pct = Decimal(param("PO_UNIT_PRICE_VARIANCE", "price_tolerance_pct"))
            price_amount_tolerance = Decimal(param("PO_UNIT_PRICE_VARIANCE", "amount_tolerance"))

            for inv_item in items:
                if inv_item.id not in matched:
                    inv_item.purchase_order_item_id = None
                    unmatched_lines.append(
                        {
                            "invoice_line": inv_item.line_number,
                            "invoice_item_id": str(inv_item.id),
                            "description": inv_item.description,
                            "line_total": format_money(inv_item.line_total),
                        }
                    )
                    add(
                        "PO_LINE_UNMATCHED",
                        subject_key=f"line:{inv_item.line_number}",
                        observed=(
                            f"line {inv_item.line_number}: {inv_item.description} "
                            f"(qty {_format_qty(inv_item.quantity)}, amount {format_money(inv_item.line_total)})"
                        ),
                        expected=f"a matching line on purchase order {po.po_number}",
                        difference="no matching line",
                        explanation=(
                            f"Invoice line {inv_item.line_number} '{inv_item.description}' has no similar "
                            f"line on purchase order {po.po_number} (minimum description similarity "
                            f"{min_description_similarity}%)."
                        ),
                        evidence=[
                            evidence("invoice_item", inv_item.id, f"Invoice line {inv_item.line_number}", "description", inv_item.description),
                            evidence("purchase_order", po.id, po.po_number, "lines", None),
                        ],
                    )
                    continue

                po_item, similarity = matched[inv_item.id]
                inv_item.purchase_order_item_id = po_item.id
                line_matches.append(
                    {
                        "invoice_line": inv_item.line_number,
                        "invoice_item_id": str(inv_item.id),
                        "po_line": po_item.line_number,
                        "po_item_id": str(po_item.id),
                        "description_similarity": round(float(similarity), 2),
                        "invoice_quantity": _format_qty(inv_item.quantity),
                        "po_quantity": _format_qty(po_item.quantity),
                        "invoice_unit_price": _format_price(inv_item.unit_price),
                        "po_unit_price": _format_price(po_item.unit_price),
                        "invoice_line_total": format_money(inv_item.line_total),
                        "po_line_total": format_money(po_item.line_total),
                        "quantity_difference": _format_qty(inv_item.quantity - po_item.quantity),
                        "unit_price_difference": _format_price(inv_item.unit_price - po_item.unit_price),
                    }
                )

                quantity_excess = inv_item.quantity - po_item.quantity
                allowed_excess = po_item.quantity * quantity_tolerance_pct / HUNDRED
                if quantity_excess > allowed_excess:
                    add(
                        "PO_QUANTITY_EXCEEDED",
                        subject_key=f"line:{inv_item.line_number}",
                        observed=f"{_format_qty(inv_item.quantity)} units",
                        expected=f"{_format_qty(po_item.quantity)} units ordered",
                        difference=f"{'+' if quantity_excess > 0 else ''}{_format_qty(quantity_excess)} units",
                        explanation=(
                            f"Line {inv_item.line_number} '{inv_item.description}' invoices "
                            f"{_format_qty(inv_item.quantity)} units, but purchase order {po.po_number} ordered "
                            f"{_format_qty(po_item.quantity)} units (allowed overage {quantity_tolerance_pct}%)."
                        ),
                        evidence=[
                            evidence("invoice_item", inv_item.id, f"Invoice line {inv_item.line_number}", "quantity", _format_qty(inv_item.quantity)),
                            evidence("purchase_order_item", po_item.id, f"{po.po_number} line {po_item.line_number}", "quantity", _format_qty(po_item.quantity)),
                        ],
                    )

                price_difference = inv_item.unit_price - po_item.unit_price
                if po_item.unit_price > 0:
                    price_pct = abs(price_difference) / po_item.unit_price * HUNDRED
                else:
                    price_pct = HUNDRED if price_difference != 0 else ZERO
                if abs(price_difference) > price_amount_tolerance and price_pct > price_tolerance_pct:
                    add(
                        "PO_UNIT_PRICE_VARIANCE",
                        subject_key=f"line:{inv_item.line_number}",
                        observed=f"{_format_price(inv_item.unit_price)} per unit",
                        expected=f"{_format_price(po_item.unit_price)} per unit",
                        difference=f"{_signed_price(price_difference)} per unit ({price_pct:.2f}%)",
                        explanation=(
                            f"Line {inv_item.line_number} '{inv_item.description}' invoices a unit price of "
                            f"{_format_price(inv_item.unit_price)}, but purchase order {po.po_number} line "
                            f"{po_item.line_number} has {_format_price(po_item.unit_price)} "
                            f"(difference {price_pct:.2f}%, allowed {price_tolerance_pct}%)."
                        ),
                        evidence=[
                            evidence("invoice_item", inv_item.id, f"Invoice line {inv_item.line_number}", "unit_price", _format_price(inv_item.unit_price)),
                            evidence("purchase_order_item", po_item.id, f"{po.po_number} line {po_item.line_number}", "unit_price", _format_price(po_item.unit_price)),
                        ],
                    )

        other_invoiced_raw = db.scalar(
            select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
                Invoice.organization_id == organization_id,
                Invoice.purchase_order_id == po.id,
                Invoice.id != invoice.id,
                Invoice.status != InvoiceStatus.REJECTED,
            )
        )
        other_invoiced = to_money(Decimal(other_invoiced_raw or 0))
        po_total = to_money(po.total_amount)
        remaining_before_invoice = to_money(po_total - other_invoiced)
        amount_tolerance = Decimal(param("PO_AMOUNT_EXCEEDED", "amount_tolerance"))
        amount_excess = to_money(total - remaining_before_invoice)
        totals_summary = {
            "invoice_total": format_money(total),
            "po_number": po.po_number,
            "po_total": format_money(po_total),
            "other_invoices_total": format_money(other_invoiced),
            "remaining_before_invoice": format_money(remaining_before_invoice),
            "amount_difference": _signed_money(amount_excess),
        }
        if amount_excess > amount_tolerance:
            add(
                "PO_AMOUNT_EXCEEDED",
                observed=format_money(total),
                expected=format_money(remaining_before_invoice),
                difference=_signed_money(amount_excess),
                explanation=(
                    f"The invoice total {format_money(total)} is greater than the remaining amount on "
                    f"purchase order {po.po_number}. PO total {format_money(po_total)} minus other "
                    f"invoices {format_money(other_invoiced)} leaves {format_money(remaining_before_invoice)} "
                    "before this invoice."
                ),
                evidence=[
                    evidence("invoice", invoice.id, invoice.invoice_number, "total_amount", format_money(total)),
                    evidence("purchase_order", po.id, po.po_number, "total_amount", format_money(po_total)),
                ],
            )

    # ------------------------------------------------------------------
    # Duplicate rules
    # ------------------------------------------------------------------
    normalized_number = normalize_invoice_number(invoice.invoice_number)
    fuzzy_min_similarity = int(param("INV_DUPLICATE_NUMBER_FUZZY", "min_similarity"))
    fuzzy_amount_tolerance_pct = Decimal(param("INV_DUPLICATE_NUMBER_FUZZY", "amount_tolerance_pct"))
    same_vendor_others = list(
        db.scalars(
            select(Invoice).where(
                Invoice.organization_id == organization_id,
                Invoice.vendor_id == invoice.vendor_id,
                Invoice.id != invoice.id,
            )
        )
    )
    for other in same_vendor_others:
        other_number = normalize_invoice_number(other.invoice_number)
        if other_number == normalized_number:
            add(
                "INV_DUPLICATE_NUMBER_EXACT",
                subject_key=f"invoice:{other.id}",
                observed=invoice.invoice_number,
                expected=f"a unique invoice number for vendor {vendor.name if vendor else 'unknown'}",
                difference=f"same invoice number as invoice {other.invoice_number}",
                explanation=(
                    f"Invoice number {invoice.invoice_number} already exists on another invoice from the "
                    f"same vendor (invoice date {other.invoice_date.isoformat()}, total "
                    f"{format_money(other.total_amount)})."
                ),
                evidence=[
                    evidence("invoice", invoice.id, invoice.invoice_number, "invoice_number", invoice.invoice_number),
                    evidence("invoice", other.id, other.invoice_number, "invoice_number", other.invoice_number),
                ],
            )
            continue
        similarity = fuzz.ratio(normalized_number, other_number)
        if similarity < fuzzy_min_similarity:
            continue
        other_total_money = to_money(other.total_amount)
        if other_total_money > 0:
            amounts_comparable = abs(total - other_total_money) <= other_total_money * fuzzy_amount_tolerance_pct / HUNDRED
        else:
            amounts_comparable = total == other_total_money
        if not amounts_comparable:
            continue
        add(
            "INV_DUPLICATE_NUMBER_FUZZY",
            subject_key=f"invoice:{other.id}",
            observed=invoice.invoice_number,
            expected=other.invoice_number,
            difference=f"{similarity:.0f}% number similarity; totals differ by {_signed_money(total - other_total_money)}",
            explanation=(
                f"Invoice number {invoice.invoice_number} is {similarity:.0f}% similar to invoice number "
                f"{other.invoice_number} from the same vendor. The invoice totals are {format_money(total)} "
                f"and {format_money(other_total_money)}."
            ),
            evidence=[
                evidence("invoice", invoice.id, invoice.invoice_number, "invoice_number", invoice.invoice_number),
                evidence("invoice", other.id, other.invoice_number, "invoice_number", other.invoice_number),
                evidence("invoice", invoice.id, invoice.invoice_number, "total_amount", format_money(total)),
                evidence("invoice", other.id, other.invoice_number, "total_amount", format_money(other_total_money)),
            ],
        )

    documents = list(
        db.scalars(
            select(Document).where(
                Document.organization_id == organization_id, Document.invoice_id == invoice.id
            )
        )
    )
    for document in documents:
        other_documents = list(
            db.scalars(
                select(Document).where(
                    Document.organization_id == organization_id,
                    Document.checksum_sha256 == document.checksum_sha256,
                    Document.id != document.id,
                    Document.invoice_id.is_not(None),
                )
            )
        )
        for other_document in other_documents:
            if other_document.invoice_id == invoice.id:
                continue
            other_invoice = db.get(Invoice, other_document.invoice_id)
            other_label = other_invoice.invoice_number if other_invoice is not None else str(other_document.invoice_id)
            add(
                "INV_DUPLICATE_DOCUMENT",
                subject_key=f"document:{other_document.id}",
                observed=f"SHA-256 {document.checksum_sha256[:16]}...",
                expected="a unique file hash within the organization",
                difference=f"same file as invoice {other_label}",
                explanation=(
                    f"The uploaded file '{document.original_filename}' has the same SHA-256 hash as the "
                    f"document of invoice {other_label} ('{other_document.original_filename}')."
                ),
                evidence=[
                    evidence("document", document.id, document.original_filename, "checksum_sha256", document.checksum_sha256),
                    evidence("document", other_document.id, other_document.original_filename, "checksum_sha256", other_document.checksum_sha256),
                    evidence("invoice", other_document.invoice_id, other_label, None, None),
                ],
            )

    # ------------------------------------------------------------------
    # Persist alerts and matching summary
    # ------------------------------------------------------------------
    alerts = risk_service.replace_invoice_alerts(
        db, organization_id=organization_id, invoice=invoice, drafts=drafts
    )
    has_alerts = bool(drafts)
    if po is None:
        invoice.match_status = MatchStatus.UNMATCHED
        invoice.status = InvoiceStatus.EXCEPTION if has_alerts else InvoiceStatus.VALIDATED
    else:
        invoice.match_status = MatchStatus.MISMATCHED if has_alerts else MatchStatus.MATCHED
        invoice.status = InvoiceStatus.EXCEPTION if has_alerts else InvoiceStatus.MATCHED
    invoice.matched_at = now
    invoice.match_summary = {
        "purchase_order_id": str(po.id) if po is not None else None,
        "po_number": po.po_number if po is not None else invoice.po_number_raw,
        "evaluated_at": now.isoformat(),
        "line_matches": line_matches,
        "unmatched_invoice_lines": unmatched_lines,
        "totals": totals_summary,
        "alert_count": len(alerts),
        "rules_triggered": triggered,
    }
    db.flush()
    return InvoiceEvaluation(invoice=invoice, alerts=alerts, rules_triggered=triggered)
