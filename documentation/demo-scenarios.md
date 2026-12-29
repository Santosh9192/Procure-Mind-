# Demo scenarios

Five short scenarios for a live demo. Each one uses real data and the real API. No mock
numbers are shown anywhere.

Prerequisites: the backend and frontend run, and you have an admin account (see
[`installation.md`](installation.md)).

## Scenario 1 - Invoice extraction and three-way matching

Goal: show that an invoice is read, matched and scored, and that a mismatch is flagged.

1. Open **Vendors** and create a vendor:
   - Name: `Acme Industrial Supplies Inc.`
   - Code: `V-ACME-01`
   - Tax ID: `US-94-1234567`
   - Bank: `First National Bank`, account `123456789012`
2. Open **Purchase orders** and create a PO for that vendor:
   - PO number `PO-2026-1001`
   - Issue date `2026-03-01`, currency USD, tax `50.00`
   - Items: `Industrial Bearings`, qty 10, unit price 25.00; `Steel Fasteners Kit`, qty 20,
     unit price 12.50
   - Total is computed: 550.00
3. Open **Invoices** and upload a PDF, PNG or JPG of an invoice for that vendor.
4. Wait for the document status to become `processed` (a few seconds), then open the invoice.

Expected: extracted number, dates, vendor, amounts and line items are visible. The match
status shows whether the PO matched. If the invoice differs from the PO, alerts appear in
**Risk alerts**. The document can be opened from the invoice.

What to say: extraction is deterministic first; the local model only fills ambiguous fields
and every value is validated again. Nothing is paid.

## Scenario 2 - Duplicate invoice and a human decision

Goal: show duplicate detection, the agent investigation and the mandatory human approval.

1. Create a vendor and a PO, as in scenario 1.
2. Upload the same invoice file twice. The second upload is rejected with 409: the SHA-256
   hash already exists.
3. Instead, upload a second invoice with the **same invoice number** and a different file.
4. Open **Risk alerts**. There is a duplicate-number alert with evidence pointing at both
   invoices.
5. Select the alert and **create an investigation**, then **run** it.
6. The run finishes at **awaiting review**. Inspect steps, tool calls, findings, evidence with
   page/source references, and the draft report.
7. Approve or reject with a note.

Expected: the run shows each agent step and its duration. Approval closes the investigation
and marks the report approved. Rejection reopens the investigation. The buttons are disabled
for an auditor.

What to say: agents can only read. They cannot approve, pay or change bank details. A human
decision is always required.

## Scenario 3 - Grounded policy answer with citations

Goal: show retrieval, citations and refusal when evidence is missing.

1. Open **Knowledge base** and upload a payment approval policy PDF that states, for example:
   "Payments above 100,000 USD require approval by the Chief Financial Officer."
2. Open **AI assistant** and ask: "Who approves payments above 100,000 USD?"
3. Read the answer and open the citation to the exact page and quote.
4. Ask an unrelated question: "What is the capital of France?"

Expected: the first answer cites the uploaded policy with page numbers. The second returns
the fixed refusal "Insufficient supporting information found in the available procurement
documents." instead of guessing.

If Ollama is not running, the assistant shows an unavailable state. Upload and indexing still
work; only answer generation needs the model.

## Scenario 4 - Roles and tenant isolation

Goal: show that the UI and the API enforce roles and organizations.

1. As admin, open **User management** and create a user with the `auditor` role.
2. Log out and log in as the auditor.

Expected: no Approvals or User management in the navigation. Read-only pages are visible.
Directly opening a write action fails with 403 from the API. If you call
`/api/v1/investigations/{id}/review` with the auditor token, the API returns 403.

3. Register a second organization in a private window and create a vendor there.
4. As the auditor of the first organization, try to read the second organization's vendor ID
   with the API.

Expected: 404, not 403. Records in other organizations are invisible.

## Scenario 5 - Failure handling

Goal: show that failures are visible and do not take the app down.

1. Stop Ollama. Ask the AI assistant a question.
   Expected: a clear unavailable message, not a broken page.
2. Upload a scanned PDF with Tesseract removed or `TESSERACT_CMD` wrong.
   Expected: the document is marked failed with an OCR error. Digital PDFs still work.
3. Remove the active ML model (or use a fresh install without training).
   Expected: ML panels show "model unavailable" with 404/503. Other features work.
4. Stop PostgreSQL and reload the page.
   Expected: the UI shows an error state; `/api/v1/health/ready` returns 503; the process
   stays up. Start PostgreSQL and reload: data returns.
5. Send more than 10 login requests in a minute.
   Expected: HTTP 429 with `Retry-After`.

## Demo data tip

The ML training script also produces a synthetic dataset for model evaluation, but it does
not insert business rows into the API database. Create demo vendors, POs and invoices through
the UI or the API so that every screen shows the same real records.
