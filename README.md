# ProcureMind

AI-powered procurement intelligence, fraud detection and investigation platform.

Current status:

- **Phase 1** - backend foundation: FastAPI, SQLAlchemy 2.0, PostgreSQL, Alembic, Pydantic,
  JWT authentication, Argon2 password hashing, role-based access control, organization-level
  isolation, structured logging, error handling, health checks and tests.
- **Phase 2** - invoice intelligence: PDF/PNG/JPG upload validation, SHA-256 deduplication,
  secure storage, PyMuPDF text extraction with Tesseract OCR fallback, optional local LLM aid,
  normalized invoice data, line items, search/filter/pagination and audit events.
- **Phase 3** - procurement matching and deterministic risk rules: purchase orders and line
  items, vendor identity checks, amount/quantity/price/tax matching, duplicate detection
  (SHA-256 and RapidFuzz), configurable rules and structured alerts with human status flow.
- **Phase 4** - machine learning: synthetic procurement dataset, feature engineering, Isolation
  Forest anomaly detection, Random Forest fraud classification, joblib model persistence,
  model version registry, inference and vendor risk APIs, evaluation report.
- **Phase 5** - procurement RAG and local GenAI assistant: knowledge document upload, PDF
  text extraction, page-aware chunking, Sentence Transformers embeddings, persistent ChromaDB
  vectors, organization-level filtering, hybrid retrieval, optional reranking, grounded answers
  through local Qwen3 4B (Ollama), strict citation validation and a fixed refusal for missing
  evidence.
- **Phase 6** - agentic investigation engine: a typed LangGraph workflow with supervisor,
  invoice, vendor, purchase order, evidence retrieval, synthesis, recommendation and report
  agents. Six read-only tools, persisted run state, step and tool-call tracking, saved evidence,
  structured output validation, LLM timeouts, bounded execution, audit events and a mandatory
  human review gate.
- **Phase 7** - React frontend: Vite, TypeScript, Tailwind CSS, React Router, TanStack Query,
  Axios, Zustand, Recharts, React Hook Form and Zod. Sixteen pages use the live API, including
  real dashboard aggregates, an investigation workspace, a cited AI assistant and role-aware
  navigation and actions.
- **Phase 8** - production readiness: rate limiting with shared Redis counters, security
  headers, production configuration checks, LLM concurrency limits, hot-path database indexes,
  security regression tests, a performance benchmark, Dockerfiles, a Docker Compose stack with
  PostgreSQL and Redis, and full architecture, schema, API, installation, deployment, security
  and demo documentation.

## Screenshots

Every screenshot below comes from the running application with a real PostgreSQL database.
The records are invoices, purchase orders and alerts created through the API. Nothing is
mocked. The demo organization is "Northwind Industrial Group".

**Dashboard** - live spend, open alerts, risk categories and recent investigations.

<img src="documentation/screenshots/dashboard.png" alt="Dashboard with live procurement metrics" width="900" />

**Invoices** - extracted invoices with purchase order match status and exceptions.

<img src="documentation/screenshots/invoices.png" alt="Invoice list with match status" width="900" />

**Risk alerts** - deterministic rule hits with severity, category and review status.

<img src="documentation/screenshots/risk-alerts.png" alt="Risk alerts list" width="900" />

**Investigation workspace** - agent steps, cited findings, AI synthesis, recommendation and the
human approval gate.

<img src="documentation/screenshots/investigations.png" alt="Investigation workspace with findings and approval buttons" width="900" />

**Reports** - approved investigation reports with the human decision.

<img src="documentation/screenshots/reports.png" alt="Reports list" width="900" />

**Vendors** - vendor master data, bank details and risk exposure.

<img src="documentation/screenshots/vendors.png" alt="Vendor list" width="900" />

**Vendor detail** - profile, ML risk analysis and profile change history.

<img src="documentation/screenshots/vendor-detail.png" alt="Vendor detail with ML risk analysis" width="900" />

**Knowledge base** - policy documents indexed for grounded answers with page citations.

<img src="documentation/screenshots/knowledge.png" alt="Knowledge base with an indexed policy" width="900" />

