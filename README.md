# LLMOps Platform — LLM Gateway, Monitoring, Logging & Cost Tracking

> **Executive Summary:** A centralized, production-style **LLM Gateway & Observability Platform** built to **operate** AI workloads reliably in production. It enforces request/trace ID correlation (`UUIDv4` + W3C `trace_id`), pooled HTTPX upstream connections, bounded exponential retry jitter, recursive secret redaction, SQL-aggregated `P50`/`P95`/`P99` monitoring, time-versioned cost tracking (zeroing upstream spend and incrementing `cache_cost_saved` on Redis cache hits), OpenTelemetry spans, and Prometheus + Grafana observability—verified with **78 passing backend tests at 94% coverage** and **5 passing Vitest UI checks**.

A production-style **LLMOps Platform** providing a centralized, provider-independent LLM Gateway with end-to-end request/trace correlation, structured JSON logging with secret redaction, SQL-backed monitoring (`P50`/`P95`/`P99`), configurable versioned cost tracking, OpenTelemetry tracing, Prometheus metrics, Grafana dashboards, and a React + TypeScript observability UI.

### Problem Statement
Production LLM applications quickly break down without unified observability: teams scatter direct vendor SDK calls across services, miss latency percentiles and error rates, fail to isolate cached savings from actual upstream spend, and accidentally leak API keys in debug logs. **LLMOps Platform** solves this with a single provider-independent gateway enforcing end-to-end correlation, secret redaction, versioned cost immutability, and real telemetry.

> **Portfolio Scope (Project 1):** This repository contains Project 1 (LLMOps Platform) only and remains strictly independent from future portfolio projects.

---

## System Architecture

![LLMOps Platform Architecture](docs/diagrams/architecture.png)

```mermaid
flowchart TD
    FE["Frontend Dashboard (React + TypeScript + Vite + Recharts)"]
    API["FastAPI API Layer (/api/v1, /health, /ready, /metrics)"]
    CACHE["Optional Redis Cache Service (Graceful Bypass if Unavailable)"]
    GW["LLM Gateway Service (IDs, Retries, Backoff, Timeouts, Latency)"]
    PAL["Provider Abstraction Layer (BaseProvider)"]
    MOCK["Mock Provider (Deterministic / Zero-Cost)"]
    OAI["OpenAI-Compatible Provider (HTTPX)"]
    LOG["Logging Service (JSON Logs + Redaction)"]
    COST["Cost Tracking Service (Versioned DB Pricing)"]
    MON["Monitoring Service (SQL Aggregates & Percentiles)"]
    AUD["Audit Service (Immutable Audit Trail)"]
    DB[("Database Layer (SQLite Dev / PostgreSQL Prod)")]
    OTEL["OpenTelemetry Tracer"]
    PROM["Prometheus /metrics"]
    GRAF["Grafana Dashboards"]

    FE -->|REST JSON| API
    API --> GW
    API --> LOG
    API --> MON
    API --> COST
    API --> AUD
    GW --> CACHE
    GW --> PAL
    PAL --> MOCK
    PAL --> OAI
    LOG --> DB
    COST --> DB
    MON --> DB
    AUD --> DB
    API -.-> OTEL
    GW -.-> OTEL
    DB -.-> OTEL
    API --> PROM
    PROM --> GRAF
```

---

## Key Capabilities

- **Provider-Independent LLM Gateway:** Unified `BaseProvider` → `ProviderResult` contract supporting `MockProvider` (deterministic offline testing with fault simulation for `timeout`, `rate_limit`, `network_error`, `provider_error`) and `OpenAICompatibleProvider` (`httpx`, environment-driven credentials, zero fabricated tokens).
- **Resiliency & Correlation:** Generates a unique `UUIDv4` `request_id` and W3C 32-hex `trace_id` on every request (`X-Request-ID`, `X-Trace-ID`), enforcing per-attempt timeouts (`asyncio.wait_for`) and exponential backoff retries.
- **Structured Logging & Redaction:** Persists every request and error (`llm_requests`, `application_errors`) with structured error codes (`RATE_LIMIT`, `TIMEOUT`, `NETWORK_ERROR`, `PROVIDER_ERROR`, `VALIDATION_ERROR`, `CONFIGURATION_ERROR`), secret scrubbing (`Bearer` tokens, `sk-*` keys), configurable prompt/response redaction, and searchable/paginated log APIs.
- **Database-Backed Monitoring:** Computes totals, success/failure rates, `min`/`avg`/`max`/`P50`/`P95`/`P99` latencies, retry/timeout/error frequencies, real-outcome provider availability, hourly/daily `usage_metrics` rollups, and cache hit/miss ratios—strictly from actual stored records.
- **Versioned Cost Tracking & Audit Trail:** Calculates `input_cost`, `output_cost`, and `estimated_cost` from time-versioned `model_pricing` rows (`effective_date`), preserves historical request costs across pricing updates, keeps costs `NULL` when token usage or pricing is unavailable, and records immutable `audit_logs` on administrative changes.
- **Observability & Container Stack:** OpenTelemetry spans across API/Gateway/DB, Prometheus `/metrics`, auto-provisioned Grafana dashboards, `/health` and `/ready` probes, optional Redis caching, and full Docker Compose orchestration.

