# ProcureMind frontend

React, TypeScript and Vite interface for ProcureMind.

## Run locally

```bash
npm install
npm run dev
```

Open http://127.0.0.1:5173. Start the FastAPI backend on port 8000 first. Vite proxies
`/api` to `http://127.0.0.1:8000`, so no CORS setup is needed.

To build:

```bash
npm run build
npm run preview
```

Set `VITE_API_URL` for a deployed API. The default is `/api/v1`.

## Pages

| Route | Page | Notes |
|---|---|---|
| `/login` | Login | Sign in or register a new organization |
| `/` | Dashboard | Live counters, spend trend, PO discrepancies, risk mix, top vendors, recent investigations |
| `/invoices` | Invoices | Search, filters, upload and processing states |
| `/invoices/:id` | Invoice details | Original PDF, extracted fields, PO comparison, ML findings, alerts |
| `/vendors` | Vendors | Vendor master, status, risk score |
| `/vendors/:id` | Vendor details | Profile, ML risk drivers, recent invoices, change history |
| `/purchase-orders` | Purchase orders | List, create with line items, detail drawer |
| `/risk-alerts` | Risk alerts | Filters, evidence, status flow, start investigation, rule overview |
| `/investigations` | Investigation workspace | Agent timeline, tool calls, findings, evidence, report, human review |
| `/knowledge` | Knowledge base | Upload, index, reindex and delete procurement PDFs |
| `/assistant` | AI assistant | Grounded Q&A with page citations and local conversation history |
| `/reports` | Reports | List and read grounded investigation reports |
| `/approvals` | Approvals | Queue of investigations waiting for a human decision |
| `/audit-logs` | Audit logs | Action filter and event details |
| `/users` | User management | Admin only; create and edit users |
| `/settings` | Settings | Organization profile and account details |

## Roles

- `admin`: all pages and actions.
- `procurement_manager`: read and write procurement data, run investigations, approve or
  reject recommendations. No user management or organization rename.
- `auditor`: read-only. No uploads, status changes, agent runs, approvals or user management.
  Audit logs are available to auditors.

Navigation hides pages a role cannot use. Route guards and backend permissions enforce the
same rules again.

## Design

- Navy and white enterprise interface with a fixed desktop sidebar and mobile drawer.
- Reusable design system in `src/components/ui.tsx`.
- Inline SVG icon set, so the app has no icon dependency.
- Recharts for spend, discrepancy and risk charts.
- Loading skeletons, empty states, inline errors, retry buttons and toast feedback on every
  data page.
- Forms use React Hook Form and Zod with accessible labels and inline errors.
- Keyboard focus styles, semantic tables, `aria` labels and reduced reliance on colour alone.

All displayed values come from the API. There are no static mock statistics.

## Container build

The image builds the app with Node 22 and serves `dist` with nginx. `/api/` is proxied to the
`backend` service on the Compose network, and unknown paths fall back to `index.html` for the
SPA routes.

```bash
docker build -t procuremind-web .
```

For the full stack, use `docker compose up -d --build` from the repository root; see
[`../documentation/deployment.md`](../documentation/deployment.md).

When you host the app at a sub-path, set `VITE_API_URL` to the full API prefix before the
build and adjust the nginx `location /api/` rule.
