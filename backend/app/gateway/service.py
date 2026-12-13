"""LLM Gateway service handling ID generation, tracing, caching, retries, and timeouts."""

import asyncio
import random
import time
import uuid
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from opentelemetry import trace as otel_trace
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.gateway.errors import (
    GatewayError,
    ModelNotFoundError,
    ProviderDisabledError,
    ProviderNotFoundError,
    ProviderTimeoutError,
)
from app.models.model import LLMModel
from app.models.provider import Provider
from app.observability.metrics import MetricsCollector, get_metrics_collector
from app.observability.tracing import traced_span
from app.providers.base import FaultSimulationType, ProviderRequest, ProviderResult
from app.providers.registry import ProviderRegistry
from app.services.cache_service import CacheService

SleepCallable = Callable[[float], Awaitable[None]]
JitterCallable = Callable[[float, float], float]


def generate_request_id() -> str:
    """Generate a globally unique UUIDv4 Request ID."""
    return str(uuid.uuid4())


def generate_trace_id() -> str:
    """Return active OpenTelemetry 32-hex Trace ID or generate a W3C-compatible 128-bit hex ID."""
    span = otel_trace.get_current_span()
    span_ctx = span.get_span_context() if span is not None else None
    if span_ctx is not None and span_ctx.is_valid and span_ctx.trace_id != 0:
        return format(span_ctx.trace_id, "032x")
    return uuid.uuid4().hex


@dataclass(frozen=True)
class GatewayCommand:
    """Input command passed from API layer to LLMGatewayService."""

    prompt: str
    provider: Optional[str] = None
    model: Optional[str] = None
    temperature: float = 0.7
    max_tokens: Optional[int] = None
    timeout_seconds: Optional[float] = None
    use_cache: bool = True
    simulate_fault: Optional[FaultSimulationType] = None
    simulate_fail_attempts: int = 0
    simulate_no_usage: bool = False


@dataclass(frozen=True)
class GatewayExecutionContext:
    """Normalized execution output from the gateway."""

    request_id: str
    trace_id: str
    provider_id: int
    model_id: int
    provider_name: str
    model_name: str
    result: ProviderResult
    latency_ms: float
    retry_count: int
    response_source: str = "provider"


class GatewayExecutionException(Exception):
    """Wraps a GatewayError with correlated request_id, trace_id, latency, and retry count."""

    def __init__(
        self,
        error: GatewayError,
        *,
        request_id: str,
        trace_id: str,
        latency_ms: float,
        retry_count: int,
        provider_id: Optional[int] = None,
        model_id: Optional[int] = None,
        provider_name: Optional[str] = None,
        model_name: Optional[str] = None,
        provider_request_id: Optional[str] = None,
    ) -> None:
        super().__init__(error.message)
        self.error = error
        self.request_id = request_id
        self.trace_id = trace_id
        self.latency_ms = latency_ms
        self.retry_count = retry_count
        self.provider_id = provider_id
        self.model_id = model_id
        self.provider_name = provider_name
        self.model_name = model_name
        self.provider_request_id = provider_request_id


