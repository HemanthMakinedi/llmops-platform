# Testing Guide

## Overview
The LLMOps Platform uses deterministic, offline-safe automated tests for both the FastAPI backend (`pytest` + `pytest-asyncio` + `pytest-cov`) and the React/TypeScript frontend (`vitest` + `@testing-library/react`).

- **Zero API credits consumed:** All backend tests execute deterministically using `MockProvider`, `httpx.MockTransport`, an in-memory/fake async Redis client, and isolated per-test SQLite databases (`tmp_path`).
- **Zero fabricated telemetry:** Tests assert that missing provider token usage and unpriced models keep token/cost fields as `NULL`/`None` (`unavailable` / `unpriced`).

---

## Running Backend Tests & Coverage

From `backend/`:

```powershell
# Run full backend suite
.\.venv\Scripts\python.exe -m pytest -v

# Run full suite with line-by-line coverage report
$env:COVERAGE_CORE = 'ctrace'
.\.venv\Scripts\python.exe -m pytest -v --cov=app --cov-report=term-missing
```

> **Note on `COVERAGE_CORE=ctrace`:** `pyproject.toml` configures `concurrency = ["greenlet", "thread"]` for SQLAlchemy 2.0 async/greenlet frames on Python 3.13. Setting `COVERAGE_CORE=ctrace` ensures coroutine lines across `async def` services are traced accurately.

## Running Frontend Tests & TypeScript Build

From `frontend/`:

```powershell
# TypeScript type-check & production bundle
npm run build

# Component & API client tests
npm test
```

---

## Backend Test Suites (`backend/tests/`)

| Test File | Scope Covered |
|---|---|
| `test_health.py` | `/health` liveness, `/ready` DB + provider readiness (200 & 503 failure modes), `/api/v1/providers` catalog |
| `test_models.py` | All 8 ORM tables, constraint enforcement (`request_id` uniqueness), seeded defaults, `system_config`, secret scrubbing |
| `test_providers.py` | `BaseProvider` → `ProviderResult` contract, `MockProvider` fault simulation (`timeout`, `provider_error`, `network_error`, `rate_limit`), transient retry recovery, `OpenAICompatibleProvider` via `httpx.MockTransport` |
| `test_gateway.py` | UUIDv4 Request ID & 32-hex Trace ID generation, retry exhaustion, exponential backoff timing, `asyncio.wait_for` timeout handling, `POST /api/v1/completions` E2E |
| `test_logging.py` | `LoggingService` persistence, `GET /api/v1/logs` search/filters/pagination, `GET /api/v1/logs/{request_id}`, all 6 structured `error_code` values (`RATE_LIMIT`, `TIMEOUT`, `NETWORK_ERROR`, `PROVIDER_ERROR`, `VALIDATION_ERROR`, `CONFIGURATION_ERROR`), prompt/response redaction, JSON log formatting |
| `test_audit.py` | `AuditService`, `system_config` change tracking, sensitive-value masking, ORM-level `AuditLog` immutability (`PermissionError` on update/delete) |
| `test_monitoring.py` | `MonitoringService` SQL aggregations, validated `P50`/`P95`/`P99` percentiles, real-outcome provider availability, hourly/daily `usage_metrics` rollups, OTel `InMemorySpanExporter` trace correlation, Prometheus `/metrics` |
| `test_cache.py` | `CacheService` hit/miss/ratio tracking with Redis disabled, Redis enabled (fake async client), and Redis outage fallback |
| `test_cost.py` | `CostService` exact `Decimal` cost formula, versioned pricing, historical cost immutability across pricing edits, automatic `AuditLog` generation, `NULL` cost when tokens/pricing missing, all 5 cost analytics endpoints |
| `test_e2e_consistency.py` | Cross-page consistency across `POST /completions` → DB → `Logs API` → `Monitoring` → `Cost Analytics`, plus dashboard freshness |
| `test_negative.py` | Negative paths: invalid provider, invalid model, empty prompt, oversized prompt (`>100,000` chars), disabled provider, missing pricing, missing token usage |
| `test_security.py` | Verifies API keys and Bearer tokens never appear in formatted JSON logs or DB error/request rows, secret pattern/key redaction, and sensitive config masking across APIs and `audit_logs` |
| `test_concurrency.py` | Executes `10` and `50` concurrent `POST /api/v1/completions` requests via `asyncio.gather`, verifying unique `request_id`s, unique `trace_id`s, and complete DB persistence |

---

## Verified Test Results & Coverage Snapshot

- **Backend (`pytest --cov=app --cov-report=term-missing`):** **73 passed** (`92%` total coverage across `2,105` statements):
  - API v1 routers (`admin.py`, `cost.py`, `gateway.py`, `logs.py`, `router.py`): `100%` (`monitoring.py`: `97%`)
  - ORM models & Pydantic schemas (`app/models/*`, `app/schemas/*`): `100%`
  - `app/gateway/service.py`: `99%` (`errors.py`: `100%`)
  - `app/services/logging_service.py`: `99%`
  - `app/services/audit_service.py`: `98%`
  - `app/services/cost_service.py`: `96%`
  - `app/services/monitoring_service.py`: `91%`
  - `app/observability/metrics.py`: `100%` (`tracing.py`: `88%`)
- **Frontend (`npm test`):** **5 passed** (`App.test.tsx`), `npm run build` (`tsc -b && vite build`) succeeded with `0` TypeScript errors.
