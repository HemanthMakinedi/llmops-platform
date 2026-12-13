# Request Lifecycle

Every prompt submitted through the LLMOps Platform follows a deterministic, traceable execution pipeline.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant API as FastAPI API Layer
    participant Cache as Cache Service (Optional Redis)
    participant GW as LLM Gateway
    participant Prov as Provider Abstraction
    participant Cost as Cost Service
    participant Log as Logging Service
    participant DB as SQLite / PostgreSQL
    participant Obs as OTel & Prometheus

    User->>API: POST /api/v1/completions
    API->>Obs: Start root span (trace_id) & generate request_id
    API->>API: Validate request payload (Pydantic)
    API->>GW: Forward validated request + IDs
    GW->>Cache: Check deterministic cache (if enabled)
    alt Cache Hit
        Cache-->>GW: Cached ProviderResult (cache_hit=true)
        GW->>Obs: Increment cache_hits counter
    else Cache Miss / Disabled
        GW->>Obs: Increment cache_misses counter (always tracked)
        loop Up to max_retries with exponential backoff
            GW->>Prov: Execute provider call within timeout
            Prov-->>GW: Response + optional token usage OR error
        end
    end
    GW->>Cost: Calculate estimated cost from active DB pricing
    Cost->>DB: Query active model_pricing
    DB-->>Cost: Pricing row (or none -> NULL cost)
    GW->>Log: Persist request & structured JSON log (with redaction)
    Log->>DB: Insert llm_requests (+ application_errors if failed)
    GW->>Obs: Record latency histogram, token usage, cost, status counters
    API-->>User: JSON response + X-Request-ID + X-Trace-ID headers
```

## Step-by-Step Summary
1. **Ingress & ID Generation:** Generate `request_id` (UUIDv4) and OpenTelemetry `trace_id`.
2. **Validation:** Pydantic enforces payload types, prompt constraints, and provider/model identifiers.
3. **Provider & Model Resolution:** Gateway resolves enabled provider and model configuration.
4. **Execution & Resiliency:** Gateway runs the provider call with `timeout_seconds`, exponential backoff retries on transient errors, and monotonic latency timing.
5. **Token & Cost Handling:** Token counts come strictly from the provider (`NULL`/`UNAVAILABLE` if omitted). Cost uses `(tokens / 1_000_000) * price` from DB `model_pricing` effective at execution time.
6. **Persistence & Observability:** Redacted request/response records and optional errors are persisted; structured JSON logs, OpenTelemetry spans, and Prometheus metrics are emitted.
7. **Response:** Returns generated output, `request_id`, `trace_id`, latency, token usage, and estimated cost.
