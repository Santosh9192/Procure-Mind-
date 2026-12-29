# Frontend

Phase 7 adds a React, TypeScript and Vite interface for ProcureMind. It uses the live API for
every number, list and detail. There are no mock statistics.

## Stack

- React 19 and TypeScript
- Vite
- Tailwind CSS 3
- React Router 7
- TanStack Query 5
- Axios
- Zustand
- Recharts
- React Hook Form and Zod

## Setup

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

The development server runs on http://127.0.0.1:5173 and proxies `/api` to
http://127.0.0.1:8000. Start the backend first.

Production:

```bash
npm run build
npm run preview
```

Set `VITE_API_URL` to the public API prefix. The build output is `frontend/dist`.

## Structure

```
src/
  App.tsx                 Routes, query client and role guards
  lib/api.ts              Axios client, auth header and 401 handling
  lib/endpoints.ts        Typed functions for every backend endpoint
  lib/types.ts            API response types
  lib/utils.ts            Money, date, status and error formatting
  lib/permissions.ts      Client role helpers and knowledge categories
  store/auth.ts           Persisted token, user and organization
  store/ui.ts             Sidebar and toast state
  components/icons.tsx    Inline SVG icon set
  components/ui.tsx       Buttons, cards, badges, fields, modal, drawer, tables, states
  components/layout/      App shell, sidebar, top bar and route guards
  components/ReportContent.tsx
  pages/                  Sixteen route pages
```

## Authentication and roles

Login calls `POST /auth/login` (or `POST /auth/register` for a new organization) and stores
the token, user and organization with Zustand persistence. Axios adds the bearer token to every
request. A 401 clears the stored session and returns to `/login`.

- Admin: all pages, user management, organization rename.
- Procurement manager: procurement writes, investigation runs and human review.
- Auditor: read-only pages plus audit logs.

Navigation hides unavailable pages. `RoleRoute` blocks direct URL access. The backend still
enforces every permission, so client-side hiding is only a convenience.

## Data and states

Every query page has:

- a loading skeleton
- an inline error with a retry action
- an empty state that explains the next step
- a success path with toast feedback for mutations

Forms use React Hook Form with Zod. Errors appear under each field. Uploads validate type and
size before sending, then poll document processing until the invoice is ready.

## Dashboard

`GET /dashboard/summary` returns organization-scoped aggregates:

- invoice count, total spend and last 30 days
- open alerts and vendor counts
- top vendors by spend
- six-month spending trend
- six-month purchase order discrepancy trend
- risk category and severity distribution
- recent investigations with the latest risk level

Recharts renders the trend, discrepancy and distribution charts. The data is always from the
backend, so an empty organization shows empty states rather than sample numbers.

## Investigation workspace

The workspace lists investigations, runs the workflow and shows detail for the selected record:

- agent timeline with status, duration, summaries and expandable tool calls
- findings with severity, confidence and clickable source references
- evidence tab with saved locator sources
- synthesis and recommendation with the human approval notice
- draft report rendered from the generated Markdown
- approve or reject dialog with a review note

The run button is disabled for auditors. A run in progress shows elapsed time and keeps polling
until it reaches `awaiting_review` or fails.

## AI assistant

The assistant sends questions to `POST /knowledge/query`. It displays the fixed refusal state,
confidence, model and citations with document title, page, excerpt and relevance. Conversation
history is stored in the browser only. A category filter limits retrieval.

## Verification

`npm run build` completes TypeScript checks and the Vite production build. The login page was
rendered in headless Chrome at 1440 by 900 for a visual check. Authenticated pages were not
visually checked because the local PostgreSQL cluster was unstable during this session; the
frontend API calls were checked by reading the backend contracts.
