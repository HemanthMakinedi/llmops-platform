"""LLM Gateway completion API endpoints."""

from decimal import Decimal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Settings, get_db, get_settings
from app.gateway.service import (
    GatewayCommand,
    GatewayExecutionException,
    LLMGatewayService,
)
from app.providers.registry import ProviderRegistry
from app.schemas.gateway import (
    CompletionRequest,
    CompletionResponse,
    EstimatedCostResponse,
    TokenUsageResponse,
)
from app.services.cache_service import CacheService, get_cache_service
from app.services.cost_service import CostService
from app.services.logging_service import LoggingService

router = APIRouter(tags=["Gateway"])


def get_provider_registry(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> ProviderRegistry:
    """Dependency returning the configured ProviderRegistry using shared HTTP pool when present."""
    shared_http = getattr(request.app.state, "http_client", None)
    return ProviderRegistry(settings=settings, http_client=shared_http)


def get_gateway_cache(settings: Settings = Depends(get_settings)) -> CacheService:
    """Dependency returning the CacheService singleton."""
    return get_cache_service(settings=settings)


def get_gateway_service(
    settings: Settings = Depends(get_settings),
    registry: ProviderRegistry = Depends(get_provider_registry),
    cache_service: CacheService = Depends(get_gateway_cache),
) -> LLMGatewayService:
    """Dependency returning an LLMGatewayService instance."""
    return LLMGatewayService(
        settings=settings,
        registry=registry,
        cache_service=cache_service,
    )


def get_logging_service(settings: Settings = Depends(get_settings)) -> LoggingService:
    """Dependency returning LoggingService."""
    return LoggingService(settings=settings)


def get_cost_service() -> CostService:
    """Dependency returning CostService."""
    return CostService()


@router.post("/completions", response_model=CompletionResponse)
async def create_completion(
    payload: CompletionRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    gateway: LLMGatewayService = Depends(get_gateway_service),
    logging_service: LoggingService = Depends(get_logging_service),
    cost_service: CostService = Depends(get_cost_service),
):
    """Submit a prompt to the LLM Gateway, persist request/error logs, and return normalized output."""
    command = GatewayCommand(
        prompt=payload.prompt,
        provider=payload.provider,
        model=payload.model,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
        timeout_seconds=payload.timeout_seconds,
        use_cache=payload.use_cache,
        simulate_fault=payload.simulate_fault,
        simulate_fail_attempts=payload.simulate_fail_attempts,
        simulate_no_usage=payload.simulate_no_usage,
    )

    try:
        ctx = await gateway.execute(db, command)
    except GatewayExecutionException as exc:
        await logging_service.persist_failure(
            db,
            request_id=exc.request_id,
            trace_id=exc.trace_id,
            provider_request_id=exc.provider_request_id,
            provider_id=exc.provider_id,
            model_id=exc.model_id,
            provider_name=exc.provider_name or (payload.provider or "unknown"),
            model_name=exc.model_name or (payload.model or "unknown"),
            prompt=payload.prompt,
            latency_ms=exc.latency_ms,
            retry_count=exc.retry_count,
            error_code=exc.error.error_code.value,
            error_type=exc.error.error_type,
            error_message=exc.error.message,
            layer=exc.error.layer,
            is_retryable=exc.error.is_retryable,
        )
        headers = {
            "X-Request-ID": exc.request_id,
            "X-Trace-ID": exc.trace_id,
        }
        return JSONResponse(
            status_code=exc.error.status_code,
            headers=headers,
            content={
                "detail": exc.error.message,
                "error_code": exc.error.error_code.value,
                "error_type": exc.error.error_type,
                "request_id": exc.request_id,
                "trace_id": exc.trace_id,
                "provider_request_id": exc.provider_request_id,
                "latency_ms": exc.latency_ms,
                "retry_count": exc.retry_count,
                "status": "error",
            },
        )

    raw_usage = ctx.result.usage
    upstream_cost_calc = await cost_service.calculate_request_cost(
        db,
        model_id=ctx.model_id,
        input_tokens=raw_usage.input_tokens if raw_usage else None,
        output_tokens=raw_usage.output_tokens if raw_usage else None,
    )

    is_cache_hit = ctx.response_source == "cache"
    zero_cost = Decimal("0.00000000")
    if is_cache_hit:
        actual_in_cost = zero_cost
        actual_out_cost = zero_cost
        actual_est_cost = zero_cost
        cache_cost_saved = upstream_cost_calc.estimated_cost
    else:
        actual_in_cost = upstream_cost_calc.input_cost
        actual_out_cost = upstream_cost_calc.output_cost
        actual_est_cost = upstream_cost_calc.estimated_cost
        cache_cost_saved = None

    await logging_service.persist_success(
        db,
        ctx=ctx,
        prompt=payload.prompt,
        input_cost=actual_in_cost,
        output_cost=actual_out_cost,
        estimated_cost=actual_est_cost,
        cache_cost_saved=cache_cost_saved,
        currency=upstream_cost_calc.currency,
    )

    response.headers["X-Request-ID"] = ctx.request_id
    response.headers["X-Trace-ID"] = ctx.trace_id

    if is_cache_hit:
        usage = TokenUsageResponse(
            input_tokens=0,
            output_tokens=0,
            total_tokens=0,
            status="available",
        )
    elif raw_usage is None:
        usage = TokenUsageResponse(status="unavailable")
    else:
        usage = TokenUsageResponse(
            input_tokens=raw_usage.input_tokens,
            output_tokens=raw_usage.output_tokens,
            total_tokens=raw_usage.total_tokens,
            status="available",
        )

    return CompletionResponse(
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        provider_request_id=ctx.result.provider_request_id,
        provider=ctx.provider_name,
        model=ctx.model_name,
        response=ctx.result.content,
        completion_status=ctx.result.completion_status,
        response_source=ctx.response_source,
        usage=usage,
        cost=EstimatedCostResponse(
            input_cost=actual_in_cost,
            output_cost=actual_out_cost,
            estimated_cost=actual_est_cost,
            cache_cost_saved=cache_cost_saved,
            currency=upstream_cost_calc.currency,
            label="Estimated Cost",
            status=upstream_cost_calc.status,
        ),
        latency_ms=ctx.latency_ms,
        retry_count=ctx.retry_count,
        status="success",
    )