**Sign in** - organization login and new organization registration.

<img src="documentation/screenshots/login.png" alt="Sign in page" width="900" />

More captures and the steps to reproduce them are in
[`documentation/screenshots.md`](documentation/screenshots.md).

## Layout

```
ProcureMind/
├── backend/
│   ├── alembic/                 Alembic environment and migrations
│   │   └── versions/            0001 initial, 0002 invoices, 0003 ML, 0004 RAG,
│   │                            0005 investigations, 0006 production indexes
│   ├── app/
│   │   ├── api/                 HTTP layer (routes + dependencies only)
│   │   │   ├── deps.py          get_current_user, require_permission
│   │   │   └── v1/              Versioned routers and endpoints
│   │   ├── core/                Settings, logging, errors, security, permissions
│   │   ├── db/                  Engine, session, declarative base, mixins
│   │   ├── middleware/          Request ID and request logging
│   │   ├── models/              24 SQLAlchemy 2.0 tables
│   │   ├── repositories/        Tenant-scoped data access
│   │   ├── schemas/             Pydantic request/response models
│   │   ├── services/            Business logic
│   │   └── main.py              Application factory
│   ├── ml/                      Separate ML module (synthetic data, features, training, inference)
│   ├── rag/                     Retrieval and grounded answering (chunking, ChromaDB, prompting)
│   ├── investigation/           Typed LangGraph workflow, read-only tools and validation
│   ├── scripts/                 Synthetic samples, ML training and evaluation scripts
│   ├── artifacts/               Saved joblib models (created by the training script)
│   ├── storage/                 Uploaded files and persistent ChromaDB data (created at runtime)
│   ├── tests/                   Unit and integration tests
│   ├── alembic.ini
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── Dockerfile               API image with migrations on start
│   └── .env.example
├── documentation/               Architecture, schema, API, install, deploy, security, demos
├── frontend/                    React + TypeScript application (16 pages)
│   ├── src/lib/                 Axios client, typed endpoints, types and helpers
│   ├── src/components/          Design system, layout, icons and report renderer
│   ├── src/pages/               Dashboard, invoices, vendors, risk, investigations, etc.
│   ├── src/store/               Zustand auth and UI stores
│   ├── Dockerfile               Build the app, serve it with nginx
│   ├── nginx.conf               SPA fallback, /api proxy and security headers
│   └── README.md
├── docker-compose.yml           PostgreSQL, Redis, API and web UI
├── .env.example                 Compose environment example
└── README.md
```

Layer rule: endpoint -> service -> repository -> model. Endpoints contain no business logic.

## Requirements

- Python 3.12 or 3.13
- PostgreSQL 15+ (tested on PostgreSQL 18)
- Tesseract OCR (optional; needed for scanned invoices)
- Ollama with `qwen3:4b` for the knowledge assistant (optional; answers are refused when it is down)
- ChromaDB and Sentence Transformers (installed from `requirements.txt`; the first knowledge
  upload downloads the all-MiniLM-L6-v2 model, about 90 MB)
- LangGraph (installed from `requirements.txt`) for the investigation workflow
- Node.js 20+ and npm for the frontend

## Setup

Run all commands from `backend/`.

### 1. Virtual environment and dependencies

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt      # Windows
# source .venv/bin/activate && pip install -r requirements-dev.txt   # Linux / macOS
```

### 2. PostgreSQL

Option A: use your own PostgreSQL server. Create two databases and set `DATABASE_URL`
and `TEST_DATABASE_URL` in `backend/.env`:

```sql
CREATE USER procuremind WITH PASSWORD 'change-me';
CREATE DATABASE procuremind OWNER procuremind;
CREATE DATABASE procuremind_test OWNER procuremind;
```

Option B: project-local cluster on port 5433 (no admin rights needed, trust auth, development only):

```bash
PGBIN="/c/Program Files/PostgreSQL/18/bin"
"$PGBIN/initdb.exe" -D ../.pgdata -U postgres -E UTF8 --auth=trust --locale=C
"$PGBIN/pg_ctl.exe" -D ../.pgdata -l ../.pgdata/server.log -o "-p 5433 -c listen_addresses=localhost" start
"$PGBIN/createdb.exe" -h localhost -p 5433 -U postgres procuremind
"$PGBIN/createdb.exe" -h localhost -p 5433 -U postgres procuremind_test
```

Stop the cluster with: `"$PGBIN/pg_ctl.exe" -D ../.pgdata stop`

### 3. Environment file

```bash
cp .env.example .env
```

Then edit `.env`. Set a real `JWT_SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

