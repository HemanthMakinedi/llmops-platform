# Deployment & Configuration Guide

## Environment Variables Reference

All runtime configuration is loaded from environment variables or `.env` via [config.py](../backend/app/core/config.py). Copy `.env.example` to `.env` before running locally or via Docker Compose.

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `LLMOps Platform` | Service display name for OpenAPI, `/health`, and logs |
| `APP_ENV` | `development` | Environment identifier (`development`, `test`, `production`) |
| `APP_DEBUG` | `false` | Enables FastAPI debug mode when `true` |
| `LOG_LEVEL` | `INFO` | Root JSON logger verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `API_HOST` | `0.0.0.0` | Uvicorn bind host |
| `API_PORT` | `8000` | Uvicorn bind port |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed CORS origins |
| `DATABASE_URL` | `sqlite+aiosqlite:///./llmops.db` | SQLAlchemy database URL (`sqlite+aiosqlite://` for dev, `postgresql+psycopg://` for prod) |
| `DEFAULT_PROVIDER` | `mock` | Default provider when omitted from `/api/v1/completions` |
| `DEFAULT_MODEL` | `mock-gpt-4o-mini` | Default model for the default provider |
| `GATEWAY_TIMEOUT_SECONDS` | `30.0` | Default per-attempt provider timeout in seconds |
| `GATEWAY_MAX_RETRIES` | `3` | Maximum retry attempts on retryable errors |
| `GATEWAY_RETRY_BACKOFF_BASE_SECONDS` | `0.5` | Initial exponential backoff delay (`base * 2^attempt`) |
| `GATEWAY_RETRY_BACKOFF_MAX_SECONDS` | `8.0` | Maximum exponential backoff delay cap |
| `MOCK_PROVIDER_ENABLED` | `true` | Enables zero-cost `MockProvider` on seed |
| `MOCK_PROVIDER_LATENCY_MS` | `40` | Simulated latency (ms) for `MockProvider` |
| `OPENAI_COMPATIBLE_ENABLED` | `false` | Enables `OpenAICompatibleProvider` on seed |
| `OPENAI_COMPATIBLE_BASE_URL` | `https://api.openai.com/v1` | Upstream OpenAI-compatible base URL |
| `OPENAI_COMPATIBLE_API_KEY` | `""` | Upstream API key (never hardcoded or logged) |
| `OPENAI_COMPATIBLE_DEFAULT_MODEL` | `gpt-4o-mini` | Default model when calling `openai-compatible` |
| `REDACT_PROMPTS` | `false` | Replaces persisted prompts with `[REDACTED]` when `true` |
| `REDACT_RESPONSES` | `false` | Replaces persisted responses with `[REDACTED]` when `true` |
| `REDIS_ENABLED` | `false` | Enables optional Redis caching (`false` runs without Redis) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL |
| `CACHE_TTL_SECONDS` | `300` | TTL for cached completions in seconds |
| `ANALYTICS_CACHE_TTL_SECONDS` | `30` | TTL for cached analytics responses in seconds |
| `OTEL_SERVICE_NAME` | `llmops-platform` | OpenTelemetry `service.name` resource attribute |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `""` | OTLP gRPC collector endpoint (e.g. `http://otel-collector:4317`) |
| `OTEL_CONSOLE_EXPORT` | `false` | Prints OpenTelemetry spans to stdout when `true` |
| `METRICS_ENABLED` | `true` | Enables Prometheus `/metrics` exposition |
| `VITE_API_BASE_URL` | `http://localhost:8000` | Frontend API base URL for Vite dev builds (empty string `""` in Nginx container) |

---

## Local Development Setup (Without Docker)

### 1. Backend (FastAPI + SQLite)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Apply database migrations
.\.venv\Scripts\python.exe -m alembic upgrade head

# Start API server
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

- Frontend Dashboard: `http://localhost:5173`
- FastAPI OpenAPI Docs: `http://127.0.0.1:8000/docs`
- Prometheus Metrics: `http://127.0.0.1:8000/metrics`

---

## Docker Compose Deployment (Full Stack)

The provided [docker-compose.yml](../docker-compose.yml) launches all 6 services:
- `postgres` (PostgreSQL 16)
- `redis` (Redis 7)
- `backend` (FastAPI + Alembic migrations on startup)
- `frontend` (React production bundle served via Nginx reverse proxy)
- `prometheus` (scrapes `backend:8000/metrics`)
- `grafana` (auto-provisioned Prometheus datasource and `LLMOps Platform Overview` dashboard)

```bash
cp .env.example .env
# Edit .env if enabling OpenAI-compatible credentials or custom passwords
docker compose up --build -d
```

Service URLs:
- **Frontend UI:** `http://localhost:5173`
- **Backend API & Docs:** `http://localhost:8000/docs`
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3000` (default `admin` / `admin`)

---

## Production Deployment Guidelines

1. **Database & Migrations:** Use PostgreSQL (`postgresql+psycopg://...`) with `alembic upgrade head` executed as a pre-deploy job or container entrypoint.
2. **Secrets Management:** Inject `OPENAI_COMPATIBLE_API_KEY`, database passwords, and Grafana credentials from a secret manager (AWS Secrets Manager, Vault, Kubernetes Secrets) rather than `.env` files on disk.
3. **Health & Readiness Probes (Kubernetes):**
   - **Liveness Probe:** `GET /health` (returns `200 OK` when the FastAPI process is responsive).
   - **Readiness Probe:** `GET /ready` (verifies DB `SELECT 1`, enabled provider readiness, and optional Redis ping; returns `503` if DB or providers are unavailable).
4. **TLS & Reverse Proxy:** Terminate TLS at an Ingress / Load Balancer or Nginx in front of `frontend` and `backend`.
5. **Observability:** Point `OTEL_EXPORTER_OTLP_ENDPOINT` to your OpenTelemetry Collector and scrape `/metrics` from Prometheus.
