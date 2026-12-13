"""Tests for Provider Abstraction, MockProvider fault simulation, and OpenAICompatibleProvider."""

import json

import httpx
import pytest

from app.gateway.errors import (
    ProviderConfigurationError,
    ProviderExecutionError,
    ProviderNetworkError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.providers.base import BaseProvider, ProviderRequest, ProviderResult
from app.providers.mock_provider import MockProvider
from app.providers.openai_provider import OpenAICompatibleProvider


async def test_mock_provider_success_returns_normalized_provider_result() -> None:
    provider = MockProvider(latency_ms=0)
    assert isinstance(provider, BaseProvider)

    result = await provider.generate(
        ProviderRequest(prompt="Explain LLMOps in one sentence", model="mock-gpt-4o-mini")
    )
    assert isinstance(result, ProviderResult)
    assert result.provider == "mock"
    assert result.model == "mock-gpt-4o-mini"
    assert result.provider_request_id is not None
    assert result.provider_request_id.startswith("mock-req-")
    assert result.completion_status == "stop"
    assert result.usage is not None
    assert result.usage.input_tokens == 5
    assert result.usage.output_tokens is not None and result.usage.output_tokens > 0
    assert result.usage.total_tokens == result.usage.input_tokens + result.usage.output_tokens


async def test_mock_provider_simulate_no_usage_returns_none() -> None:
    provider = MockProvider(latency_ms=0)
    result = await provider.generate(
        ProviderRequest(prompt="Hello", model="mock-gpt-4o-mini", simulate_no_usage=True)
    )
    assert result.usage is None


@pytest.mark.parametrize(
    ("fault", "expected_exc"),
    [
        ("timeout", ProviderTimeoutError),
        ("provider_error", ProviderExecutionError),
        ("network_error", ProviderNetworkError),
        ("rate_limit", ProviderRateLimitError),
    ],
)
async def test_mock_provider_fault_simulation(fault: str, expected_exc: type[Exception]) -> None:
    provider = MockProvider(latency_ms=0)
    with pytest.raises(expected_exc):
        await provider.generate(
            ProviderRequest(
                prompt="trigger fault",
                model="mock-gpt-4o-mini",
                simulate_fault=fault,  # type: ignore[arg-type]
            )
        )


async def test_mock_provider_transient_fail_then_succeed() -> None:
    provider = MockProvider(latency_ms=0)
    with pytest.raises(ProviderRateLimitError):
        await provider.generate(
            ProviderRequest(
                prompt="retry me",
                model="mock-gpt-4o-mini",
                simulate_fault="rate_limit",
                simulate_fail_attempts=2,
                attempt=1,
            )
        )

    result = await provider.generate(
        ProviderRequest(
            prompt="retry me",
            model="mock-gpt-4o-mini",
            simulate_fault="rate_limit",
            simulate_fail_attempts=2,
            attempt=3,
        )
    )
    assert isinstance(result, ProviderResult)
    assert result.completion_status == "stop"


async def test_openai_compatible_provider_normalizes_response_and_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://example.llm/v1/chat/completions")
        assert request.headers["Authorization"] == "Bearer test-secret-key"
        body = json.loads(request.content)
        assert body["model"] == "gpt-4o-mini"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-999",
                "object": "chat.completion",
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "OpenAI compatible hello"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 4,
                    "total_tokens": 15,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        provider = OpenAICompatibleProvider(
            base_url="https://example.llm/v1",
            api_key="test-secret-key",
            http_client=http_client,
        )
        result = await provider.generate(
            ProviderRequest(prompt="Hi", model="gpt-4o-mini")
        )

    assert isinstance(result, ProviderResult)
    assert result.provider == "openai-compatible"
    assert result.provider_request_id == "chatcmpl-999"
    assert result.content == "OpenAI compatible hello"
    assert result.completion_status == "stop"
    assert result.usage is not None
    assert result.usage.input_tokens == 11
    assert result.usage.output_tokens == 4
    assert result.usage.total_tokens == 15


async def test_openai_compatible_provider_omits_usage_without_fabricating() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-nousage",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "No usage returned"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        provider = OpenAICompatibleProvider(
            base_url="https://example.llm/v1",
            api_key="test-secret-key",
            http_client=http_client,
        )
        result = await provider.generate(
            ProviderRequest(prompt="Hi", model="gpt-4o-mini")
        )

    assert result.usage is None


async def test_openai_compatible_provider_requires_api_key() -> None:
    provider = OpenAICompatibleProvider(base_url="https://example.llm/v1", api_key="")
    with pytest.raises(ProviderConfigurationError):
        await provider.generate(ProviderRequest(prompt="Hi", model="gpt-4o-mini"))


@pytest.mark.parametrize(
    ("status_code", "expected_exc", "retryable"),
    [
        (429, ProviderRateLimitError, True),
        (503, ProviderExecutionError, True),
        (400, ProviderExecutionError, False),
    ],
)
async def test_openai_compatible_http_error_mapping(
    status_code: int,
    expected_exc: type[Exception],
    retryable: bool,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"error": {"message": "upstream err"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        provider = OpenAICompatibleProvider(
            base_url="https://example.llm/v1",
            api_key="test-key",
            http_client=http_client,
        )
        with pytest.raises(expected_exc) as exc_info:
            await provider.generate(ProviderRequest(prompt="Hi", model="gpt-4o-mini"))
        assert exc_info.value.is_retryable is retryable  # type: ignore[attr-defined]


async def test_openai_compatible_timeout_and_network_errors() -> None:
    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    def network_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)) as client_to:
        provider = OpenAICompatibleProvider(
            base_url="https://example.llm/v1",
            api_key="test-key",
            http_client=client_to,
        )
        with pytest.raises(ProviderTimeoutError):
            await provider.generate(ProviderRequest(prompt="Hi", model="gpt-4o-mini"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(network_handler)) as client_net:
        provider = OpenAICompatibleProvider(
            base_url="https://example.llm/v1",
            api_key="test-key",
            http_client=client_net,
        )
        with pytest.raises(ProviderNetworkError):
            await provider.generate(ProviderRequest(prompt="Hi", model="gpt-4o-mini"))
