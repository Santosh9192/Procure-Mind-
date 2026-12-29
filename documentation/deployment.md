# Deployment

`docker-compose.yml` runs a production-like stack:

| Service | Image / build | Port | Purpose |
|---|---|---|---|
| `db` | `postgres:17-alpine` | internal 5432 | Business data |
| `redis` | `redis:7-alpine` | internal 6379 | Shared rate-limit counters |
| `backend` | `backend/Dockerfile` | `${API_PORT}` (8000) | FastAPI API, migrations on start |
| `frontend` | `frontend/Dockerfile` (nginx) | `${WEB_PORT}` (8080) | React build and `/api` proxy |

## 1. Prepare

Requirements: Docker Engine 24+ with the Compose plugin on the target host. Ensure at least
2 GB RAM free for the stack without a local LLM; a local Ollama model needs several GB more.

```bash
cp .env.example .env
```

Edit `.env`:

- `POSTGRES_PASSWORD`: a long random password.
- `JWT_SECRET_KEY`: generate with `python -c "import secrets; print(secrets.token_urlsafe(64))"`.
  The API refuses to start in production with the example value or with `DEBUG=true`.
- `CORS_ORIGINS`: the exact browser origins, for example `https://procuremind.example.com`.
  Wildcards are rejected in production.
- Keep `LLM_ENABLED`, `AGENT_LLM_ENABLED` and `RAG_ENABLED` false unless Ollama is reachable.

For an Ollama server on the Docker host, keep `OLLAMA_BASE_URL=http://host.docker.internal:11434`
and enable the features. On a separate host, use its URL instead.

## 2. Build and start

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f backend
```

Startup order is enforced with health checks: `db` and `redis` must be healthy before the API
starts, and the API must be healthy before the web server starts. The API entrypoint runs
`alembic upgrade head` before starting uvicorn.

First check:

```bash
curl -s http://localhost:8000/api/v1/health/ready
curl -sI http://localhost:8080/
```

Open http://localhost:8080. Register the first organization and admin user.

## 3. TLS and a public host name

Put a reverse proxy in front of the `frontend` service. Example with Caddy:

```
procuremind.example.com {
    encode gzip
    reverse_proxy 127.0.0.1:8080
}
```

Or nginx:

```nginx
server {
    listen 443 ssl http2;
    server_name procuremind.example.com;
    ssl_certificate     /etc/ssl/procuremind.crt;
    ssl_certificate_key /etc/ssl/procuremind.key;
    client_max_body_size 25m;

    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

The API already sets HSTS in production. nginx in the web container adds its own security
headers. Set `CORS_ORIGINS` to the public HTTPS origin, because the browser origin changes
from `http://localhost:8080`.

Do not expose port 8000 to the internet. The frontend proxy is the only entry point that is
needed.

## 4. Data, backups and upgrades

Named volumes: `pgdata`, `redisdata`, `storage`, `artifacts`.

```bash
# Database dump
docker compose exec db pg_dump -U procuremind -Fc procuremind > backup-$(date +%F).dump

# Uploaded files, ChromaDB and ML models
docker run --rm -v procuremind_storage:/data -v "$PWD":/backup alpine \
  tar czf /backup/storage-$(date +%F).tar.gz -C /data .
docker run --rm -v procuremind_artifacts:/data -v "$PWD":/backup alpine \
  tar czf /backup/artifacts-$(date +%F).tar.gz -C /data .
```

Restore the database with `docker compose exec -T db pg_restore -U procuremind -d procuremind
< backup.dump` on an empty database. Restore the volume tarballs before starting the API.

Upgrade:

```bash
cp .env .env.backup
docker compose pull          # base images
docker compose build         # application images
docker compose up -d         # migrations run automatically
docker compose ps
```

Roll back the application image if needed, but do not downgrade a database that already has
new migrations without a tested `alembic downgrade` and a backup.

## 5. Health and monitoring

- `GET /api/v1/health/live`: process is alive (no dependencies).
- `GET /api/v1/health/ready`: PostgreSQL reachable; 503 otherwise. Use this for the load
  balancer.
- Container health checks run every 30 s with a start period for migrations.
- Logs are JSON on stdout (`LOG_JSON=true`) with `timestamp`, `level`, `logger`, `message`,
  `request_id`, `http_method`, `http_path`, `status_code`, `duration_ms` and `client_ip`.
  Ship stdout with your normal log collector.
- Every response includes `X-Request-ID`, so a user can report an ID that appears in the logs.

Suggested alerts: readiness failures, HTTP 5xx rate, p95 latency, disk space on the storage
volume, PostgreSQL connection saturation, and 429 spikes.

## 6. Scaling notes

- Increase API workers when CPU allows:
  `docker compose run --rm backend uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4`
  (or override the command in a compose override file). With several workers, keep
  `RATE_LIMIT_REDIS_URL` set so limits are shared.
- Database pool per worker: `DATABASE_POOL_SIZE` + `DATABASE_MAX_OVERFLOW`. Keep
  workers × (pool + overflow) below PostgreSQL `max_connections`.
- Invoice processing currently uses FastAPI background tasks inside the API process. Do not
  scale to zero replicas, and expect a processing document to be lost if the process dies.
  A durable external queue is not implemented.
- ML inference is CPU-bound and loads lazily per process (about 175 MB RSS for the demo model).
- Ollama should run on a host with enough RAM for the model; `LLM_MAX_CONCURRENCY` guards the
  application side.

## 7. Secrets

- Secrets only in `.env` or your secret manager, never in the image or the repository.
- `.env` is git-ignored and excluded from both Docker build contexts.
- Rotate `JWT_SECRET_KEY` to invalidate all sessions at once.
- Rotate database passwords in `.env` and in PostgreSQL together.

## 8. Verification status

The compose file, Dockerfiles and nginx configuration are in the repository. They were
written and reviewed, but **not built or run** in this environment because Docker is not
installed on the development machine. Verify the first deployment with:

```bash
docker compose config
docker compose up -d --build
docker compose ps
curl -s http://localhost:8000/api/v1/health/ready
```

The API and frontend were verified outside containers (see the checklist in `README.md`).
