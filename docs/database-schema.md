# Database Schema & Entity-Relationship Diagram

## Design Principles
- **Normalized core entities** (`providers`, `models`, `model_pricing`) separated from high-volume telemetry (`llm_requests`, `application_errors`, `usage_metrics`) and immutable compliance records (`audit_logs`).
- **Dual-database portability:** Standard SQLAlchemy 2.0 types compatible with SQLite (`aiosqlite`) in development and PostgreSQL (`psycopg`) in production via Alembic migrations.
- **No fabricated values:** Nullable token and cost columns (`input_tokens`, `output_tokens`, `total_tokens`, `estimated_cost`) remain `NULL` when provider usage data is unavailable.
- **Historical accuracy:** `llm_requests` stores a snapshot of `provider_name`, `model_name`, `estimated_cost`, and `currency` at execution time so future pricing edits never retroactively alter past request costs.

## Entity-Relationship Diagram

```mermaid
erDiagram
    providers ||--o{ models : "exposes"
    providers ||--o{ llm_requests : "serves"
    providers ||--o{ usage_metrics : "aggregates"
    models ||--o{ model_pricing : "priced_by"
    models ||--o{ llm_requests : "processes"
    models ||--o{ usage_metrics : "aggregates"
    llm_requests ||--o{ application_errors : "records"

    providers {
        int id PK
        string name UK
        string provider_type
        string base_url
        bool is_enabled
        float timeout_seconds
        int max_retries
        datetime created_at
        datetime updated_at
    }

    models {
        int id PK
        int provider_id FK
        string name
        string display_name
        int context_window
        bool is_enabled
        datetime created_at
        datetime updated_at
    }

    model_pricing {
        int id PK
        int model_id FK
        numeric input_price_per_million
        numeric output_price_per_million
        string currency
        datetime effective_date
        datetime created_at
    }

    llm_requests {
        int id PK
        string request_id UK
        string trace_id
        string provider_request_id
        int provider_id FK
        int model_id FK
        string provider_name
        string model_name
        text prompt
        text response
        int input_tokens
        int output_tokens
        int total_tokens
        float latency_ms
        int retry_count
        bool cache_hit
        string status
        string completion_status
        string response_source
        string error_code
        text error_message
        numeric input_cost
        numeric output_cost
        numeric estimated_cost
        string currency
        datetime created_at
    }

    application_errors {
        int id PK
        string request_id FK
        string trace_id
        string provider_request_id
        string layer
        string error_code
        string error_type
        text error_message
        bool is_retryable
        datetime created_at
    }

    usage_metrics {
        int id PK
        datetime bucket_start
        string bucket_granularity
        int provider_id FK
        int model_id FK
        int total_requests
        int success_count
        int failure_count
        int input_tokens
        int output_tokens
        int total_tokens
        numeric total_estimated_cost
        float avg_latency_ms
        datetime created_at
        datetime updated_at
    }

    audit_logs {
        int id PK
        string entity_type
        string entity_id
        string change_type
        string actor
        json previous_value
        json new_value
        datetime created_at
    }

    system_config {
        int id PK
        string key UK
        json value
        string value_type
        string description
        bool is_sensitive
        datetime created_at
        datetime updated_at
    }
```

## Key Indexes
- `providers`: unique index on `name`
- `models`: unique composite index on `(provider_id, name)`
- `model_pricing`: composite index on `(model_id, effective_date DESC)`
- `llm_requests`: unique index on `request_id`; indexes on `trace_id`, `provider_request_id`, `completion_status`, `response_source`, `created_at`, `(created_at, status)`, `(provider_id, created_at)`, `(model_id, created_at)`
- `application_errors`: indexes on `request_id`, `trace_id`, `layer`, `created_at`
- `usage_metrics`: unique composite index on `(bucket_granularity, bucket_start, provider_id, model_id)`
- `audit_logs`: indexes on `(entity_type, entity_id)`, `created_at`
- `system_config`: unique index on `key`