---

## Technology Stack

- **Backend:** Python 3.13, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, HTTPX, OpenTelemetry, `prometheus-client`
- **Database:** SQLite (`aiosqlite`, development) / PostgreSQL 16 (`psycopg`, production)
- **Caching (Optional):** Redis 7 (gracefully bypasses when disabled or unavailable)
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons
- **Observability & Infra:** Prometheus, Grafana, Docker, Docker Compose, Pytest (`pytest-asyncio`, `pytest-cov`), Vitest

---

## API Security

By default, API key authentication is disabled for local development. Before exposing this service beyond a trusted local environment, enable the optional shared-key middleware with `API_AUTH_ENABLED=true` and set a strong `API_AUTH_API_KEY` secret. Send it in the `X-API-Key` header. The `/health` liveness endpoint remains public for container orchestration; other routes, including metrics, readiness, documentation, gateway, logs, and administration, require the key when enabled. If authentication is enabled without a configured key, the API fails closed with HTTP 503. Use a TLS-terminating reverse proxy and a secret manager for production deployments; this simple shared-key option is not a replacement for user identity, roles, or per-tenant authorization.

## Quickstart

### Option 1: Local Development (Zero External Services Required)

```powershell
# 1. Backend setup
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 2. Frontend setup (in a second terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

### Option 2: Docker Compose (Full Observability Stack)

```bash
cp .env.example .env
docker compose up --build -d
```

- **Frontend UI:** `http://localhost:5173`
- **Backend API & Swagger Docs:** `http://localhost:8000/docs`
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3000` (`admin` / `admin`)

---

## Example API Requests & Responses

### 1. Submit Completion (`POST /api/v1/completions`)

```bash
curl -X POST http://localhost:8000/api/v1/completions \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "Explain LLMOps observability in one sentence.",
    "provider": "mock",
    "model": "mock-gpt-4o-mini"
  }'
```

**Response (`200 OK`, headers `X-Request-ID`, `X-Trace-ID`):**
```json
{
  "request_id": "346123ea-67a0-479c-86b6-294eee654a86",
  "trace_id": "e8a7affa30447c4409e0265314733767",
  "provider_request_id": "mock-req-4100e42cab11",
  "provider": "mock",
  "model": "mock-gpt-4o-mini",
  "response": "[mock:mock-gpt-4o-mini] Echo response for: Explain LLMOps observability in one sentence.",
  "completion_status": "stop",
  "response_source": "provider",
  "usage": {
    "input_tokens": 6,
    "output_tokens": 11,
    "total_tokens": 17,
    "status": "available"
  },
  "cost": {
    "input_cost": "0.00000000",
    "output_cost": "0.00000000",
    "estimated_cost": "0.00000000",
    "currency": "USD",
    "label": "Estimated Cost",
    "status": "available"
  },
  "latency_ms": 41.2,
  "retry_count": 0,
  "status": "success"
}
```

### 2. Query Filtered Request Logs (`GET /api/v1/logs`)

```bash
curl "http://localhost:8000/api/v1/logs?provider=mock&status=success&page=1&page_size=20"
```

### 3. Configure Model Pricing (`POST /api/v1/cost/pricing`)

```bash
curl -X POST http://localhost:8000/api/v1/cost/pricing \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "mock",
    "model": "mock-gpt-4o",
    "input_price_per_million": "2.500000",
    "output_price_per_million": "10.000000",
    "currency": "USD",
    "actor": "admin"
  }'
```

### 4. Monitoring & Cost Analytics

```bash
curl http://localhost:8000/api/v1/monitoring/overview
curl http://localhost:8000/api/v1/monitoring/providers
curl http://localhost:8000/api/v1/cost/overview
curl http://localhost:8000/health
curl http://localhost:8000/ready
```

---

## Environment Configuration

Copy [.env.example](.env.example) to `.env`. Key groups:
- **App & CORS:** `APP_NAME`, `APP_ENV`, `LOG_LEVEL`, `CORS_ORIGINS`
- **Database:** `DATABASE_URL` (`sqlite+aiosqlite:///./llmops.db` or `postgresql+psycopg://...`)
- **Gateway & Providers:** `DEFAULT_PROVIDER`, `DEFAULT_MODEL`, `GATEWAY_TIMEOUT_SECONDS`, `GATEWAY_MAX_RETRIES`, `OPENAI_COMPATIBLE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY`
- **Redaction & Cache:** `REDACT_PROMPTS`, `REDACT_RESPONSES`, `REDIS_ENABLED`, `REDIS_URL`
- **Observability:** `OTEL_SERVICE_NAME`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `METRICS_ENABLED`