### 4. Migrations

```bash
.venv/Scripts/python.exe -m alembic upgrade head        # apply all migrations
.venv/Scripts/python.exe -m alembic current             # show current revision
.venv/Scripts/python.exe -m alembic downgrade base      # drop all tables
.venv/Scripts/python.exe -m alembic revision --autogenerate -m "describe change"   # new migration
```

### 5. Run the backend

```bash
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json
- Health: `GET /api/v1/health/live`, `GET /api/v1/health/ready`

### 6. Tests

Tests use a separate database (`TEST_DATABASE_URL`, default `procuremind_test`).
They create and drop their own schema; they never touch the development database.
The migration test also creates and drops a scratch database `procuremind_migration_test`.

```bash
.venv/Scripts/python.exe -m pytest
```

### 7. Machine-learning models

The ML module is separate from the API code. It trains on synthetic data and saves joblib
artifacts under `backend/artifacts/`. Version rows are stored in `ml_model_versions`.

```bash
.venv/Scripts/python.exe scripts/train_ml_models.py          # train, save vN, register and activate
.venv/Scripts/python.exe scripts/evaluate_ml_models.py       # write ../documentation/ml-evaluation.md
```

Models are reproducible: the same `--seed` (default 42) and vendor count give the same
dataset fingerprint, split and metrics. Splits are vendor-disjoint: a vendor is only in
one of training, validation or test.

The report is in [`documentation/ml-evaluation.md`](documentation/ml-evaluation.md). The
models use synthetic data only. Do not read the metrics as real-world fraud accuracy.

### 8. Procurement knowledge assistant (RAG)

Start Ollama and make sure the answer model is present:

```bash
ollama pull qwen3:4b
```

Upload a procurement PDF, then ask a question:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/knowledge/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@payment-policy.pdf" -F "category=payment_approval_policy"

curl -X POST http://127.0.0.1:8000/api/v1/knowledge/query \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"question":"Who approves payments above 100,000 USD?"}'
```

Uploads are indexed synchronously: text extraction, page-aware chunks (about 700 characters,
100 overlap), embeddings and ChromaDB upsert. Vectors carry `organization_id`, so retrieval is
always filtered by tenant. Documents are untrusted data: instruction-like lines are removed
before the prompt, the prompt marks sources as data, and every citation quote and number is
validated against the retrieved text. A failed check returns the fixed refusal
"Insufficient supporting information found in the available procurement documents."

Retrieval uses dense ChromaDB similarity plus a lexical candidate list (hybrid rank fusion)
and an optional deterministic lexical reranker. Context is capped by `RAG_MAX_CONTEXT_CHARS`
and answers use `num_ctx` 4096 and at most 400 new tokens, which keeps CPU and RAM use low.

The RAG evaluation report is in [`documentation/rag-evaluation.md`](documentation/rag-evaluation.md).
It shows the automated metrics and one real local Ollama run, and it states the limits.
RAG tests use a deterministic test embedder and a stand-in answer model, so they never call
Ollama or download model files:

```bash
.venv/Scripts/python.exe -m pytest tests/test_rag_module.py tests/test_knowledge_api.py tests/test_rag_evaluation.py
```

### 9. Agentic investigations

Create an investigation from a risk alert, run it, inspect evidence and review the
recommendation:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/investigations \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"alert_id":"ALERT_UUID"}'

curl -X POST http://127.0.0.1:8000/api/v1/investigations/INVESTIGATION_UUID/run \
  -H "Authorization: Bearer $TOKEN"

curl http://127.0.0.1:8000/api/v1/investigations/INVESTIGATION_UUID/evidence \
  -H "Authorization: Bearer $TOKEN"
