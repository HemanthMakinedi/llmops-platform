"""Tests covering all 5 staff-review production-readiness priority fixes."""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_settings
from app.api.v1.gateway import get_gateway_cache, get_provider_registry
from app.api.v1.monitoring import get_monitoring_cache
from app.core.config import Settings
from app.core.security import REDACTED_VALUE, sanitize_mapping, scrub_secrets
from app.gateway.service import GatewayCommand, LLMGatewayService
from app.main import create_app
from app.models.llm_request import LLMRequest
from app.models.model import LLMModel
from app.models.provider import Provider
from app.observability.metrics import MetricsCollector
from app.providers.mock_provider import MockProvider
from app.providers.openai_provider import OpenAICompatibleProvider
from app.providers.registry import ProviderRegistry
from app.services.cache_service import CacheService
from app.services.cost_service import CostService
from app.services.logging_service import LoggingService
from app.services.monitoring_service import MonitoringService


class FakeAsyncRedis:
    """Minimal async Redis fake."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None):
        self.store[key] = value
        return True

    async def aclose(self) -> None:
        return None


async def test_priority1_cache_hit_zero_cost_zero_tokens_and_prometheus_not_double_counted(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    """Verify cache hits store actual_cost=0, tokens=0, cache_cost_saved>0, and skip upstream metrics."""
    cfg = test_settings.model_copy(update={"redis_enabled": True})
    fake_redis = FakeAsyncRedis()
    collector = MetricsCollector()
    cache = CacheService(settings=cfg, metrics=collector, redis_client=fake_redis)

    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    from app.api.v1.gateway import get_logging_service

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_gateway_cache] = lambda: cache
    app.dependency_overrides[get_monitoring_cache] = lambda: cache
    app.dependency_overrides[get_logging_service] = lambda: LoggingService(
        settings=cfg, metrics=collector
    )
    from app.api.v1.gateway import get_gateway_service

    app.dependency_overrides[get_gateway_service] = lambda: LLMGatewayService(
        settings=cfg,
        registry=ProviderRegistry(cfg),
        cache_service=cache,
        metrics=collector,
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as ac:
        # Configure non-zero pricing for mock:mock-gpt-4o-mini
        p_resp = await ac.post(
            "/api/v1/cost/pricing",
            json={
                "provider": "mock",
                "model": "mock-gpt-4o-mini",
                "input_price_per_million": "10.00",
                "output_price_per_million": "20.00",
                "currency": "USD",
            },
        )
        assert p_resp.status_code == 201

        r1 = await ac.post(
            "/api/v1/completions",
            json={"prompt": "Cache accounting test prompt", "temperature": 0.0},
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["response_source"] == "provider"
        assert b1["usage"]["total_tokens"] > 0
        upstream_cost = Decimal(b1["cost"]["estimated_cost"])
        assert upstream_cost > Decimal("0")
        assert b1["cost"]["cache_cost_saved"] is None

        # Second identical request hits cache
        r2 = await ac.post(
            "/api/v1/completions",
            json={"prompt": "Cache accounting test prompt", "temperature": 0.0},
        )
        assert r2.status_code == 200
        b2 = r2.json()
        assert b2["response_source"] == "cache"
        assert b2["usage"]["input_tokens"] == 0
        assert b2["usage"]["output_tokens"] == 0
        assert b2["usage"]["total_tokens"] == 0
        assert Decimal(b2["cost"]["estimated_cost"]) == Decimal("0")
        assert Decimal(b2["cost"]["cache_cost_saved"]) == upstream_cost

        # Cost & Monitoring endpoints must NOT double-bill cached hit
        cost_ov = (await ac.get("/api/v1/cost/overview")).json()
        assert Decimal(cost_ov["total_estimated_cost"]) == upstream_cost
        assert Decimal(cost_ov["total_cache_cost_saved"]) == upstream_cost
        assert cost_ov["total_tokens"] == b1["usage"]["total_tokens"]

        mon_ov = (await ac.get("/api/v1/monitoring/overview")).json()
        assert mon_ov["total_requests"] == 2
        assert mon_ov["total_tokens"] == b1["usage"]["total_tokens"]

    # Prometheus counters: token_usage & estimated_cost recorded ONLY for r1; cache_cost_saved for r2
    prom_text = collector.export_latest().decode("utf-8")
    assert (
        f'token_usage_total{{model="mock-gpt-4o-mini",provider="mock",token_type="total"}} {float(b1["usage"]["total_tokens"])}'
        in prom_text
    )
    assert (
        f'estimated_cost_total{{currency="USD",model="mock-gpt-4o-mini",provider="mock"}} {float(upstream_cost)}'
        in prom_text
    )
    assert (
        f'cache_cost_saved_total{{currency="USD",model="mock-gpt-4o-mini",provider="mock"}} {float(upstream_cost)}'
        in prom_text
    )

    # Historical compatibility: pre-fix cache_hit=True row with estimated_cost=99 is excluded from spend/tokens
    prov = await db_session.scalar(select(Provider).where(Provider.name == "mock"))
    mdl = await db_session.scalar(select(LLMModel).where(LLMModel.name == "mock-gpt-4o-mini"))
    legacy_row = LLMRequest(
        request_id=str(uuid.uuid4()),
        trace_id="f" * 32,
        provider_id=prov.id,
        model_id=mdl.id,
        provider_name="mock",
        model_name="mock-gpt-4o-mini",
        prompt="legacy cached row",
        response="cached resp",
        input_tokens=500,
        output_tokens=500,
        total_tokens=1000,
        latency_ms=1.0,
        retry_count=0,
        cache_hit=True,
        status="success",
        response_source="cache",
        input_cost=Decimal("5.0"),
        output_cost=Decimal("5.0"),
        estimated_cost=Decimal("10.0"),
        cache_cost_saved=None,
        currency="USD",
    )
    db_session.add(legacy_row)
    await db_session.commit()

    ov_after_legacy = await CostService().get_overview(db_session)
    assert ov_after_legacy.total_estimated_cost == upstream_cost
    assert ov_after_legacy.total_tokens == b1["usage"]["total_tokens"]


async def test_priority2_monitoring_and_cost_sql_queries_never_load_prompt_or_response(
    db_session: AsyncSession,
) -> None:
    """Verify MonitoringService and CostService execute SQL aggregations without loading prompt/response."""
    prov = await db_session.scalar(select(Provider).where(Provider.name == "mock"))
    mdl = await db_session.scalar(select(LLMModel).where(LLMModel.name == "mock-gpt-4o-mini"))
    db_session.add(
        LLMRequest(
            request_id=str(uuid.uuid4()),
            trace_id="1" * 32,
            provider_id=prov.id,
            model_id=mdl.id,
            provider_name="mock",
            model_name="mock-gpt-4o-mini",
            prompt="SENSITIVE_LARGE_PROMPT_SHOULD_NOT_BE_SELECTED",
            response="SENSITIVE_LARGE_RESPONSE_SHOULD_NOT_BE_SELECTED",
            input_tokens=12,
            output_tokens=18,
            total_tokens=30,
            latency_ms=25.0,
            retry_count=0,
            cache_hit=False,
            status="success",
            response_source="provider",
            input_cost=Decimal("0.001"),
            output_cost=Decimal("0.002"),
            estimated_cost=Decimal("0.003"),
            currency="USD",
        )
    )
    await db_session.commit()

    executed_sql: list[str] = []
    sync_engine = db_session.bind.sync_engine

    def _capture_sql(_conn, _cursor, statement, _parameters, _context, _executemany) -> None:
        executed_sql.append(statement)

    event.listen(sync_engine, "before_cursor_execute", _capture_sql)
    try:
        mon = MonitoringService()
        await mon.get_overview(db_session)
        await mon.get_provider_health(db_session)
        await mon.get_model_breakdown(db_session)
        await mon.get_trends(db_session, granularity="daily")

        cost = CostService()
        await cost.get_overview(db_session)
        await cost.get_daily_costs(db_session)
        await cost.get_monthly_costs(db_session)
        await cost.get_provider_costs(db_session)
        await cost.get_model_costs(db_session)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _capture_sql)

    assert len(executed_sql) > 0
    for sql in executed_sql:
        assert "llm_requests.prompt" not in sql
        assert "llm_requests.response" not in sql


async def test_priority3_shared_lifespan_http_pool_reused_and_closed_cleanly(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    """Verify FastAPI lifespan creates a shared AsyncClient on app.state, reuses it, and closes cleanly."""
    app = create_app()
    assert app.state.http_client is None

    async with app.router.lifespan_context(app):
        shared_client = app.state.http_client
        assert isinstance(shared_client, httpx.AsyncClient)
        assert shared_client.is_closed is False

        # Verify OpenAICompatibleProvider resolved via ProviderRegistry receives shared client
        registry = ProviderRegistry(test_settings, http_client=shared_client)
        adapter = registry.get("openai_compatible")
        assert isinstance(adapter, OpenAICompatibleProvider)
        assert adapter._external_client is shared_client

    assert shared_client.is_closed is True
    assert app.state.http_client is None


def test_priority4_recursive_secret_scrubbing_across_nested_collections() -> None:
    """Verify sanitize_mapping & scrub_secrets handle dict/list/tuple/set and expanded patterns."""
    payload = {
        "input_tokens": 42,
        "output_tokens": 18,
        "api_key": "raw-api-key",
        "headers": [
            {"Authorization": "Bearer secret_bearer_987"},
            ("nested_password", "password=SuperSecretPass123"),
        ],
        "tokens_tuple": (
            "token=inline_tok_555",
            {"client_secret": "cs-xyz"},
        ),
        "secret_set": {
            "AIzaSyDummyGoogleKey1234567890abcd",
            "ghp_DummyGitHubToken1234567890abcdef",
            "AKIAIOSFODNN7EXAMPLE",
            "xoxb-12345678901-abcdefghij",
            "sk-ant-1234567890abcdef",
        },
        "clean_note": "no secrets here",
    }

    sanitized = sanitize_mapping(payload)
    # Telemetry token counts remain intact
    assert sanitized["input_tokens"] == 42
    assert sanitized["output_tokens"] == 18
    assert sanitized["api_key"] == REDACTED_VALUE

    # Nested list & dict inside list
    assert sanitized["headers"][0]["Authorization"] == REDACTED_VALUE
    assert "SuperSecretPass123" not in sanitized["headers"][1][1]

    # Tuple recursion
    assert "inline_tok_555" not in sanitized["tokens_tuple"][0]
    assert sanitized["tokens_tuple"][1]["client_secret"] == REDACTED_VALUE

    # Set recursion & expanded credential formats
    joined_set = " ".join(sanitized["secret_set"])
    for raw_secret in (
        "AIzaSyDummyGoogleKey",
        "ghp_DummyGitHubToken",
        "AKIAIOSFODNN7EXAMPLE",
        "xoxb-12345678901",
        "sk-ant-1234567890abcdef",
    ):
        assert raw_secret not in joined_set

    assert "secret_val" not in scrub_secrets("url?api_key=secret_val&password='pw_val'")


async def test_priority5_retry_jitter_is_bounded_and_randomized(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    """Verify retry delays use randomized jitter bounded within [0.5 * cap, cap]."""
    cfg = test_settings.model_copy(
        update={
            "gateway_max_retries": 3,
            "gateway_retry_backoff_base_seconds": 0.4,
            "gateway_retry_backoff_max_seconds": 1.0,
            "mock_provider_latency_ms": 0,
        }
    )

    gw = LLMGatewayService(
        settings=cfg,
        registry=ProviderRegistry(cfg, overrides={"mock": MockProvider(latency_ms=0)}),
    )

    samples_attempt_0 = [gw.calculate_backoff(0) for _ in range(15)]
    samples_attempt_2 = [gw.calculate_backoff(2) for _ in range(15)]

    # Attempt 0 cap = 0.4 -> [0.2, 0.4]
    assert all(0.2 <= d <= 0.4 for d in samples_attempt_0)
    # Attempt 2 cap = min(1.6, 1.0) = 1.0 -> [0.5, 1.0]
    assert all(0.5 <= d <= 1.0 for d in samples_attempt_2)
    # Randomized jitter produces multiple distinct values
    assert len(set(samples_attempt_0)) > 1
    assert len(set(samples_attempt_2)) > 1
