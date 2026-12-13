"""Tests for Phase 5 MonitoringService, percentiles, provider health, usage_metrics, OTel, and Prometheus."""

import uuid
from datetime import datetime, timedelta, timezone

import httpx
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.llm_request import LLMRequest
from app.models.model import LLMModel
from app.models.provider import Provider
from app.models.usage_metric import UsageMetric
from app.observability.tracing import configure_tracing
from app.services.monitoring_service import MonitoringService, calculate_percentile


def test_percentile_calculations_validated() -> None:
    assert calculate_percentile([], 50.0) == 0.0
    assert calculate_percentile([42.0], 50.0) == 42.0
    assert calculate_percentile([42.0], 95.0) == 42.0
    assert calculate_percentile([42.0], 99.0) == 42.0

    sample = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert calculate_percentile(sample, 50.0) == 30.0
    assert calculate_percentile(sample, 95.0) == 48.0
    assert calculate_percentile(sample, 99.0) == 49.6

    hundred = [float(i) for i in range(1, 101)]
    assert calculate_percentile(hundred, 50.0) == 50.5
    assert calculate_percentile(hundred, 95.0) == 95.05
    assert calculate_percentile(hundred, 99.0) == 99.01


async def test_monitoring_overview_calculates_exact_metrics_from_db(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    provider = await db_session.scalar(select(Provider).where(Provider.name == "mock"))
    model_mini = await db_session.scalar(select(LLMModel).where(LLMModel.name == "mock-gpt-4o-mini"))
    model_full = await db_session.scalar(select(LLMModel).where(LLMModel.name == "mock-gpt-4o"))
    assert provider and model_mini and model_full

    now = datetime.now(timezone.utc)
    records = [
        LLMRequest(
            request_id=str(uuid.uuid4()),
            trace_id="a" * 32,
            provider_id=provider.id,
            model_id=model_mini.id,
            provider_name="mock",
            model_name="mock-gpt-4o-mini",
            prompt="p1",
            response="r1",
            input_tokens=10,
            output_tokens=20,
            total_tokens=30,
            latency_ms=10.0,
            retry_count=0,
            status="success",
            response_source="provider",
            created_at=now - timedelta(hours=2),
        ),
        LLMRequest(
            request_id=str(uuid.uuid4()),
            trace_id="b" * 32,
            provider_id=provider.id,
            model_id=model_mini.id,
            provider_name="mock",
            model_name="mock-gpt-4o-mini",
            prompt="p2",
            response="r2",
            input_tokens=20,
            output_tokens=40,
            total_tokens=60,
            latency_ms=20.0,
            retry_count=1,
            status="success",
            response_source="provider",
            created_at=now - timedelta(hours=1),
        ),
        LLMRequest(
            request_id=str(uuid.uuid4()),
            trace_id="c" * 32,
            provider_id=provider.id,
            model_id=model_full.id,
            provider_name="mock",
            model_name="mock-gpt-4o",
            prompt="p3",
            response="r3",
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            latency_ms=30.0,
            retry_count=0,
            status="success",
            response_source="provider",
            created_at=now,
        ),
        LLMRequest(
            request_id=str(uuid.uuid4()),
            trace_id="d" * 32,
            provider_id=provider.id,
            model_id=model_mini.id,
            provider_name="mock",
            model_name="mock-gpt-4o-mini",
            prompt="p4",
            response=None,
            latency_ms=40.0,
            retry_count=2,
            status="timeout",
            error_code="TIMEOUT",
            error_message="Timed out",
            response_source="provider",
            created_at=now,
        ),
        LLMRequest(
            request_id=str(uuid.uuid4()),
            trace_id="e" * 32,
            provider_id=provider.id,
            model_id=model_full.id,
            provider_name="mock",
            model_name="mock-gpt-4o",
            prompt="p5",
            response=None,
            latency_ms=50.0,
            retry_count=0,
            status="error",
            error_code="RATE_LIMIT",
            error_message="429",
            response_source="provider",
            created_at=now,
        ),
    ]
    db_session.add_all(records)
    await db_session.commit()

    resp = await client.get("/api/v1/monitoring/overview")
    assert resp.status_code == 200
    data = resp.json()

    assert data["total_requests"] == 5
    assert data["successful_requests"] == 3
    assert data["failed_requests"] == 2
    assert data["success_rate_percent"] == 60.0
    assert data["failure_rate_percent"] == 40.0

    assert data["min_latency_ms"] == 10.0
    assert data["max_latency_ms"] == 50.0
    assert data["avg_latency_ms"] == 30.0
    assert data["p50_latency_ms"] == 30.0
    assert data["p95_latency_ms"] == 48.0
    assert data["p99_latency_ms"] == 49.6

    assert data["total_retries"] == 3
    assert data["retried_requests"] == 2
    assert data["retry_frequency_percent"] == 40.0
    assert data["timeout_count"] == 1
    assert data["timeout_frequency_percent"] == 20.0
    assert data["error_count"] == 2
    assert data["error_frequency_percent"] == 40.0

    assert data["input_tokens"] == 30
    assert data["output_tokens"] == 60
    assert data["total_tokens"] == 90
    assert data["requests_by_provider"] == {"mock": 5}
    assert data["requests_by_model"] == {"mock-gpt-4o-mini": 3, "mock-gpt-4o": 2}
    assert data["errors_by_code"] == {"TIMEOUT": 1, "RATE_LIMIT": 1}


async def test_provider_health_calculated_from_real_outcomes_not_config(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    # Enable openai-compatible in DB config, but do not send any requests to it
    await db_session.execute(
        update(Provider).where(Provider.name == "openai-compatible").values(is_enabled=True)
    )
    # Disable retries on mock so faults fail immediately
    await db_session.execute(
        update(Provider).where(Provider.name == "mock").values(is_enabled=True, max_retries=0)
    )
    await db_session.commit()

    # 1 success + 3 failures for mock -> 25% availability -> unhealthy despite is_enabled=True
    await client.post("/api/v1/completions", json={"prompt": "ok"})
    for _ in range(3):
        await client.post("/api/v1/completions", json={"prompt": "fail", "simulate_fault": "provider_error"})

    health_resp = await client.get("/api/v1/monitoring/providers")
    assert health_resp.status_code == 200
    by_name = {item["provider"]: item for item in health_resp.json()}

    assert by_name["mock"]["total_requests"] == 4
    assert by_name["mock"]["successful_requests"] == 1
    assert by_name["mock"]["failed_requests"] == 3
    assert by_name["mock"]["availability_percent"] == 25.0
    assert by_name["mock"]["error_rate_percent"] == 75.0
    assert by_name["mock"]["status"] == "unhealthy"

    # Configured-enabled provider with zero requests must report no_data, not 100%
    assert by_name["openai-compatible"]["total_requests"] == 0
    assert by_name["openai-compatible"]["availability_percent"] is None
    assert by_name["openai-compatible"]["status"] == "no_data"


async def test_usage_metrics_hourly_and_daily_rollups(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    provider = await db_session.scalar(select(Provider).where(Provider.name == "mock"))
    model = await db_session.scalar(select(LLMModel).where(LLMModel.name == "mock-gpt-4o-mini"))
    assert provider and model

    day1 = datetime(2026, 12, 10, 10, 15, tzinfo=timezone.utc)
    day1_later = datetime(2026, 12, 10, 11, 45, tzinfo=timezone.utc)
    day2 = datetime(2026, 12, 11, 9, 5, tzinfo=timezone.utc)

    db_session.add_all(
        [
            LLMRequest(
                request_id=str(uuid.uuid4()),
                trace_id="1" * 32,
                provider_id=provider.id,
                model_id=model.id,
                provider_name="mock",
                model_name="mock-gpt-4o-mini",
                prompt="h1",
                response="r1",
                input_tokens=5,
                output_tokens=10,
                total_tokens=15,
                latency_ms=12.0,
                status="success",
                response_source="provider",
                created_at=day1,
            ),
            LLMRequest(
                request_id=str(uuid.uuid4()),
                trace_id="2" * 32,
                provider_id=provider.id,
                model_id=model.id,
                provider_name="mock",
                model_name="mock-gpt-4o-mini",
                prompt="h2",
                response="r2",
                input_tokens=7,
                output_tokens=8,
                total_tokens=15,
                latency_ms=18.0,
                status="success",
                response_source="provider",
                created_at=day1_later,
            ),
            LLMRequest(
                request_id=str(uuid.uuid4()),
                trace_id="3" * 32,
                provider_id=provider.id,
                model_id=model.id,
                provider_name="mock",
                model_name="mock-gpt-4o-mini",
                prompt="d2",
                response=None,
                latency_ms=30.0,
                status="error",
                error_code="PROVIDER_ERROR",
                response_source="provider",
                created_at=day2,
            ),
        ]
    )
    await db_session.commit()

    hourly_resp = await client.get("/api/v1/monitoring/trends", params={"granularity": "hourly"})
    assert hourly_resp.status_code == 200
    hourly = hourly_resp.json()
    assert len(hourly) == 3

    daily_resp = await client.get("/api/v1/monitoring/trends", params={"granularity": "daily"})
    assert daily_resp.status_code == 200
    daily = daily_resp.json()
    assert len(daily) == 2
    assert daily[0]["total_requests"] == 2
    assert daily[0]["total_tokens"] == 30
    assert daily[1]["total_requests"] == 1
    assert daily[1]["failure_count"] == 1

    # Idempotency: refreshing again must not duplicate usage_metrics rows
    await MonitoringService().refresh_usage_metrics(db_session, granularity="daily")
    stored_daily = (
        await db_session.scalars(
            select(UsageMetric).where(UsageMetric.bucket_granularity == "daily")
        )
    ).all()
    assert len(stored_daily) == 2


async def test_monitoring_models_endpoint(client: httpx.AsyncClient) -> None:
    await client.post("/api/v1/completions", json={"prompt": "Model A", "model": "mock-gpt-4o-mini"})
    await client.post("/api/v1/completions", json={"prompt": "Model B", "model": "mock-gpt-4o"})

    resp = await client.get("/api/v1/monitoring/models")
    assert resp.status_code == 200
    models = {item["model"]: item for item in resp.json()}
    assert models["mock-gpt-4o-mini"]["total_requests"] == 1
    assert models["mock-gpt-4o"]["total_requests"] == 1


async def test_opentelemetry_spans_and_prometheus_metrics_exposed(
    client: httpx.AsyncClient,
    test_settings,
) -> None:
    exporter = InMemorySpanExporter()
    tracer_provider = configure_tracing(test_settings)
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))

    resp = await client.post(
        "/api/v1/completions",
        json={"prompt": "Trace and metric check"},
    )
    assert resp.status_code == 200
    trace_id = resp.json()["trace_id"]

    spans = exporter.get_finished_spans()
    span_names = {s.name for s in spans}
    assert "api.request.received" in span_names
    assert "gateway.route" in span_names
    assert "gateway.provider.call" in span_names
    assert "db.write.persist_success" in span_names

    matching_trace_ids = {format(s.context.trace_id, "032x") for s in spans}
    assert trace_id in matching_trace_ids

    metrics_resp = await client.get("/metrics")
    assert metrics_resp.status_code == 200
    metrics_text = metrics_resp.text
    assert "request_count_total" in metrics_text
    assert "success_count_total" in metrics_text
    assert "request_latency_seconds_bucket" in metrics_text
    assert "token_usage_total" in metrics_text
    assert "cache_misses_total" in metrics_text
