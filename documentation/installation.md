# Installation guide

Two supported setups:

1. **Local development on Windows** (this guide, with notes for Linux and macOS).
2. **Containers** with Docker Compose (see [`deployment.md`](deployment.md)).

## Prerequisites

| Tool | Version | Needed for |
|---|---|---|
| Python | 3.12 or 3.13 | Backend |
| PostgreSQL | 15+ (tested on 18) | Database |
| Node.js | 20+ with npm | Frontend |
| Tesseract OCR | any recent | Scanned invoices and image uploads (optional) |
| Ollama + `qwen3:4b` | recent | Local AI answers and investigations (optional) |
| Git Bash | any | Commands in this guide on Windows |

Estimated disk use: about 1.5 GB with Python packages and Node modules. The first knowledge
upload downloads a sentence-transformer model of about 90 MB.

## Windows development

Run the commands from the repository root in Git Bash unless a step says otherwise. Use
forward slashes in paths.

### 1. Python environment

```bash
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install --upgrade pip
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
```

### 2. PostgreSQL

**Option A - existing server.** Create the databases:

```sql
CREATE USER procuremind WITH PASSWORD 'change-me';
CREATE DATABASE procuremind OWNER procuremind;
CREATE DATABASE procuremind_test OWNER procuremind;
```

**Option B - project-local cluster.** This needs no administrator rights. Adjust the
PostgreSQL path to your installation.

```bash
PGBIN="/c/Program Files/PostgreSQL/18/bin"
"$PGBIN/initdb.exe" -D .pgdata -U postgres -E UTF8 --auth=trust --locale=C
```

Start the server directly in a separate terminal. On some Windows machines `pg_ctl start`
waits forever in Git Bash; starting `postgres.exe` directly avoids that.

```bash
"$PGBIN/postgres.exe" -D .pgdata -p 5544 -c listen_addresses=127.0.0.1
```

Then create the databases in a second terminal:

```bash
"$PGBIN/createdb.exe" -h 127.0.0.1 -p 5544 -U postgres procuremind
"$PGBIN/createdb.exe" -h 127.0.0.1 -p 5544 -U postgres procuremind_test
```

Note: the trust authentication in Option B is for local development only.

### 3. Backend configuration

```bash
cd backend
cp .env.example .env
```

Edit `.env` and set at least:

```ini
DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5544/procuremind
TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5544/procuremind_test
JWT_SECRET_KEY=<random value>
LLM_ENABLED=false
AGENT_LLM_ENABLED=false
RAG_ENABLED=false
```

Generate the secret:

```bash
.venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(64))"
```

Keep `LLM_ENABLED`, `AGENT_LLM_ENABLED` and `RAG_ENABLED` false unless Ollama runs and the
model is pulled. Without them every other feature still works.

### 4. Migrations

```bash
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe -m alembic current
```

### 5. Run the API

```bash
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Check:

```bash
curl -s http://127.0.0.1:8000/api/v1/health/ready
```

Open http://127.0.0.1:8000/docs for Swagger UI.

### 6. Run the frontend

In a new terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173 and register the first organization and admin user. The first
account becomes the admin of a new organization.

The Vite dev server proxies `/api` to `http://127.0.0.1:8000`. Do not change the proxy target
unless you also change the backend port.

### 7. Optional: train the ML model

```bash
cd backend
.venv/Scripts/python.exe scripts/train_ml_models.py
.venv/Scripts/python.exe scripts/evaluate_ml_models.py
```

Until a model is trained, ML endpoints return 404 `model_not_found` and the UI shows an
unavailable state. Everything else works.

### 8. Optional: Ollama

```bash
ollama pull qwen3:4b
ollama serve
```

Then set `LLM_ENABLED=true`, `RAG_ENABLED=true` and `AGENT_LLM_ENABLED=true` in
`backend/.env`, and restart the API.

### 9. Optional: Tesseract

Install Tesseract for Windows and either add it to `PATH` or set:

```ini
TESSERACT_CMD=C:/Program Files/Tesseract-OCR/tesseract.exe
```

Digital (text) PDFs work without Tesseract. Scans and images need it.

### 10. Run tests

```bash
cd backend
TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5544/procuremind_test \
  .venv/Scripts/python.exe -m pytest -q
```

The suite creates and drops its own schema. The migration test also creates and drops the
scratch database `procuremind_migration_test`. Never point `TEST_DATABASE_URL` at production.

Frontend checks:

```bash
cd frontend
npm run build     # type-check and production build
npx oxlint src    # optional lint
```

## Linux and macOS

Commands are the same with these changes:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

PostgreSQL usually runs as a system service; use `sudo -u postgres createdb ...` or your
normal server setup. Tesseract: `sudo apt install tesseract-ocr` (Debian/Ubuntu) or
`brew install tesseract` (macOS).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| API exits with "Cannot connect to PostgreSQL" | Database not running, wrong port or wrong `DATABASE_URL` |
| `alembic upgrade head` fails with connection refused | Same as above; check `.env` and the server |
| Login returns 500 on first run | Migrations were not applied |
| Scanned invoice upload fails with OCR error | Tesseract missing; install it or set `TESSERACT_CMD` |
| AI answer returns the fixed refusal | No relevant document text was retrieved; upload a policy PDF first |
| AI answer/HTTP 503 | Ollama is not running, the model is missing, or `LLM_ENABLED` is false |
| ML page shows "model unavailable" | Train a model or register an artifact |
| `pg_ctl start` hangs on Windows | Start `postgres.exe` directly (step 2) |
| Port 5173 or 8000 already in use | Stop the old process or use `--port` |
| Frontend shows network errors | Backend is not running on port 8000 or the Vite proxy was changed |

## Next steps

- Demo walkthrough: [`demo-scenarios.md`](demo-scenarios.md)
- Architecture: [`architecture.md`](architecture.md)
- Security: [`security.md`](security.md)
- Production deployment: [`deployment.md`](deployment.md)
