"""OpenAI-compatible HTTPX provider implementation."""

from typing import Any, Optional

import httpx

from app.gateway.errors import (
    ProviderConfigurationError,
    ProviderExecutionError,
    ProviderNetworkError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.providers.base import BaseProvider, ProviderRequest, ProviderResult, ProviderUsage


class OpenAICompatibleProvider(BaseProvider):
    """Provider adapter for OpenAI-compatible /chat/completions endpoints."""

    provider_name = "openai-compatible"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._external_client = http_client

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        """Send a chat completion request and normalize response into ProviderResult."""
        if not self.api_key:
            raise ProviderConfigurationError(
                "OPENAI_COMPATIBLE_API_KEY is not configured."
            )
        if not self.base_url:
            raise ProviderConfigurationError(
                "OPENAI_COMPATIBLE_BASE_URL is not configured."
            )

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": "user", "content": request.prompt}],
            "temperature": request.temperature,
        }
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens

        try:
            if self._external_client is not None:
                response = await self._external_client.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=request.timeout_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=request.timeout_seconds) as client:
                    response = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"OpenAI-compatible request timed out: {exc}") from exc
        except httpx.NetworkError as exc:
            raise ProviderNetworkError(f"Network error calling OpenAI-compatible API: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ProviderNetworkError(f"HTTP transport error: {exc}") from exc

        if response.status_code == 429:
            raise ProviderRateLimitError("OpenAI-compatible API returned 429 rate limit.")
        if 500 <= response.status_code < 600:
            raise ProviderExecutionError(
                f"OpenAI-compatible API server error ({response.status_code}).",
                status_code=502,
                is_retryable=True,
            )
        if response.status_code >= 400:
            detail = self._extract_error_message(response)
            raise ProviderExecutionError(
                f"OpenAI-compatible API rejected request ({response.status_code}): {detail}",
                status_code=response.status_code,
                is_retryable=False,
            )

        data = response.json()
        return self._normalize_response(data, request.model)

    def _normalize_response(self, data: dict[str, Any], requested_model: str) -> ProviderResult:
        choices = data.get("choices") or []
        if not choices or not isinstance(choices, list):
            raise ProviderExecutionError(
                "OpenAI-compatible response missing 'choices'.",
                status_code=502,
                is_retryable=False,
            )

        first_choice = choices[0] or {}
        message = first_choice.get("message") or {}
        content = message.get("content")
        if content is None:
            content = ""

        usage: Optional[ProviderUsage] = None
        raw_usage = data.get("usage")
        if isinstance(raw_usage, dict):
            prompt_tokens = raw_usage.get("prompt_tokens")
            completion_tokens = raw_usage.get("completion_tokens")
            total_tokens = raw_usage.get("total_tokens")
            if any(isinstance(v, int) for v in (prompt_tokens, completion_tokens, total_tokens)):
                usage = ProviderUsage(
                    input_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
                    output_tokens=completion_tokens if isinstance(completion_tokens, int) else None,
                    total_tokens=total_tokens if isinstance(total_tokens, int) else None,
                )

        return ProviderResult(
            content=str(content),
            provider=self.provider_name,
            model=str(data.get("model") or requested_model),
            provider_request_id=data.get("id"),
            completion_status=first_choice.get("finish_reason"),
            usage=usage,
            raw_metadata={"object": data.get("object")},
        )

    @staticmethod
    def _extract_error_message(response: httpx.Response) -> str:
        try:
            body = response.json()
            err = body.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])
            return str(body)
        except Exception:
            return response.text[:300]
