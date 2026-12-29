# Screenshots

These images are real browser captures of the running application, not mockups. They were
taken from a local instance with a demo organization ("Northwind Industrial Group") that had
three vendors, three purchase orders, four processed invoices, five risk alerts, one indexed
policy document and two agent investigations. The demo rows were removed after the capture.

Local model (`qwen3:4b` through Ollama) was enabled for the capture. The investigation
screenshot shows a run that finished with the deterministic recommendation fallback, because
the local model timed out on that step. That is the real failure behaviour: the run still
produces findings, a synthesis and a recommendation, and stops for human review.

## Login

![Login page](screenshots/login.png)

Organization sign-in, with the new organization tab next to it.

## Dashboard

![Dashboard](screenshots/dashboard.png)

Live totals, spend trend, risk categories, purchase order discrepancies, top vendors and
recent investigations.

## Invoices

![Invoices list](screenshots/invoices.png)

Four invoices: one matched to its purchase order, two with amount or price mismatches, and one
without a purchase order. Two invoices share the number INV-2026-0451, which is how the
duplicate alert was produced.

## Risk alerts

![Risk alerts](screenshots/risk-alerts.png)

Duplicate number, purchase order amount, unit price variance and missing purchase order
alerts, plus the 16 detection rules with their severity.

## Investigation workspace

![Investigation workspace](screenshots/investigations.png)

Agent findings with source links, the AI synthesis, the recommendation, the human approval
gate and the degraded-step warning.

## Reports

![Reports](screenshots/reports.png)

An investigation report marked approved after the human decision.

## Vendors and vendor detail

![Vendors list](screenshots/vendors.png)

![Vendor detail](screenshots/vendor-detail.png)

Vendor master data, masked bank account, ML risk analysis and profile change history.

## Knowledge base

![Knowledge base](screenshots/knowledge.png)

An indexed payment approval policy with its page and chunk counts.

## Responsive layout

The dashboard was checked at a 390 px viewport. The document scroll width is 375 px, so there
is no horizontal overflow. Content stacks in one column and the sidebar becomes a drawer. A
responsive screenshot was not kept because headless Chrome enforces a minimum window width,
which made the capture misleading; the measured layout is the reliable check.
