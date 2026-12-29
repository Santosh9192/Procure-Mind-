# Security

This document lists the controls in the code, the tests that cover them, and the known
limits. A control is listed as tested only when an automated test exercises it.

## Authentication

- Passwords are hashed with Argon2id (`time_cost=3`, `memory_cost=64 MB`, parallelism 2).
  Plain passwords are never stored or logged (`app/core/security.py`).
- Login uses a constant-time dummy verification for unknown accounts to reduce user
  enumeration by timing (`verify_dummy_password`).
- Access tokens are JWTs signed with HS256 (configurable to HS384/HS512) using
  `JWT_SECRET_KEY` (minimum 32 characters, no default value).
- Tokens include `sub`, `org`, `role`, `iat`, `exp` and `jti`. The decoder requires `exp`,
  `iat`, `sub`, `type` and `org`.
- Every protected request loads the user and organization from the database. A deactivated
  user, a deactivated organization, or an organization claim that does not match the user is
  rejected with 401.
- The role used for authorization comes from the database row. A forged `role` claim has no
  effect.
- No refresh tokens. Sessions end when the access token expires
  (`ACCESS_TOKEN_EXPIRE_MINUTES`, default 30).

Tests: `tests/test_auth.py`, `tests/test_rbac.py`, `tests/test_tenant_isolation.py`.

## Authorization

- `require_permission(*permissions)` is applied on every sensitive route. All permissions must
  be held.
- Denied actions return 403 `permission_denied`. Unauthenticated requests return 401
  `not_authenticated`.
- Role matrix: admin (all), procurement_manager (read all except audit logs; write procurement
  data and approve investigations/reports), auditor (read only, including audit logs).
- User management is admin only. A user cannot change their own role or deactivate themselves.
- Investigation approval (`POST /investigations/{id}/review`) requires `investigations:write`;
  an auditor cannot approve. The agent workflow cannot call this endpoint.
- Tests assert 401 for anonymous access, 403 for missing permissions, and 404 for foreign
  tenant resources.

Tests: `tests/test_rbac.py`, `tests/test_tenant_isolation.py`,
`tests/test_investigation_api.py`.

## Tenant isolation

- All tenant tables carry `organization_id`. Services always filter by the authenticated
  organization. Repository queries are tenant-scoped.
- Cross-organization identifiers return 404, not 403, so the API does not reveal whether a
  record exists in another tenant.
- Storage paths are built from server-side UUIDs:
  `orgs/<org_id>/documents/<document_id>/original.<ext>`. The client file name is used only
  for display and is sanitized.
- Knowledge vectors carry `organization_id` metadata and all retrieval filters by it.

Tests: `tests/test_tenant_isolation.py`, `tests/test_knowledge_api.py`,
`tests/test_investigation_api.py`, `tests/test_file_validation.py`.

## File uploads

- Allowed types: PDF, PNG, JPG/JPEG. The extension must be allowed.
- The content is checked by magic bytes (`%PDF`, PNG signature, JPEG SOI). The extension must
  match the content.
- The declared MIME type must match the detected type (generic `application/octet-stream` and
  empty values are accepted).
- PDFs must end with `%%EOF`, open in PyMuPDF, must not be encrypted, must have at least one
  page and must not exceed `MAX_PDF_PAGES` (default 30).
- Images must decode, match the extension format and stay below 40 megapixels.
- Size limit: `MAX_UPLOAD_SIZE_MB` (default 10 MB). The whole request body is capped by
  `MAX_REQUEST_SIZE_MB` (default 25 MB) before it is read.
- Invoice uploads are deduplicated by SHA-256 per organization (409 on a repeat).
- Uploading the same knowledge document twice is rejected.
- The stored file name is never taken from the client. Display names are reduced to the base
  name and limited to a safe character set (`sanitize_filename`).
- Document download (`GET /documents/{id}/file`) requires `documents:read` and resolves the
  document inside the caller's organization. The response is `inline` with a sanitized
  filename, `nosniff` and a private cache directive.
- Path traversal is blocked twice: sanitized names at upload and a resolved-path containment
  check in `LocalFileStorage._resolve`.

Tests: `tests/test_file_validation.py`, `tests/test_invoice_upload.py`,
`tests/test_security.py::test_upload_filename_cannot_escape_storage`.

## SQL injection

- All database access uses SQLAlchemy Core/ORM with bound parameters. No user input is
  concatenated into SQL.
- The only raw SQL is `SELECT 1` for health checks and the scratch-database setup in the
  migration test.
- Search and filter values are passed as parameters; injection text is treated as data.

Test: `tests/test_security.py::test_sql_injection_text_is_treated_as_data`.

## Rate limiting and abuse control

- Fixed-window limits per client IP. Authentication routes default to 10 requests per 60 s;
  other routes to 120 per 60 s.