class LLMGatewayService:
    """Centralized provider-independent gateway orchestrating LLM calls."""

    def __init__(
        self,
        *,
        settings: Settings,
        registry: ProviderRegistry,
        cache_service: Optional[CacheService] = None,
        metrics: Optional[MetricsCollector] = None,
        sleep_fn: SleepCallable = asyncio.sleep,
        jitter_fn: JitterCallable = random.uniform,
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._cache = cache_service
        self._metrics = metrics or get_metrics_collector()
        self._sleep = sleep_fn
        self._jitter = jitter_fn

    def calculate_backoff(self, retry_index: int) -> float:
        """Compute bounded exponential backoff with equal jitter for the 0-based retry index."""
        raw_delay = self._settings.gateway_retry_backoff_base_seconds * (2**retry_index)
        capped_delay = float(min(raw_delay, self._settings.gateway_retry_backoff_max_seconds))
        lower_bound = capped_delay * 0.5
        return float(round(self._jitter(lower_bound, capped_delay), 6))

    async def execute(
        self,
        session: AsyncSession,
        command: GatewayCommand,
    ) -> GatewayExecutionContext:
        """Validate provider/model, check optional cache, apply retries/timeouts, and trace."""
        request_id = generate_request_id()
        trace_id = generate_trace_id()
        start_time = time.perf_counter()
        retry_state = {"count": 0}

        provider_name = command.provider or self._settings.default_provider
        model_name = command.model or self._settings.default_model
        provider_row: Optional[Provider] = None
        model_row: Optional[LLMModel] = None

        with traced_span(
            "gateway.route",
            attributes={
                "llmops.request_id": request_id,
                "llmops.provider": provider_name,
                "llmops.model": model_name,
            },
        ):
            try:
                provider_row, model_row = await self._resolve_provider_and_model(
                    session=session,
                    provider_name=provider_name,
                    model_name=command.model,
                )
                adapter = self._registry.get(
                    provider_row.provider_type,
                    base_url=provider_row.base_url,
                )

                # Optional Redis cache lookup (also tracks misses even when Redis is disabled)
                cache_eligible = (
                    self._cache is not None
                    and command.use_cache
                    and command.simulate_fault is None
                    and command.simulate_fail_attempts == 0
                    and not command.simulate_no_usage
                )
                cache_key: Optional[str] = None
                if cache_eligible and self._cache is not None:
                    cache_key = self._cache.build_completion_key(
                        provider=provider_row.name,
                        model=model_row.name,
                        prompt=command.prompt,
                        temperature=command.temperature,
                        max_tokens=command.max_tokens,
                    )
                    with traced_span("gateway.cache.lookup"):
                        cached_result = await self._cache.get_completion(cache_key)
                    if cached_result is not None:
                        latency_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
                        return GatewayExecutionContext(
                            request_id=request_id,
                            trace_id=trace_id,
                            provider_id=provider_row.id,
                            model_id=model_row.id,
                            provider_name=provider_row.name,
                            model_name=model_row.name,
                            result=cached_result,
                            latency_ms=latency_ms,
                            retry_count=0,
                            response_source="cache",
                        )

                timeout_seconds = (
                    command.timeout_seconds
                    if command.timeout_seconds is not None
                    else provider_row.timeout_seconds
                )
                max_retries = (
                    provider_row.max_retries
                    if provider_row.max_retries is not None
                    else self._settings.gateway_max_retries
                )

                is_mock = provider_row.provider_type == "mock"
                result = await self._execute_with_retries(
                    adapter=adapter,
                    command=command,
                    provider_name=provider_row.name,
                    model_name=model_row.name,
                    timeout_seconds=timeout_seconds,
                    max_retries=max_retries,
                    allow_fault_simulation=is_mock,
                    retry_state=retry_state,
                )

                if cache_eligible and cache_key is not None and self._cache is not None:
                    await self._cache.set_completion(cache_key, result)

                latency_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
                return GatewayExecutionContext(
                    request_id=request_id,
                    trace_id=trace_id,
                    provider_id=provider_row.id,
                    model_id=model_row.id,
                    provider_name=provider_row.name,
                    model_name=model_row.name,
                    result=result,
                    latency_ms=latency_ms,
                    retry_count=retry_state["count"],
                    response_source="provider",
                )
            except GatewayError as exc:
                latency_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
                raise GatewayExecutionException(
                    exc,
                    request_id=request_id,
                    trace_id=trace_id,
                    latency_ms=latency_ms,
                    retry_count=retry_state["count"],
                    provider_id=provider_row.id if provider_row is not None else None,
                    model_id=model_row.id if model_row is not None else None,
                    provider_name=provider_row.name if provider_row is not None else provider_name,
                    model_name=model_row.name if model_row is not None else model_name,
                ) from exc

    async def _resolve_provider_and_model(
        self,
        *,
        session: AsyncSession,
        provider_name: str,
        model_name: Optional[str],
    ) -> tuple[Provider, LLMModel]:
        with traced_span("db.read.resolve_provider_model"):
            provider_row = await session.scalar(
                select(Provider).where(Provider.name == provider_name)
            )
            if provider_row is None:
                raise ProviderNotFoundError(provider_name)
            if not provider_row.is_enabled:
                raise ProviderDisabledError(provider_name)

            resolved_model_name = model_name or self._default_model_for_provider(provider_row)
            model_row = await session.scalar(
                select(LLMModel).where(
                    LLMModel.provider_id == provider_row.id,
                    LLMModel.name == resolved_model_name,
                    LLMModel.is_enabled.is_(True),
                )
            )
            if model_row is None:
                raise ModelNotFoundError(provider_name, resolved_model_name)

            return provider_row, model_row

    def _default_model_for_provider(self, provider: Provider) -> str:
        if provider.provider_type == "openai_compatible":
            return self._settings.openai_compatible_default_model
        return self._settings.default_model

    async def _execute_with_retries(
        self,
        *,
        adapter,
        command: GatewayCommand,
        provider_name: str,
        model_name: str,
        timeout_seconds: float,
        max_retries: int,
        allow_fault_simulation: bool,
        retry_state: dict[str, int],
    ) -> ProviderResult:
        for attempt in range(1, max_retries + 2):
            provider_request = ProviderRequest(
                prompt=command.prompt,
                model=model_name,
                temperature=command.temperature,
                max_tokens=command.max_tokens,
                timeout_seconds=timeout_seconds,
                simulate_fault=command.simulate_fault if allow_fault_simulation else None,
                simulate_fail_attempts=(
                    command.simulate_fail_attempts if allow_fault_simulation else 0
                ),
                simulate_no_usage=command.simulate_no_usage if allow_fault_simulation else False,
                attempt=attempt,
            )

            try:
                with traced_span(
                    "gateway.provider.call",
                    attributes={
                        "llmops.provider": provider_name,
                        "llmops.model": model_name,
                        "llmops.attempt": attempt,
                    },
                ):
                    return await asyncio.wait_for(
                        adapter.generate(provider_request),
                        timeout=timeout_seconds,
                    )
            except asyncio.TimeoutError as exc:
                err: GatewayError = ProviderTimeoutError(
                    f"Request exceeded gateway timeout of {timeout_seconds}s."
                )
                self._metrics.record_provider_error(
                    provider=provider_name,
                    error_code=err.error_code.value,
                )
                if attempt <= max_retries and err.is_retryable:
                    delay = self.calculate_backoff(retry_state["count"])
                    with traced_span(
                        "gateway.retry",
                        attributes={"llmops.attempt": attempt, "llmops.backoff_seconds": delay},
                    ):
                        await self._sleep(delay)
                    retry_state["count"] += 1
                    continue
                raise err from exc
            except GatewayError as exc:
                self._metrics.record_provider_error(
                    provider=provider_name,
                    error_code=exc.error_code.value,
                )
                if exc.is_retryable and attempt <= max_retries:
                    delay = self.calculate_backoff(retry_state["count"])
                    with traced_span(
                        "gateway.retry",
                        attributes={
                            "llmops.attempt": attempt,
                            "llmops.backoff_seconds": delay,
                            "llmops.error_code": exc.error_code.value,
                        },
                    ):
                        await self._sleep(delay)
                    retry_state["count"] += 1
                    continue
                raise
