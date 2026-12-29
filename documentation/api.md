# API

Base path: `/api/v1`. Interactive documentation is generated from the code:

- Swagger UI: `/docs`
- ReDoc: `/redoc`
- OpenAPI JSON: `/openapi.json`

The OpenAPI document is the source of truth for request and response fields. This page
describes conventions and the endpoint groups.

## Authentication

`POST /auth/login` and `POST /auth/register` return an access token:

```json
{"access_token": "...", "token_type": "bearer", "expires_in": 1800, "user": {...}, "organization": {...}}
```

Send it on every other request:

```
Authorization: Bearer <token>
```

Tokens are JWTs with `sub` (user), `org`, `role`, `iat`, `exp` and `jti`. The role and
organization are re-checked against the database on every request. Changing a user's role or
deactivating the user takes effect immediately, even for an existing token.

Token lifetime: `ACCESS_TOKEN_EXPIRE_MINUTES` (default 30). There is no refresh token.

## Errors

Every error has the same shape:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "request_id": "0f6c...",
    "details": [{"field": "email", "message": "value is not a valid email address"}]
  }
}
```

| Status | Common codes |
|---|---|
| 400 | `bad_request`, `invalid_pdf`, `invalid_image`, `file_type_mismatch`, `empty_file` |
| 401 | `not_authenticated`, `invalid_token`, `token_expired`, `account_disabled` |
| 403 | `permission_denied` |
| 404 | `not_found` (also used for cross-tenant resources) |
| 409 | `conflict` (duplicate code, duplicate invoice file, illegal state change) |
| 413 | `file_too_large`, `request_too_large` |
| 415 | `unsupported_file_type` |
| 422 | `validation_error`, `invalid_decision` |
| 429 | `rate_limit_exceeded` (headers: `Retry-After`, `X-RateLimit-*`) |
| 503 | `service_unavailable`, `model_unavailable` |

Validation details never include the submitted secret values.

## Request IDs

Every response carries `X-Request-ID`. Send your own `X-Request-ID` to correlate logs. It is
also included in error bodies.

## Pagination

List endpoints accept `limit` (1-100, default 20) and `offset` (>= 0). Responses are:

```json
{"items": [...], "total": 123, "limit": 20, "offset": 0}
```

Values outside the range return 422.

## Rate limits

- Authentication routes (`/auth/login`, `/auth/register`): `RATE_LIMIT_AUTH_REQUESTS` per
  `RATE_LIMIT_AUTH_WINDOW_SECONDS` (default 10 per 60 s) per client IP.
- Other routes: `RATE_LIMIT_REQUESTS` per `RATE_LIMIT_WINDOW_SECONDS` (default 120 per 60 s).
- Health probes and `OPTIONS` preflight requests are not limited.
- Headers: `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`. A blocked
  request also gets `Retry-After`.

## Endpoint groups

| Group | Prefix | Permissions |
|---|---|---|
| Health | `/health` | Public: `/live`, `/ready` |
| Auth | `/auth` | Public register/login; bearer for `/me` |
| Organizations | `/organizations/current` | `organization:read`, `organization:update` |
| Users | `/users` | `users:read`, `users:create`, `users:update`, `users:deactivate` |
| Audit logs | `/audit-logs` | `audit:read` |
| Vendors | `/vendors` | `vendors:read`, `vendors:write` |
| Purchase orders | `/purchase-orders` | `purchase_orders:read`, `purchase_orders:write` |
| Invoices | `/invoices` | `invoices:read`, `invoices:write` |
| Documents | `/documents` | `documents:read` |
| Risk | `/risk/rules`, `/risk/alerts` | `alerts:read`, `alerts:write` |
| Machine learning | `/ml` | `model_runs:read`, `model_runs:write`, `invoices:read`, `vendors:read` |
| Knowledge | `/knowledge` | `documents:read`, `documents:write` |
| Investigations | `/investigations` | `investigations:read`, `investigations:write` |
| Reports | `/reports` | `reports:read` |
| Dashboard | `/dashboard` | Authenticated; live aggregates |

The full path and permission table is in [`README.md`](../README.md#api-v1-prefix-apiv1).

## Roles and permissions

| Permission | admin | procurement_manager | auditor |
|---|---|---|---|
| Read organization, users, vendors, POs, invoices, alerts, investigations, documents, reports, models | yes | yes | yes |
| Write vendors, POs, invoices, alerts, investigations, documents, model runs | yes | yes | no |
| Approve investigations and reports | yes | yes | no |
| Read audit logs | yes | no | yes |
| Manage users and organization settings | yes | no | no |

Denied actions return 403. A hidden page in the frontend is not security: the API enforces
every permission independently.

## Examples

Register an organization and admin:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"organization_name":"Aurora Procurement","full_name":"Ava Admin","email":"ava@example.com","password":"Str0ngPassw0rd!"}'
```

Log in and store the token:

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"ava@example.com","password":"Str0ngPassw0rd!"}' | python -c "import json,sys;print(json.load(sys.stdin)['access_token'])")
```

Upload an invoice:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/invoices/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@invoice.pdf"
```

The response is `202 Accepted` with a document in `processing`. Poll
`GET /api/v1/documents/{id}` until the status is `processed` or `failed`, then read
`GET /api/v1/invoices/{id}`.

## Health checks

```bash
curl -s http://127.0.0.1:8000/api/v1/health/live
# {"status":"ok"}

curl -s http://127.0.0.1:8000/api/v1/health/ready
# {"status":"ok","checks":{"database":"ok"},"version":"0.1.0","environment":"production"}
```

`/health/ready` returns 503 when PostgreSQL is unreachable.