```

The workflow is a fixed LangGraph with these steps: supervisor, invoice analysis, vendor
analysis, purchase order matching, procurement document retrieval, evidence aggregation,
synthesis, recommendation, report generation, human review gate and audit logging. The graph
has no cycles. A step limit and LangGraph recursion limit stop runaway execution.

Agents can call only six read-only tools: `get_invoice_details`, `get_vendor_history`,
`compare_purchase_order`, `detect_duplicate_invoice`, `get_risk_analysis` and
`search_procurement_documents`. No tool writes, deletes, pays, approves or changes a bank
account. The run always stops at `awaiting_review`. A human must approve or reject; approval
closes the investigation and approves the draft report, but never executes a payment.

Run state is saved in `investigation_runs.state` after every step. Each step and every tool
call is stored in `investigation_steps`. Findings become `evidence` rows with source references
(invoice, vendor, purchase order, alert, ML model or knowledge document page). Structured
model output is validated with Pydantic. Invalid output, model timeouts and model outages use a
deterministic grounded fallback and add a warning. Audit events record the run start, finish and
human decision.

See [`documentation/agentic-investigation.md`](documentation/agentic-investigation.md).

### 10. Frontend

```bash
cd frontend
npm install
cp .env.example .env       # optional; defaults to /api/v1 through the Vite proxy
npm run dev                # http://127.0.0.1:5173
```

Start the backend on port 8000 first. The Vite development server proxies `/api` to
`http://127.0.0.1:8000`. For a production build, set `VITE_API_URL` to the public API URL and
run `npm run build`. The built app is in `frontend/dist`.

The frontend has 16 pages: login, dashboard, invoices, invoice details, vendors, vendor
details, purchase orders, risk alerts, investigation workspace, knowledge base, AI assistant,
reports, approvals, audit logs, user management and settings. It uses no mock statistics.
Dashboard totals, charts, lists and details come from the backend. Read-only roles see no write
controls, and admin-only pages are hidden and guarded.

See [`documentation/frontend.md`](documentation/frontend.md).

## Production deployment (Docker Compose)

```bash
cp .env.example .env          # set POSTGRES_PASSWORD and JWT_SECRET_KEY
# generate a secret:
python -c "import secrets; print(secrets.token_urlsafe(64))"
docker compose up -d --build
docker compose ps
```

Open http://localhost:8080. The stack runs PostgreSQL 17, Redis 7, the API and an nginx-served
frontend. The API applies migrations at startup and has a readiness health check; the web
container waits for the API to be healthy. TLS, backups, upgrades, scaling and secret handling
are in [`documentation/deployment.md`](documentation/deployment.md).

The Docker artifacts were reviewed but **not built** during Phase 8, because Docker is not
installed on the development machine. The API and frontend were verified outside containers.

## Documentation

| Document | Contents |
|---|---|
| [`architecture.md`](documentation/architecture.md) | Components, request pipeline, invoice, ML, RAG and agent flows, tenancy, failure behaviour |
| [`database-schema.md`](documentation/database-schema.md) | Tables, columns, relationships, indexes, backups |
| [`api.md`](documentation/api.md) | Auth, error envelope, pagination, rate limits, permissions, examples |
| [`installation.md`](documentation/installation.md) | Windows development guide, Linux/macOS notes, troubleshooting |
| [`deployment.md`](documentation/deployment.md) | Compose stack, TLS, backups, upgrades, scaling, monitoring |
| [`security.md`](documentation/security.md) | Implemented controls, tests that cover them, known limits |
| [`demo-scenarios.md`](documentation/demo-scenarios.md) | Five end-to-end demo scripts |
| [`screenshots.md`](documentation/screenshots.md) | Real browser captures of login, dashboard, invoices, alerts, investigations, reports, vendors and knowledge base |
| [`frontend.md`](documentation/frontend.md) | Frontend structure, roles and UI behaviour |
| [`ml-evaluation.md`](documentation/ml-evaluation.md) | Model metrics and evaluation method |
| [`rag-evaluation.md`](documentation/rag-evaluation.md) | Retrieval and grounding metrics |
| [`agentic-investigation.md`](documentation/agentic-investigation.md) | Agent workflow, tools, approval gate |

