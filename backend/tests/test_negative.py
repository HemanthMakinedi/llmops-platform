"""Negative test suite covering invalid inputs, disabled providers, missing pricing, and missing usage."""

from collections.abc import AsyncGenerator

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_settings
from app.api.v1.gateway import get_provider_registry
from app.core.config import Settings
from app.main import create_app
from app.models.application_error import ApplicationError
from app.models.llm_request import LLMRequest
from app.models.provider import Provider
from app.providers.registry import ProviderRegistry


async def test_negative_invalid_provider_returns_404_and_persists_error(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    resp = await client.post(
        "/api/v1/completions",
        json={"prompt": "Hello", "provider": "invalid-provider"},
    )
    assert resp.status_code == 404
    body = resp.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert body["error_type"] == "ProviderNotFoundError"

    err_row = await db_session.scalar(
        select(ApplicationError).where(ApplicationError.request_id == body["request_id"])
    )
    assert err_row is not None
    assert err_row.error_code == "VALIDATION_ERROR"


async def test_negative_invalid_model_returns_404_and_persists_error(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    resp = await client.post(
        "/api/v1/completions",
        json={"prompt": "Hello", "provider": "mock", "model": "nonexistent-model-xyz"},
    )
    assert resp.status_code == 404
    body = resp.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert body["error_type"] == "ModelNotFoundError"

    req_row = await db_session.scalar(
        select(LLMRequest).where(LLMRequest.request_id == body["request_id"])
    )
    assert req_row is not None
    assert req_row.status == "error"
    assert req_row.error_code == "VALIDATION_ERROR"


async def test_negative_empty_prompt_returns_422_validation_error(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    resp = await client.post(
        "/api/v1/completions",
        json={"prompt": ""},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert "X-Request-ID" in resp.headers
    assert "X-Trace-ID" in resp.headers

    err_row = await db_session.scalar(
        select(ApplicationError).where(ApplicationError.request_id == body["request_id"])
    )
    assert err_row is not None
    assert err_row.error_code == "VALIDATION_ERROR"


async def test_negative_oversized_prompt_returns_422_validation_error(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    oversized = "x" * 100_001
    resp = await client.post(
        "/api/v1/completions",
        json={"prompt": oversized},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "VALIDATION_ERROR"

    req_row = await db_session.scalar(
        select(LLMRequest).where(LLMRequest.request_id == body["request_id"])
    )
    assert req_row is not None
    assert req_row.error_code == "VALIDATION_ERROR"


async def test_negative_disabled_provider_returns_400_and_persists(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    await db_session.execute(
        update(Provider).where(Provider.name == "mock").values(is_enabled=False)
    )
    await db_session.commit()

    resp = await client.post(
        "/api/v1/completions",
        json={"prompt": "Hello disabled provider", "provider": "mock"},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert body["error_type"] == "ProviderDisabledError"


async def test_negative_missing_pricing_leaves_cost_fields_null(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    await db_session.execute(
        update(Provider).where(Provider.name == "openai-compatible").values(is_enabled=True)
    )
    await db_session.commit()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-unpriced",
                "model": "gpt-4o-mini",
                "choices": [{"message": {"role": "assistant", "content": "Unpriced ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
            },
        )

    cfg = test_settings.model_copy(
        update={
            "openai_compatible_enabled": True,
            "openai_compatible_api_key": "sk-test-unpriced-1234567890",
        }
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        app = create_app()

        async def _override_db() -> AsyncGenerator[AsyncSession, None]:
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
                    "prompt": "Check unpriced model",
                    "provider": "openai-compatible",
                    "model": "gpt-4o-mini",
                },
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["usage"]["status"] == "available"
    assert body["usage"]["total_tokens"] == 30
    assert body["cost"]["status"] == "unpriced"
    assert body["cost"]["input_cost"] is None
    assert body["cost"]["output_cost"] is None
    assert body["cost"]["estimated_cost"] is None

    db_row = await db_session.scalar(
        select(LLMRequest).where(LLMRequest.request_id == body["request_id"])
    )
    assert db_row is not None
    assert db_row.input_cost is None
    assert db_row.output_cost is None
    assert db_row.estimated_cost is None


async def test_negative_missing_token_usage_leaves_tokens_and_cost_null(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    await db_session.execute(
        update(Provider).where(Provider.name == "openai-compatible").values(is_enabled=True)
    )
    await db_session.commit()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-no-usage",
                "model": "gpt-4o-mini",
                "choices": [{"message": {"role": "assistant", "content": "No usage"}, "finish_reason": "stop"}],
            },
        )

    cfg = test_settings.model_copy(
        update={
            "openai_compatible_enabled": True,
            "openai_compatible_api_key": "sk-test-nousage-1234567890",
        }
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        app = create_app()

        async def _override_db() -> AsyncGenerator[AsyncSession, None]:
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
                    "prompt": "No usage returned",
                    "provider": "openai-compatible",
                    "model": "gpt-4o-mini",
                },
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["usage"] == {
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "status": "unavailable",
    }
    assert body["cost"]["status"] == "unavailable"
    assert body["cost"]["estimated_cost"] is None

    db_row = await db_session.scalar(
        select(LLMRequest).where(LLMRequest.request_id == body["request_id"])
    )
    assert db_row is not None
    assert db_row.input_tokens is None
    assert db_row.output_tokens is None
    assert db_row.total_tokens is None
    assert db_row.estimated_cost is None