- The limiter skips `OPTIONS`, health probes and API docs.
- Counters are in process memory by default. With `RATE_LIMIT_REDIS_URL` set they are stored
  in Redis (atomic INCR + TTL), so all workers share one limit.
- If Redis is down, the limiter logs a warning and requests continue. This is a deliberate
  availability trade-off.
- 429 responses include `Retry-After` and `X-RateLimit-*` headers.
- Note: limits are per IP. Behind a proxy, make sure the proxy sets `X-Forwarded-For` and
  uvicorn runs with `--proxy-headers` (the container command does).

Tests: `tests/test_security.py`.

## CORS and security headers

- CORS allows only the origins in `CORS_ORIGINS`; credentials are allowed; methods and headers
  are limited to those the app uses; `X-Request-ID` is exposed.
- Production configuration rejects `*` in `CORS_ORIGINS`.
- Every API response gets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cross-Origin-Resource-Policy` and a
  strict `Content-Security-Policy` (`default-src 'none'; frame-ancestors 'none'`). HSTS is set
  in production. API docs get the other headers but not the strict CSP, because Swagger UI
  loads CDN assets.

Tests: `tests/test_security.py`.

## Secrets

- Configuration comes from environment variables or `backend/.env`. Environment variables
  take priority.
- `.env` is git-ignored. Both Docker build contexts exclude `.env` and `.env.*`.
- `JWT_SECRET_KEY` has no usable default: the app refuses to start without a value of at
  least 32 characters.
- In production the app refuses to start with `DEBUG=true`, a placeholder-like JWT secret, a
  wildcard CORS origin, `LOG_JSON=false` or `RATE_LIMIT_ENABLED=false`
  (`Settings.production_problems`).
- Logs contain request metadata, not passwords, tokens, file contents or full bank accounts.
  Vendor responses mask bank accounts (`****1234`).
- Error responses never echo submitted credentials.

Tests: `tests/test_security.py::test_production_config_rejects_unsafe_values`.

## Request size and error handling

- Bodies with a `Content-Length` over `MAX_REQUEST_SIZE_MB` are rejected with 413 before
  reading. Streaming uploads without a length are still bounded by the per-file limit.
- One error envelope for application errors, validation errors, HTTP errors, integrity errors
  and unexpected exceptions. 5xx responses do not expose stack traces.
- Request IDs are attached to every response and to error bodies.

Test: `tests/test_security.py::test_oversized_request_is_rejected_before_reading`.

## Audit logging

- 31 call sites write audit events across authentication, users, organization settings,
  vendors, purchase orders, invoices, documents, alerts, rule changes, knowledge documents,
  investigations, approval decisions and reports.
- Each event stores actor, organization, action, entity, description, metadata, IP address,
  user agent and request ID.
- Audit logs are append-only through the API: there is no update or delete endpoint.
- Only admins and auditors can read them, and only for their own organization.

Tests: `tests/test_auth.py`, `tests/test_tenant_isolation.py` (audit visibility),
`tests/test_investigation_api.py` (run and decision events).

## AI and agent safety

- Agents use six read-only tools. No tool writes, pays, approves, deletes or changes a bank
  account.
- The workflow is a fixed, acyclic graph with a step limit and a LangGraph recursion limit.
- Outputs are validated with Pydantic. Invalid output, timeouts and outages fall back to a
  deterministic grounded result with a warning.
- Every run stops at `awaiting_review`. A human with `investigations:write` must approve or
  reject. Approval changes status and report state only; it never executes a payment.
- RAG answers must cite retrieved text. Quotes and numbers are validated against the sources;
  otherwise the fixed refusal is returned.
- Prompt injection from documents is reduced by removing instruction-like lines, marking
  sources as data and validating output. This is mitigation, not a guarantee.
- LLM calls have hard timeouts and a process-wide concurrency limit (`LLM_MAX_CONCURRENCY`).

Tests: `tests/test_investigation_api.py` (including invalid LLM output and timeout),
`tests/test_rag_module.py`, `tests/test_knowledge_api.py`.

## Known limits

- No refresh-token rotation and no token denylist. Logout is client-side; rotate
  `JWT_SECRET_KEY` to invalidate all tokens.
- The frontend stores the token in browser storage. A strict Content-Security-Policy on the
  frontend would reduce XSS impact further; the nginx config sets basic headers but no
  nonce-based CSP.
- Rate limiting is per IP, so many users behind one NAT share a limit. Adjust the values for
  your network.
- Malware scanning of uploads is not implemented. Files are type-checked and stored, never
  executed.
- Encryption at rest is the database and volume layer's responsibility. TLS termination is at
  the reverse proxy.
- In-process background jobs are not durable (see `architecture.md`).
