# Screenshots

These images come from a local ProcureMind instance with demo data (one organization, two
vendors sharing a bank account, a matched invoice and a duplicate invoice, one investigation).
They are real browser captures of the running app, not mockups. The demo rows were removed
after the capture.

## Login

![Login page](screenshots/login.png)

## Dashboard

![Dashboard](screenshots/dashboard.png)

Live totals, spend trend, risk categories and recent investigations.

## Invoices

![Invoices list](screenshots/invoices.png)

Two invoices with the same number: one matched to the PO, one with an amount mismatch.

## Risk alerts

![Risk alerts](screenshots/risk-alerts.png)

Duplicate, matching and arithmetic alerts, plus the 16 detection rules.

## Investigation workspace

![Investigation workspace](screenshots/investigations.png)

Agent steps, grounded findings, evidence links, warnings from the disabled local model and
the human approve/reject gate.

## Reports

![Reports](screenshots/reports.png)

A draft investigation report before the human decision.

## Responsive layout

The dashboard was checked at a 390 px viewport. The document scroll width is 375 px, so there
is no horizontal overflow. Content stacks in one column and the sidebar becomes a drawer. A
responsive screenshot was not kept because headless Chrome enforces a minimum window width,
which made the capture misleading; the measured layout is the reliable check.
