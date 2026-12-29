# Architecture

ProcureMind is a multi-tenant procurement intelligence application. It has two deployable
parts: a FastAPI backend and a React single-page frontend. A PostgreSQL database stores all
business data. Redis is optional and stores shared rate-limit counters when more than one
API worker runs. A local Ollama server is optional for answers, investigation narratives
and ambiguous field extraction.

## Runtime topology

```
Browser ──HTTPS──> nginx (frontend container)
                     │  static files (React build)
                     └─/api/* proxy──> FastAPI (backend container, port 8000)
                                          │
                        ┌─────────────────┼──────────────────┐
                        ▼                 ▼                  ▼
                   PostgreSQL          Redis           Ollama (optional, host)
                   (all data)      (rate limits)        qwen3:4b
                                          │
                                     local disk volumes
                                     /app/storage  (uploads, ChromaDB)
                                     /app/artifacts (joblib ML models)
```

- `docker-compose.yml` runs `db`, `redis`, `backend` and `frontend` on one private network.
- The frontend calls the API with relative URLs (`/api/v1`). In development, Vite proxies
  `/api` to `http://127.0.0.1:8000`. In containers, nginx proxies `/api/` to `backend:8000`.
- Health probes: `GET /api/v1/health/live` (process up) and `GET /api/v1/health/ready`
  (PostgreSQL reachable). Both are public and not rate limited.

## Backend layers

```
app/api/v1/endpoints   HTTP: routing, status codes, request/response schemas, permissions
app/services           Business logic and transactions
app/repositories       Tenant-scoped queries (users, organizations, audit logs)
app/models             SQLAlchemy 2.0 tables and constraints
app/schemas            Pydantic request/response models
app/core               Settings, security, permissions, logging, error envelope
app/middleware         Request ID + logging, rate limiting, security headers
ml/                    Synthetic data, features, training, anomaly + fraud inference
rag/                   Chunking, embeddings, ChromaDB store, retrieval, grounded answer validation
investigation/         Typed LangGraph workflow, read-only tools, output validation
```

The rule is: endpoint -> service -> model. Endpoints hold no business rules. Services receive
`organization_id` from the authenticated user and add it to every query.

## Request pipeline

1. `RequestContextMiddleware` assigns a request ID, rejects bodies over the configured size
   and logs one structured JSON line per request (method, path, status, duration, client IP).
2. `RateLimitMiddleware` applies a fixed-window limit: `RATE_LIMIT_AUTH_REQUESTS` per window
   for `/auth/login` and `/auth/register`; `RATE_LIMIT_REQUESTS` for
   other routes. Counters live in memory, or in Redis when `RATE_LIMIT_REDIS_URL` is set.
3. `SecurityHeadersMiddleware` adds `X-Content-Type-Options`, `X-Frame-Options`,
   `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Resource-Policy`, a strict
   `Content-Security-Policy` for API responses and HSTS in production.
4. CORS checks the origin against `CORS_ORIGINS` (explicit list, credentials allowed).
5. `require_permission(...)` resolves the JWT, loads the user and organization, and checks the
   permission matrix. The role comes from the database row, not from the token claim.
6. The endpoint and service run inside one database transaction. Errors are mapped by the
   global handlers to one JSON envelope: `{"error": {"code", "message", "request_id", ...}}`.

## Invoice pipeline

```
POST /invoices/upload
  ├─ validate file: extension, declared MIME, magic bytes, size, PDF structure and page count,
  │  image decode and pixel limit
  ├─ sanitize display file name; store as orgs/<org_id>/documents/<document_id>/original.<ext>
  ├─ hash SHA-256; reject a duplicate file in the same organization (409)
  └─ 202 Accepted, return document status
        │  FastAPI BackgroundTasks (in-process worker)
        ▼
  processing.process_document_in_background(document_id)
    1. extract text (PyMuPDF; Tesseract OCR fallback for scans or empty text)
    2. parse fields with deterministic regex rules; optional LLM only fills gaps and every
       value is re-validated
    3. create or match the vendor, create the invoice and line items
    4. match against the linked purchase order (vendor identity, amounts, quantities, prices, tax)
    5. run deterministic risk rules and write idempotent alerts (fingerprint unique per org)
    6. ML scoring when an active model exists; it never blocks failure of processing
    7. write status, extraction metadata and audit events
```

Background jobs open their own database session. A failed job records the error on the
document and keeps the API responsive. See "Limits" for the single-process nature of
in-process jobs.

## Matching and risk rules

- Matching compares invoice totals, subtotals, tax, quantities and unit prices with the linked
  PO and its items, and checks vendor identity fields.
- Risk rules (`app/services/risk_rules.py`) are deterministic: duplicate invoice number,
  duplicate file hash, fuzzy duplicate vendor or invoice, bank account change, tax ID mismatch,
  PO overbilling, price variance, quantity variance, tax variance, missing PO, unusual amount
  and similar. Each rule produces a stable fingerprint, so re-evaluation updates the same alert.
