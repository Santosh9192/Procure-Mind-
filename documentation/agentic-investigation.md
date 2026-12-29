# Agentic investigation engine

Phase 6 adds a controlled investigation workflow for suspicious invoices. The workflow uses
LangGraph, the existing FastAPI services, the saved ML model and the procurement RAG store.

The goal is not autonomous enforcement. The goal is a traceable investigation that ends at a
human decision.

## Workflow

The graph is fixed and has no cycles:

```
risk alert
  -> supervisor
  -> invoice analysis
  -> vendor history analysis
  -> purchase order matching
  -> procurement document retrieval
  -> evidence aggregation
  -> investigation synthesis
  -> recommendation
  -> report generation
  -> human review gate
  -> audit logging
```

The supervisor checks the run against `AGENT_MAX_STEPS`. The graph is invoked with a LangGraph
`recursion_limit` computed from the same setting. A fixed graph plus both limits prevents
infinite agent loops.

## Typed state

`investigation/state.py` defines `InvestigationState` as a `TypedDict`. It carries the
investigation and organization ids, alert and invoice context, findings, agent steps, tool
calls, warnings, synthesis, recommendation and report. Values are JSON serializable.

Each run is saved in `investigation_runs`:

- `state`: the latest graph state as JSONB
- `status`: pending, running, awaiting_review, completed, failed or rejected
- `current_step`, `model`, `error`, `started_at`, `completed_at`

Each agent step is saved in `investigation_steps`:

- sequence, agent name and status
- summary and error
- every tool call with safe arguments, duration, result summary and status
- start and finish time, duration

## Agents and tools

| Agent | Read-only tools | Main output |
|---|---|---|
| Supervisor | `get_invoice_details` | Run plan and invoice context |
| Invoice Analysis | `get_invoice_details`, `get_risk_analysis`, `detect_duplicate_invoice` | Alert, ML signal and duplicate findings |
| Vendor Analysis | `get_vendor_history` | Status, profile, concentration and history findings |
| PO Matching | `compare_purchase_order` | Missing PO, vendor, line, quantity, price and amount findings |
| Evidence Retrieval | `search_procurement_documents` | Policy references with real page numbers |
| Evidence Aggregation | none | Deduplicated findings, saved evidence rows |
| Investigation Synthesis | none | Validated summary or deterministic fallback |
| Recommendation | none | Validated advisory actions and risk level |
| Report Generation | none | Draft report with every finding and source |
| Human Review Gate | none | Status becomes awaiting_review |
| Audit Logging | none | Audit event with counts and finding ids |

All six tools live in `investigation/tools.py`. They only read database rows, saved model
files or stored knowledge vectors. A tool cannot write, delete, pay, approve or change a bank
account. `InvestigationContext.call_tool` rejects any tool that is not marked read-only.

## Grounding and validation

Findings are built in code from tool output. Each finding has:

- a category, title, detail, severity and confidence
- at least one source reference with a real record id or knowledge document page

The local model may write the investigation summary and the recommendation. Both are parsed
with Pydantic:

- `SynthesisOutput` requires a summary, existing finding ids and confidence.
- Every number in the summary must appear in the cited findings.
- `RecommendationOutput` accepts only `hold_invoice`, `request_supporting_documents`,
  `escalate_to_manager`, `review_vendor_master` or `no_action`.
- Unknown finding ids and `requires_human_approval: false` are rejected.

Invalid schema, unknown ids, unsupported numbers, invalid JSON, a model timeout or an
unavailable model use a deterministic fallback. The fallback is built from the same findings,
and the run records a warning. This is why structured output validation does not cause a
fabricated recommendation.

## Persistence and evidence

Evidence rows use the existing `evidence` table. Each row stores the finding detail in
`content` and a `locator` JSONB object:

```json
{
  "finding_id": "F-001",
  "sources": [
    {
      "source_type": "invoice",
      "source_id": "uuid",
      "label": "Invoice INV-2026-0042",
      "field": null,
      "page_number": null
    }
  ],
  "generated_by": "investigation_agents",
  "run_id": "uuid"
}
```

Knowledge sources include the knowledge document id, chunk id, title and page number from the
stored chunk. Evidence is deduplicated by finding title and first source id, so a rerun does
not duplicate records.

## Human approval

A run always finishes with status `awaiting_review`. The investigation moves to
`pending_approval` and the report stays a draft.

`POST /api/v1/investigations/{id}/review` accepts `approve` or `reject`:

- Approve closes the investigation, stores the human conclusion, marks the run `completed` and
  the report `approved`.
- Reject returns the investigation to `open`, marks the run `rejected` and keeps the report a
  draft.

No endpoint can execute a payment, change a bank account, delete a business record or approve a
transaction. Approval only records a human decision about the investigation.

## APIs

| Method | Path | Permission |
|---|---|---|
| POST | `/api/v1/investigations` | `investigations:write` |
| GET | `/api/v1/investigations` | `investigations:read` |
| GET | `/api/v1/investigations/{id}` | `investigations:read` |
| POST | `/api/v1/investigations/{id}/run` | `investigations:write` |
| GET | `/api/v1/investigations/{id}/evidence` | `investigations:read` |
| POST | `/api/v1/investigations/{id}/review` | `investigations:write` |
| GET | `/api/v1/reports` | `reports:read` |
| GET | `/api/v1/reports/{id}` | `reports:read` |
| GET | `/api/v1/dashboard/summary` | authenticated |

## Tests

`backend/tests/test_investigation_api.py` covers:

- a duplicate-invoice alert investigated from start to finish
- the exact agent order and all six tool calls
- grounded finding source references and the draft report listing every finding id
- persisted evidence with sources
- tenant isolation and auditor read-only access
- invalid and unsafe model output falling back to deterministic results
- a model timeout producing a completed run with warnings
- real dashboard aggregates and report listing

The test suite uses the deterministic test embedder and a stand-in model. It does not call
Ollama or download model files. One targeted run of the investigation, model and migration
tests passed. The assistant report should state that real Qwen output was not exercised for
this phase unless a separate smoke run is done.
