# Architecture Overview

## System Goals
The LLMOps Platform provides a centralized, provider-agnostic LLM Gateway with full request traceability, structured logging, database-backed monitoring, configurable cost tracking, and production observability (OpenTelemetry, Prometheus, Grafana).

## High-Level Architecture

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
    COST["Cost Tracking Service (DB Pricing Rules)"]
    MON["Monitoring Service (SQL Aggregates & Percentiles)"]
    AUD["Audit Service (Immutable Config/Pricing Trail)"]
    DB[("Database Layer (SQLite Dev / PostgreSQL Prod)")]
    OTEL["OpenTelemetry Collector / Tracer"]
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
    GW --> COST
    GW --> LOG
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

## Layer Responsibilities & Architectural Reasoning

1. **API Layer (`backend/app/api/`)**
   - Handles HTTP transport, Pydantic input validation, status codes, CORS, and dependency injection.
   - Kept thin so domain logic remains unit-testable without HTTP overhead.
2. **LLM Gateway (`backend/app/gateway/`)**
   - Owns Request ID (`UUIDv4`) and Trace ID propagation, monotonic latency measurement (`time.perf_counter()`), timeout enforcement, and exponential backoff retries for transient failures.
   - Decoupled from concrete provider HTTP clients and SQLAlchemy sessions.
3. **Provider Abstraction Layer (`backend/app/providers/`)**
   - Defines `BaseProvider` returning a normalized `ProviderResult` (text, optional token usage, raw metadata, latency).
   - `MockProvider` guarantees deterministic, zero-cost execution for local development and CI tests.
   - `OpenAICompatibleProvider` uses `httpx.AsyncClient` and environment-configured credentials (`base_url`, `api_key`) with zero hardcoded secrets. If upstream omits `usage`, token fields stay `None` (`NULL` / `UNAVAILABLE`).
4. **Domain Services (`backend/app/services/`)**
   - **Logging Service:** Persists request records, emits structured JSON logs, applies optional prompt/response redaction, scrubs secrets, and powers filtered log search.
   - **Cost Tracking Service:** Resolves active `model_pricing` by `effective_date <= request_time`, computes input/output/total estimated cost, and produces spend breakdowns.
   - **Monitoring Service:** Computes all request, latency (`avg`, `min`, `max`, `P50`, `P95`, `P99`), reliability, and token metrics directly from persisted `llm_requests` and `application_errors` rows.
   - **Cache Service:** Optional Redis wrapper tracking hits/misses/hit-ratio. If Redis is disabled or unreachable, the platform continues seamlessly without caching.
   - **Audit Service:** Writes immutable `audit_logs` records for administrative changes (pricing updates, provider/system config changes).
5. **Observability (`backend/app/observability/`)**
   - OpenTelemetry spans across API, Gateway, and Database layers.
   - Prometheus `/metrics` endpoint tracking request counts, successes, failures, latency histograms, provider errors, token usage, estimated cost, and cache hits/misses.