See [docs/deployment.md](docs/deployment.md) for the complete reference table.

---

## Screenshots

| View | Preview |
|---|---|
| **Overview Dashboard** | ![Overview Dashboard](docs/screenshots/overview-dashboard.png) |
| **AI Playground** | ![AI Playground](docs/screenshots/ai-playground.png) |
| **Request Logs** | ![Request Logs](docs/screenshots/request-logs.png) |
| **Monitoring** | ![Monitoring](docs/screenshots/monitoring.png) |
| **Cost Analytics** | ![Cost Analytics](docs/screenshots/cost-analytics.png) |

---

## Documentation

- [System Architecture](docs/architecture.md) — Layered design and Mermaid system diagram
- [Request Lifecycle](docs/request-lifecycle.md) — End-to-end Mermaid sequence diagram
- [Database Schema & ERD](docs/database-schema.md) — Normalized 8-table Mermaid ERD and indexes
- [Deployment & Configuration Guide](docs/deployment.md) — Environment variables, Docker Compose, and production setup
- [Testing Guide](docs/testing.md) — Automated suites, negative/security/concurrency coverage, and commands

---

## Project 1 Acceptance Checklist

- [x] User can submit prompts through the AI Playground
- [x] LLM Gateway processes requests with retries, exponential backoff, and timeouts
- [x] Mock Provider executes offline at zero cost with fault simulation (`timeout`, `rate_limit`, `network_error`, `provider_error`)
- [x] OpenAI-compatible provider works when configured via environment variables
- [x] Every request generates a unique `request_id` (UUIDv4) and `trace_id` (32-hex)
- [x] Request metadata, errors, and audit logs persist in normalized database tables
- [x] Provider token usage is captured verbatim (`NULL`/`unavailable` when omitted, never fabricated)
- [x] Latency is measured monotonically (`time.perf_counter()`)
- [x] Estimated cost is calculated from time-versioned DB pricing without mutating historical costs
- [x] Logs are searchable, filterable, paginated, and secret-redacted
- [x] Monitoring metrics (`P50`/`P95`/`P99`, provider availability, error/retry/timeout rates, cache hit ratio) derive strictly from stored records
- [x] All 5 dashboard pages consume live backend APIs
- [x] `/health`, `/ready`, and `/metrics` endpoints function cleanly
- [x] OpenTelemetry spans, Prometheus scrape config, and Grafana provisioning are configured
- [x] Backend (`pytest` + coverage) and Frontend (`tsc -b`, `vite build`, `vitest`) suites pass
- [x] No API keys or secrets are logged or exposed

---

## Project Structure

```text
llmops-platform/
├── backend/
│   ├── alembic/                  # Versioned database migrations
│   ├── app/
│   │   ├── api/v1/               # REST endpoints (completions, logs, monitoring, cost, admin, health)
│   │   ├── core/                 # Settings, JSON logging, recursive secret scrubbing
│   │   ├── gateway/              # GatewayService (IDs, jittered retries, timeouts, pooling)
│   │   ├── models/               # SQLAlchemy 2.0 ORM models (requests, pricing, errors, audit, metrics)
│   │   ├── observability/        # OpenTelemetry spans & Prometheus metrics
│   │   ├── providers/            # BaseProvider, MockProvider (fault sim), OpenAICompatibleProvider
│   │   └── services/             # Logging, Monitoring (SQL aggs), Cost, Cache (Redis), Audit
│   └── tests/                    # 78 pytest specs (unit, API, security, 10/50 concurrency)
├── frontend/                     # React + TypeScript + Vite + Tailwind + Recharts UI
├── docker/                       # Backend/Frontend Dockerfiles, Prometheus & Grafana provisioning
├── docs/                         # Architecture, Lifecycle, Schema ERD, Deployment, Testing, Screenshots
├── docker-compose.yml            # Full stack (Backend, Frontend, Postgres, Redis, Prometheus, Grafana)
├── LICENSE
└── README.md
```

---

## Future Improvements

- Add JWT / API-key RBAC enforcement around administrative pricing and configuration mutations.
- Support SSE streaming token accounting (`stream_options={"include_usage": true}`) alongside synchronous completions.
- Export OpenTelemetry traces directly to a Tempo/Jaeger collector in the Compose stack.

---

## License

Distributed under the MIT License. See [`LICENSE`](LICENSE) for details.
