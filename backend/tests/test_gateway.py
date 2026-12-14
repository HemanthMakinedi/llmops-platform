"""Tests for LLMGatewayService, ID generation, retries, exponential backoff, timeouts, and API."""

import uuid

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.gateway.errors import ProviderRateLimitError, ProviderTimeoutError
from app.gateway.service import (
    GatewayCommand,
    GatewayExecutionException,
    LLMGatewayService,
    generate_request_id,
    generate_trace_id,
)
from app.models.provider import Provider
from app.providers.base import BaseProvider, ProviderRequest, ProviderResult
from app.providers.mock_provider import MockProvider
from app.providers.registry import ProviderRegistry


def test_request_id_and_trace_id_generation() -> None:
    req_1 = generate_request_id()
    req_2 = generate_request_id()
    assert req_1 != req_2
    parsed = uuid.UUID(req_1)
    assert parsed.version == 4

    trace_1 = generate_trace_id()
    trace_2 = generate_trace_id()
    assert trace_1 != trace_2
    assert len(trace_1) == 32
    int(trace_1, 16)  # valid 128-bit hex string


async def test_gateway_retry_and_exponential_backoff(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    cfg = test_settings.model_copy(
        update={
            "gateway_max_retries": 3,
            "gateway_retry_backoff_base_seconds": 0.5,
            "gateway_retry_backoff_max_seconds": 1.5,
            "mock_provider_latency_ms": 0,
        }
    )
    recorded_sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        recorded_sleeps.append(delay)

    registry = ProviderRegistry(cfg, overrides={"mock": MockProvider(latency_ms=0)})
    gateway = LLMGatewayService(settings=cfg, registry=registry, sleep_fn=fake_sleep)

    ctx = await gateway.execute(
        db_session,
        GatewayCommand(
            prompt="Test backoff",
            simulate_fault="rate_limit",
            simulate_fail_attempts=3,
        ),
    )

    assert ctx.retry_count == 3
    assert len(recorded_sleeps) == 3
    expected_caps = [0.5, 1.0, 1.5]
    for delay, cap in zip(recorded_sleeps, expected_caps):
        assert cap * 0.5 <= delay <= cap
    assert ctx.result.provider == "mock"


async def test_gateway_exhausts_retries_and_preserves_ids(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    cfg = test_settings.model_copy(
        update={
            "gateway_max_retries": 2,
            "gateway_retry_backoff_base_seconds": 0.1,
            "mock_provider_latency_ms": 0,
        }
    )
    await db_session.execute(update(Provider).where(Provider.name == "mock").values(max_retries=2))
    await db_session.commit()

    recorded_sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        recorded_sleeps.append(delay)

    registry = ProviderRegistry(cfg, overrides={"mock": MockProvider(latency_ms=0)})
    gateway = LLMGatewayService(settings=cfg, registry=registry, sleep_fn=fake_sleep)

    with pytest.raises(GatewayExecutionException) as exc_info:
        await gateway.execute(
            db_session,
            GatewayCommand(prompt="Always fail", simulate_fault="rate_limit"),
        )

    err = exc_info.value
    assert isinstance(err.error, ProviderRateLimitError)
    assert err.retry_count == 2
    assert len(recorded_sleeps) == 2
    for delay, cap in zip(recorded_sleeps, [0.1, 0.2]):
        assert cap * 0.5 <= delay <= cap
    assert uuid.UUID(err.request_id).version == 4
    assert len(err.trace_id) == 32


async def test_gateway_enforces_real_timeout_with_asyncio_wait_for(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    class SlowMockProvider(BaseProvider):
        provider_name = "mock"

        async def generate(self, request: ProviderRequest) -> ProviderResult:
            import asyncio

            await asyncio.sleep(0.5)
            return ProviderResult(content="late", provider="mock", model=request.model)

    await db_session.execute(update(Provider).where(Provider.name == "mock").values(max_retries=1))
    await db_session.commit()

    recorded_sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        recorded_sleeps.append(delay)

    registry = ProviderRegistry(test_settings, overrides={"mock": SlowMockProvider()})
    gateway = LLMGatewayService(settings=test_settings, registry=registry, sleep_fn=fake_sleep)

    with pytest.raises(GatewayExecutionException) as exc_info:
        await gateway.execute(
            db_session,
            GatewayCommand(prompt="Too slow", timeout_seconds=0.05),
        )

    assert isinstance(exc_info.value.error, ProviderTimeoutError)
    assert exc_info.value.retry_count == 1
    assert len(recorded_sleeps) == 1


async def test_post_completions_endpoint_success_end_to_end(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/completions",
        json={
            "prompt": "Summarize observability in LLMOps",
            "provider": "mock",
            "model": "mock-gpt-4o-mini",
        },
    )
    assert response.status_code == 200
    data = response.json()

    assert uuid.UUID(data["request_id"]).version == 4
    assert len(data["trace_id"]) == 32
    assert response.headers["X-Request-ID"] == data["request_id"]
    assert response.headers["X-Trace-ID"] == data["trace_id"]
    assert data["provider"] == "mock"
    assert data["model"] == "mock-gpt-4o-mini"
    assert data["provider_request_id"].startswith("mock-req-")
    assert data["completion_status"] == "stop"
    assert data["response_source"] == "provider"
    assert data["status"] == "success"
    assert data["usage"]["status"] == "available"
    assert data["usage"]["total_tokens"] > 0
    assert data["latency_ms"] >= 0.0


async def test_post_completions_endpoint_unavailable_tokens(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/completions",
        json={
            "prompt": "No usage test",
            "simulate_no_usage": True,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["usage"]["status"] == "unavailable"
    assert data["usage"]["input_tokens"] is None
    assert data["usage"]["output_tokens"] is None
    assert data["usage"]["total_tokens"] is None


async def test_post_completions_endpoint_fault_simulation_returns_correlated_error(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    await db_session.execute(update(Provider).where(Provider.name == "mock").values(max_retries=0))
    await db_session.commit()

    response = await client.post(
        "/api/v1/completions",
        json={
            "prompt": "Trigger network error",
            "simulate_fault": "network_error",
        },
    )
    assert response.status_code == 502
    data = response.json()
    assert data["status"] == "error"
    assert data["error_type"] == "ProviderNetworkError"
    assert response.headers["X-Request-ID"] == data["request_id"]
    assert response.headers["X-Trace-ID"] == data["trace_id"]


async def test_post_completions_unknown_provider_returns_404(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/completions",
        json={
            "prompt": "Hello",
            "provider": "nonexistent-provider",
        },
    )
    assert response.status_code == 404
    data = response.json()
    assert data["error_type"] == "ProviderNotFoundError"
    assert "X-Request-ID" in response.headers
    assert "X-Trace-ID" in response.headers


async def test_post_completions_openai_compatible_end_to_end(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    from app.api.deps import get_db, get_settings
    from app.api.v1.gateway import get_provider_registry
    from app.main import create_app

    await db_session.execute(
        update(Provider)
        .where(Provider.name == "openai-compatible")
        .values(is_enabled=True)
    )
    await db_session.commit()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-e2e-1",
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Hello from OpenAI-compat"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 7, "completion_tokens": 5, "total_tokens": 12},
            },
        )

    cfg = test_settings.model_copy(
        update={
            "openai_compatible_enabled": True,
            "openai_compatible_api_key": "sk-test-1234567890",
        }
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        app = create_app()

        async def _override_db():
            yield db_session

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_settings] = lambda: cfg
        app.dependency_overrides[get_provider_registry] = lambda: ProviderRegistry(
            cfg, http_client=mock_http
        )

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as ac:
            resp = await ac.post(
                "/api/v1/completions",
                json={
                    "prompt": "Hello OpenAI",
                    "provider": "openai-compatible",
                    "model": "gpt-4o-mini",
                },
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "openai-compatible"
    assert body["provider_request_id"] == "chatcmpl-e2e-1"
    assert body["response"] == "Hello from OpenAI-compat"
    assert body["usage"] == {
        "input_tokens": 7,
        "output_tokens": 5,
        "total_tokens": 12,
        "status": "available",
    }


def test_completion_request_rejects_whitespace_only_prompt() -> None:
    from pydantic import ValidationError
    from app.schemas.gateway import CompletionRequest

    with pytest.raises(ValidationError):
        CompletionRequest(prompt="   \n\t")
