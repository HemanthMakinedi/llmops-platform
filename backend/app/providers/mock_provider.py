"""Deterministic offline MockProvider with configurable fault simulation."""

import asyncio
import hashlib
from typing import Optional

from app.gateway.errors import (
    ProviderExecutionError,
    ProviderNetworkError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.providers.base import (
    BaseProvider,
    FaultSimulationType,
    ProviderRequest,
    ProviderResult,
    ProviderUsage,
)


class MockProvider(BaseProvider):
    """Zero-cost deterministic provider for local development and unit testing."""

    provider_name = "mock"

    def __init__(
        self,
        *,
        latency_ms: int = 0,
        default_fault: Optional[FaultSimulationType] = None,
        fail_attempts: int = 0,
    ) -> None:
        self.latency_ms = max(0, latency_ms)
        self.default_fault = default_fault
        self.fail_attempts = max(0, fail_attempts)

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        """Generate a deterministic mock completion or raise a simulated fault."""
        sleep_override = request.metadata.get("sleep_seconds")
        if isinstance(sleep_override, (int, float)) and sleep_override > 0:
            await asyncio.sleep(float(sleep_override))
        elif self.latency_ms > 0:
            await asyncio.sleep(self.latency_ms / 1000.0)

        fault = request.simulate_fault or self.default_fault
        fail_limit = (
            request.simulate_fail_attempts
            if request.simulate_fail_attempts > 0
            else self.fail_attempts
        )

        if fault is not None or fail_limit > 0:
            should_fail = fail_limit == 0 or request.attempt <= fail_limit
            if should_fail:
                self._raise_fault(fault or "provider_error", request.attempt)

        digest = hashlib.sha256(f"{request.model}:{request.prompt}".encode("utf-8")).hexdigest()[:12]
        content = f"[mock:{request.model}] Echo response for: {request.prompt}"

        usage: Optional[ProviderUsage] = None
        if not request.simulate_no_usage:
            input_tokens = max(1, len(request.prompt.split()))
            output_tokens = max(1, len(content.split()))
            usage = ProviderUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
            )

        return ProviderResult(
            content=content,
            provider=self.provider_name,
            model=request.model,
            provider_request_id=f"mock-req-{digest}",
            completion_status="stop",
            usage=usage,
            raw_metadata={"simulated": True, "attempt": request.attempt},
        )

    @staticmethod
    def _raise_fault(fault: FaultSimulationType, attempt: int) -> None:
        if fault == "timeout":
            raise ProviderTimeoutError(f"Simulated timeout fault on attempt {attempt}.")
        if fault == "network_error":
            raise ProviderNetworkError(f"Simulated network error fault on attempt {attempt}.")
        if fault == "rate_limit":
            raise ProviderRateLimitError(f"Simulated rate limit (429) fault on attempt {attempt}.")
        raise ProviderExecutionError(
            f"Simulated provider error fault on attempt {attempt}.",
            status_code=502,
            is_retryable=True,
        )