- Alerts are reviewed by humans. The system never blocks, pays or authorises a payment.

## Machine learning

- `ml/` trains on a seeded synthetic dataset. Splits are vendor-disjoint. Artifacts are saved
  with joblib under `backend/artifacts/procurement_risk/v1/`.
- Active model versions are stored in `ml_model_versions`. The model registry is global to the
  installation; scoring data is always read inside the caller's organization.
- Models are loaded lazily on first use and cached (`ml.inference._load_cached`, keyed by path
  and metadata mtime). An installation without model artifacts still works: the ML endpoints
  return 404/503 with a clear code and all other features continue.
- Scoring uses a Random Forest classifier (fraud probability) and an Isolation Forest
  (unsupervised anomaly score, 0-100). Risk levels come from the higher of the two.

## Knowledge assistant (RAG)

- Uploaded policy PDFs are chunked per page with overlap, embedded with Sentence Transformers
  and stored in a persistent ChromaDB collection with `organization_id` metadata.
- Retrieval is hybrid: dense candidates from ChromaDB plus lexical candidates, fused, then an
  optional deterministic reranker. All lookups filter by `organization_id`.
- The local model returns JSON. Every citation quote and number is checked against the
  retrieved sources. A failed check returns a fixed refusal. The model is not trusted to
  invent facts.

## Agentic investigations

- A LangGraph workflow runs fixed steps: supervisor, invoice analysis, vendor analysis, PO
  matching, policy retrieval, evidence aggregation, synthesis, recommendation and report.
- Tools are read-only and organization-scoped. The graph has no cycles; step count and
  recursion are bounded. Every step and tool call is saved.
- Invalid LLM output, timeouts and outages fall back to a deterministic grounded narrative
  and add a warning to the run.
- The run stops at `awaiting_review`. Only a human with `investigations:write` can approve or
  reject. Approval sets the report to `approved` and closes the investigation; it never pays.

## Multi-tenancy

- Every tenant table carries `organization_id` with an indexed foreign key and cascades on
  organization delete.
- Authentication resolves the organization from the user row. Tokens carry an `org` claim
  that must match the user's current organization.
- All service queries filter by `organization_id`. Cross-tenant IDs return 404, not 403, so
  existence is not leaked.
- Stored files live under `orgs/<org_id>/...`; the storage key contains only server-generated
  UUIDs, never client input. Knowledge vectors carry `organization_id` metadata.
- Tests assert isolation for users, vendors, invoices, documents, alerts, investigations,
  reports and knowledge documents.

## Concurrency and LLM limits

- Local LLM calls (invoice field aid and RAG answers) pass through
  `app.llm.concurrency.llm_slot()`, a process-wide semaphore sized by `LLM_MAX_CONCURRENCY`
  (default 2). This prevents many requests from queueing inside Ollama and timing out.
- LLM calls have hard HTTP timeouts (`LLM_TIMEOUT_SECONDS`, `RAG_ANSWER_TIMEOUT_SECONDS`,
  `AGENT_LLM_TIMEOUT_SECONDS`). A timeout is handled as an unavailable model, not a 500.
- Database access uses a SQLAlchemy connection pool (`DATABASE_POOL_SIZE`,
  `DATABASE_MAX_OVERFLOW`). Sync endpoints run in FastAPI's thread pool.

## Failure behaviour

| Failure | Behaviour |
|---|---|
| PostgreSQL down at startup | API refuses to start with a clear message |
| PostgreSQL down at runtime | Readiness returns 503; requests return the standard error envelope |
| File extraction fails | Document marked failed with an error; API keeps working |
| OCR (Tesseract) missing | Scanned PDF and image uploads fail; digital PDFs still work |
| Ollama down or slow | Extraction continues without LLM; RAG returns refusal/503; investigation falls back to grounded deterministic output |
| ML model missing | ML endpoints return 404/503 with `model_not_found` / `model_unavailable`; other features unaffected |
| Redis down or unreachable | Rate limiter logs a warning and falls back to in-process counters |
| Invalid or expired token | 401 with `invalid_token` / `token_expired` |
| Wrong role | 403 `permission_denied` |
| Cross-tenant resource | 404 `not_found` |
| Too many requests | 429 `rate_limit_exceeded` with `Retry-After` |

## Limits and known gaps

- Invoice processing runs as an in-process FastAPI background task, not an external queue.
  If the API process stops during processing, the document stays in `processing` and must be
  uploaded again. A durable queue (for example Redis + RQ/Celery) is not implemented.
- Rate limiting falls back to per-process counters when Redis is not configured or down.
- ChromaDB and ML artifacts use local disk volumes; they are not replicated.
- There is no refresh-token rotation; access tokens expire after
  `ACCESS_TOKEN_EXPIRE_MINUTES`.
- See `documentation/security.md` and the production-readiness checklist in `README.md`.