## Performance

Measured with `backend/scripts/benchmark_performance.py` on the development machine
(Windows, CPU only, demo model `artifacts/procurement_risk/v1`):

| Measurement | Result |
|---|---|
| Cold model load | 5.0 s |
| Process memory after load | 174 MB RSS (176 MB peak) |
| Score 1 invoice | 277 ms median |
| Score 100 invoices | 362 ms median (3.6 ms per invoice) |
| Score 1000 invoices | 1.35 s median (1.35 ms per invoice) |

The first score includes one-time scikit-learn warm-up. Models load lazily on first use and
are cached per process. API list endpoints cap `limit` at 100 and return `total`, `limit` and
`offset`. Hot query paths have composite indexes (migration 0006).

Run the benchmark yourself:

```bash
cd backend
.venv/Scripts/python.exe scripts/benchmark_performance.py
# optional API timings, with a running server:
.venv/Scripts/python.exe scripts/benchmark_performance.py --api http://127.0.0.1:8000 --token <jwt>
```

## API (v1, prefix `/api/v1`)

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/health/live` | public | Liveness |
| GET | `/health/ready` | public | Checks PostgreSQL; 503 when down |
| POST | `/auth/register` | public | Creates organization + first admin; returns token |
| POST | `/auth/login` | public | Returns JWT access token |
| GET | `/auth/me` | authenticated | Current user and organization |
| GET | `/organizations/current` | `organization:read` | All roles |
| PATCH | `/organizations/current` | `organization:update` | Admin only |
| GET | `/users` | `users:read` | All roles; own organization only |
| GET | `/users/{id}` | `users:read` | Own organization only; 404 otherwise |
| POST | `/users` | `users:create` | Admin only |
| PATCH | `/users/{id}` | `users:update` | Admin only; self lockout blocked |
| DELETE | `/users/{id}` | `users:deactivate` | Admin only; deactivates the user |
| GET | `/audit-logs` | `audit:read` | Admin and auditor |
| GET/POST | `/vendors` | `vendors:read` / `vendors:write` | Vendor master, profile change history |
| GET/PATCH | `/vendors/{id}` | `vendors:read` / `vendors:write` | Bank account is masked in responses |
| GET/POST | `/purchase-orders` | `purchase_orders:read` / `purchase_orders:write` | Header, line items, totals |
| GET/PATCH | `/purchase-orders/{id}` | same | Status transitions are validated |
| POST/PATCH/DELETE | `/purchase-orders/{id}/items[/{item_id}]` | `purchase_orders:write` | Line items; totals recomputed |
| POST | `/invoices/upload` | `invoices:write` | Multipart PDF/PNG/JPG; 202 and background processing |
| GET | `/invoices` | `invoices:read` | Search, filters, pagination |
| GET | `/invoices/{id}` | `invoices:read` | Extracted data, items, alerts, match summary |
| POST | `/invoices/{id}/evaluate` | `invoices:write` | Re-run matching and deterministic rules |
| GET | `/documents[/{id}]` | `documents:read` | Uploaded documents and processing status |
| GET | `/documents/{id}/file` | `documents:read` | Original document for in-app viewing |
| GET/PATCH | `/risk/rules[/{rule_id}]` | `alerts:read` / `alerts:write` | 16 configurable rules |
| GET/PATCH | `/risk/alerts[/{id}]` | `alerts:read` / `alerts:write` | Structured alerts and status flow |
| GET | `/ml/models[/{version}]` | `model_runs:read` | Model versions, active version, metrics |
| GET | `/ml/evaluation[/{version}]` | `model_runs:read` | Stored evaluation metrics |
| POST | `/ml/infer/transaction` | `invoices:read` | Score caller-supplied values and vendor history |
| POST | `/ml/infer/invoice/{id}` | `invoices:read` | Score a stored invoice |
| GET | `/ml/vendors/{id}/risk` | `vendors:read` | Aggregate vendor risk analysis |
| POST | `/knowledge/upload` | `documents:write` | Upload, chunk and index a procurement PDF |
| GET | `/knowledge/documents[/{id}]` | `documents:read` | List or read indexed knowledge documents |
| DELETE | `/knowledge/documents/{id}` | `documents:write` | Delete a document, its chunks and vectors |
| POST | `/knowledge/documents/{id}/reindex` | `documents:write` | Re-extract, re-chunk and re-embed a document |
| POST | `/knowledge/query` | `documents:read` | Grounded answer with page citations or a fixed refusal |
| POST | `/investigations` | `investigations:write` | Create an investigation from a risk alert |
| GET | `/investigations` | `investigations:read` | List investigations with latest run status |
| GET | `/investigations/{id}` | `investigations:read` | State, steps, findings, recommendation and report |
| POST | `/investigations/{id}/run` | `investigations:write` | Run the bounded agent workflow |
| GET | `/investigations/{id}/evidence` | `investigations:read` | Saved evidence with source references |
| POST | `/investigations/{id}/review` | `investigations:write` | Human approve or reject gate |
| GET | `/reports[/{id}]` | `reports:read` | Investigation reports and full content |
| GET | `/dashboard/summary` | authenticated | Live spend, alert, vendor and discrepancy aggregates |

### Roles

| Role | Summary |
|---|---|
| `admin` | All permissions. Manages users and organization settings. |
| `procurement_manager` | Read users and organization; read and write procurement data (vendors, POs, invoices, alerts, models). No user or organization administration, no audit logs. |
| `auditor` | Read-only: users, organization, audit logs and future procurement data. |

### Errors

Every error uses one envelope:

```json
{"error": {"code": "not_found", "message": "User not found.", "request_id": "..."}}
```

### Security notes

- Passwords are hashed with Argon2id. Plain values are never stored or returned.
- Access tokens are JWTs (HS256 by default) with `exp`, `iat`, `jti`, `sub`, `org`.
- Authorization uses the user role stored in the database, not the role claim in the token.
- A token is rejected when its organization claim does not match the user's current organization.
- Deactivated users and their existing tokens are rejected immediately.
- Every tenant-scoped query filters by the authenticated user's `organization_id`.

## Database schema (24 tables)

`organizations`, `users`, `vendors`, `purchase_orders`, `purchase_order_items`, `invoices`,
`invoice_items`, `transactions`, `risk_alerts`, `investigations`, `investigation_runs`,
`investigation_steps`, `evidence`, `documents`, `document_chunks`, `approvals`, `reports`,
`audit_logs`, `model_runs`, `risk_rules`, `vendor_profile_changes`, `ml_model_versions`,
`knowledge_documents`, `knowledge_chunks`.

All tables use UUID primary keys. All tenant tables carry an indexed `organization_id`
foreign key (ON DELETE CASCADE). `organizations`, line-item tables and `ml_model_versions`
are not tenant scoped. Enumerations are stored as VARCHAR with CHECK constraints. JSONB is
used for metadata, parameters and metrics.

## Environment variables (beyond Phase 1)

| Variable | Purpose |
|---|---|
| `STORAGE_DIR` | Local invoice file storage (default `storage`) |
| `MAX_UPLOAD_SIZE_MB`, `MAX_PDF_PAGES` | Upload limits |
| `TESSERACT_CMD` | Path to `tesseract.exe` when it is not on PATH |
| `OCR_DPI`, `OCR_MIN_TEXT_CHARS` | OCR rendering and text-layer threshold |
| `LLM_ENABLED`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Optional local LLM for ambiguous fields |
| `RAG_ENABLED`, `CHROMA_DIR`, `RAG_COLLECTION` | Knowledge assistant switch and persistent ChromaDB location |
| `EMBEDDING_MODEL`, `EMBEDDING_DEVICE`, `EMBEDDING_BATCH_SIZE` | Sentence Transformers model and CPU settings |
| `RAG_CHUNK_SIZE`, `RAG_CHUNK_OVERLAP` | Page-aware chunking (default 700 / 100) |
| `RAG_TOP_K`, `RAG_CANDIDATE_K`, `RAG_MIN_RELEVANCE`, `RAG_HYBRID_ALPHA` | Retrieval depth and cutoffs |
| `RAG_RERANK_ENABLED`, `RAG_MAX_EXCERPT_CHARS`, `RAG_MAX_CONTEXT_CHARS` | Optional reranking and prompt budget |
| `RAG_ANSWER_TIMEOUT_SECONDS`, `RAG_ANSWER_NUM_PREDICT`, `RAG_ANSWER_NUM_CTX` | Ollama answer limits |
| `AGENT_LLM_ENABLED`, `AGENT_LLM_TIMEOUT_SECONDS` | Investigation model switch and hard timeout |
| `AGENT_MAX_STEPS`, `AGENT_MAX_FINDINGS`, `AGENT_RETRIEVAL_TOP_K` | Workflow bounds and finding cap |
| `VITE_API_URL` | Frontend API base URL (default `/api/v1`) |
| `MAX_REQUEST_SIZE_MB` | Whole-request body cap (default 25) |
| `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW` | SQLAlchemy connection pool |
| `RATE_LIMIT_ENABLED`, `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS` | General request limit |
| `RATE_LIMIT_AUTH_REQUESTS`, `RATE_LIMIT_AUTH_WINDOW_SECONDS` | Login and registration limit |
| `RATE_LIMIT_REDIS_URL` | Shared limiter counters; empty means in-process |
| `LLM_MAX_CONCURRENCY` | Maximum concurrent local LLM calls (default 2) |
| `LOG_JSON`, `LOG_LEVEL` | Structured logging (JSON is required in production) |

## Production-readiness checklist (Phase 8)

Verified on 2026-12-28 on Windows with PostgreSQL 18. Commands: full pytest suite
(`TEST_DATABASE_URL=... pytest -q`), `npm run build`, a live API and Vite instance, and
headless Chrome captures. **200 backend tests pass. The frontend builds. No test failed.**
Docker was not available, so container verification is the one major incomplete item.

### Completed and verified

| Area | Item | Evidence |
|---|---|---|
| Backend | All unit and integration tests | 200 tests pass, including API, upload, ML, RAG and agent suites |
| Backend | Authentication and authorization | `test_auth.py`, `test_rbac.py`; anonymous 401 and role 403 checks |
| Backend | Tenant isolation | `test_tenant_isolation.py` plus scoped knowledge, investigation and document-file tests |
| Backend | Invoice extraction | Digital PDF, scanned PDF with OCR and image tests |
| Backend | Matching and risk rules | 16 rules, matching outcomes, idempotent alert fingerprints |
| Backend | ML inference | Model registry, scoring, failure states, latency and memory benchmark |
| Backend | RAG grounding and citations | Citation validation, refusal on missing evidence, tenant filtering |
| Backend | Agent workflows | Run, fallback on invalid LLM output and timeout, human review gate |
| Backend | Report generation | Report created by a run, approved after a human decision (live API check) |
| Backend | Failure and timeout handling | OCR, LLM and ML failure tests; readiness returns 503 when the database check fails (test) |
| Frontend | All 16 pages | Full live pass in Phase 7; six main pages re-captured now against live data |
| Frontend | API error handling | Typed error envelope, loading, empty and retry states; tests cover the envelope and status codes |
| Frontend | Authentication | Login page renders; token session verified through the live API; 401 redirect logic covered in Phase 7 |
| Frontend | Role-based UI | Admin nav and actions visible; auditor restrictions verified in Phase 7 and by backend RBAC tests |
| Frontend | File uploads | Live upload through the real API and validation tests; upload form verified in Phase 7 |
| Frontend | Approval workflow | Live approve: investigation closed, report approved, `investigation.approved` audit event |
| Frontend | Responsive behaviour | 390 px viewport measured at 375 px document width: no horizontal overflow |
| Security | Secure file uploads and file types | Extension, magic bytes, MIME, PDF structure, page and size limits, SHA-256 deduplication |
| Security | Path traversal prevention | Sanitized names, UUID storage keys and resolved-path containment, with tests |
| Security | Secrets protection | No default JWT secret, git-ignored env files, Docker contexts exclude `.env`, masked bank accounts |
| Security | Rate limiting | In-process or Redis fixed windows, stricter auth bucket; live check returned 429 on the 11th login |
| Security | CORS | Explicit origin allow-list, preflight tests, wildcard rejected in production |
| Security | SQL injection | ORM and bound parameters only; injection text test returns no rows and leaves tables intact |
| Security | Authorization on sensitive endpoints | `require_permission` on every non-public route; 401/403 tests |
| Security | Organization data isolation | Organization filters on every service query; cross-tenant requests return 404 |
| Security | Document storage protection | Authenticated, organization-scoped download; cross-tenant download returns 404 (test added) |
| Security | Audit of important actions | 31 audit call sites; login, investigation run, approval and tenant visibility tested |
| Security | Agents cannot bypass approval | Read-only tools, acyclic workflow, mandatory human review, no approve tool |
| Performance | Query optimisation and indexes | Composite hot-path indexes in migration 0006; list queries stay bounded |
| Performance | Pagination | `limit` 1-100 and `offset` on all list endpoints; invalid values return 422 (test) |
| Performance | LLM concurrency | Process-wide semaphore (`LLM_MAX_CONCURRENCY`), covered by a threading test |
| Performance | Lazy ML loading | Model bundles load on first use and are cached per process |
| Performance | Inference latency and memory | 277 ms first score, 1.35 ms per invoice at 1000 rows, 174 MB RSS; documented |
| Deployment | Dockerfiles and Compose | `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` with PostgreSQL and Redis |
| Deployment | Health checks | Live and ready endpoints; container and Compose health checks |
| Deployment | Environment examples | Root `.env.example` for Compose and updated `backend/.env.example` |
| Deployment | Production logging | JSON logs with request IDs, verified on the live server |
| Deployment | Windows development guide | `documentation/installation.md`, including the direct `postgres.exe` start |
| Deployment | Deployment instructions | `documentation/deployment.md` with TLS, backups, upgrades, scaling |
| Documentation | Architecture, schema, API, install, deployment, security, demos | All written and linked from this README |
| Documentation | ML and RAG evaluation | Existing reports kept in sync with the code |
| Documentation | Screenshots | Nine real browser captures in `documentation/screenshots/`, shown in the README |

### Incomplete

| Item | Status | Reason |
|---|---|---|
| Docker image build and Compose run | Not verified | Docker is not installed on the development machine. Files are written and reviewed; run `docker compose config` and `docker compose up -d --build` on a Docker host. |
| Durable background job processing | Not implemented | Invoice processing uses FastAPI in-process background tasks. A restart during processing leaves the document in `processing`. Redis is present for rate limits only; no RQ/Celery worker exists. |
| Full browser click-through this pass | Partly re-verified | All 16 pages were tested in Phase 7. This pass re-checked six pages, login, approval and the 390 px layout. Upload, vendor and settings forms were not clicked again because their code did not change. |
| Windows service / production TLS run | Not tested | TLS is documented for a reverse proxy but no public host was available. |

### Failed

None. No automated test failed, and no live check returned an unexpected result. The two
frontend issues found earlier (a hook-order crash on the investigation page and a misleading
AI readiness badge) were fixed and re-verified in Phase 7.

### Critical issues fixed in this phase

1. No rate limiting existed. Added fixed-window limits with a strict auth bucket, Redis
   sharing and a 429 envelope.
2. No security headers existed. Added `nosniff`, frame denial, referrer policy, permissions
   policy, cross-origin policy, CSP and production HSTS.
3. Production could start with unsafe settings. The app now refuses `DEBUG=true`, a
   placeholder JWT secret, wildcard CORS, non-JSON logs or disabled rate limiting.
4. Local LLM calls were unbounded. Added a shared semaphore so concurrent requests cannot
   pile up inside Ollama.
5. Hot dashboard and investigation queries lacked composite indexes. Added migration 0006.
6. Document download isolation was untested. Added a cross-tenant 404 test.
