"""Structured logging, database request/error persistence, and search/filtering service."""

import logging
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.security import apply_redaction, scrub_secrets
from app.gateway.service import GatewayExecutionContext
from app.models.application_error import ApplicationError
from app.models.llm_request import LLMRequest
from app.models.system_config import SystemConfig
from app.observability.metrics import MetricsCollector, get_metrics_collector
from app.observability.tracing import traced_span

logger = logging.getLogger("app.requests")


class LoggingService:
    """Persists requests and errors, applies redaction, and emits structured JSON logs."""

    def __init__(
        self,
        settings: Settings,
        metrics: Optional[MetricsCollector] = None,
    ) -> None:
        self._settings = settings
        self._metrics = metrics or get_metrics_collector()

    async def _resolve_redaction_flags(self, session: AsyncSession) -> tuple[bool, bool]:
        """Resolve effective prompt/response redaction flags from system_config or settings."""
        redact_prompts = self._settings.redact_prompts
        redact_responses = self._settings.redact_responses

        rows = (
            await session.scalars(
                select(SystemConfig).where(
                    SystemConfig.key.in_(
                        ("logging.redact_prompts", "logging.redact_responses")
                    )
                )
            )
        ).all()
        for row in rows:
            if row.key == "logging.redact_prompts" and isinstance(row.value, bool):
                redact_prompts = row.value
            elif row.key == "logging.redact_responses" and isinstance(row.value, bool):
                redact_responses = row.value

        return redact_prompts, redact_responses

    async def persist_success(
        self,
        session: AsyncSession,
        *,
        ctx: GatewayExecutionContext,
        prompt: str,
        input_cost: Optional[Decimal] = None,
        output_cost: Optional[Decimal] = None,
        estimated_cost: Optional[Decimal] = None,
        cache_cost_saved: Optional[Decimal] = None,
        currency: Optional[str] = None,
    ) -> LLMRequest:
        """Persist a completed LLM request and emit a structured JSON log event."""
        redact_prompts, redact_responses = await self._resolve_redaction_flags(session)

        safe_prompt = apply_redaction(prompt, redact_prompts) or ""
        safe_response = apply_redaction(ctx.result.content, redact_responses)

        is_cache_hit = ctx.response_source == "cache"
        usage = ctx.result.usage
        stored_in_tokens = 0 if is_cache_hit else (usage.input_tokens if usage else None)
        stored_out_tokens = 0 if is_cache_hit else (usage.output_tokens if usage else None)
        stored_total_tokens = 0 if is_cache_hit else (usage.total_tokens if usage else None)

        record = LLMRequest(
            request_id=ctx.request_id,
            trace_id=ctx.trace_id,
            provider_request_id=ctx.result.provider_request_id,
            provider_id=ctx.provider_id,
            model_id=ctx.model_id,
            provider_name=ctx.provider_name,
            model_name=ctx.model_name,
            prompt=safe_prompt,
            response=safe_response,
            input_tokens=stored_in_tokens,
            output_tokens=stored_out_tokens,
            total_tokens=stored_total_tokens,
            latency_ms=ctx.latency_ms,
            retry_count=ctx.retry_count,
            cache_hit=is_cache_hit,
            status="success",
            completion_status=ctx.result.completion_status or "stop",
            response_source=ctx.response_source,
            error_code=None,
            error_message=None,
            input_cost=input_cost,
            output_cost=output_cost,
            estimated_cost=estimated_cost,
            cache_cost_saved=cache_cost_saved,
            currency=currency,
        )
        with traced_span(
            "db.write.persist_success",
            attributes={"llmops.request_id": ctx.request_id, "llmops.provider": ctx.provider_name},
        ):
            session.add(record)
            await session.commit()
            await session.refresh(record)

        self._metrics.record_success(
            provider=record.provider_name,
            model=record.model_name,
            latency_ms=record.latency_ms,
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            total_tokens=record.total_tokens,
            estimated_cost_amount=float(estimated_cost) if estimated_cost is not None else None,
            cache_cost_saved_amount=(
                float(cache_cost_saved) if cache_cost_saved is not None else None
            ),
            currency=currency,
            response_source=record.response_source,
        )

        logger.info(
            "LLM request completed",
            extra={
                "request_id": record.request_id,
                "trace_id": record.trace_id,
                "provider_request_id": record.provider_request_id,
                "provider": record.provider_name,
                "model": record.model_name,
                "status": record.status,
                "completion_status": record.completion_status,
                "response_source": record.response_source,
                "latency_ms": record.latency_ms,
                "retry_count": record.retry_count,
                "input_tokens": record.input_tokens,
                "output_tokens": record.output_tokens,
                "total_tokens": record.total_tokens,
                "estimated_cost": str(record.estimated_cost) if record.estimated_cost is not None else None,
                "cache_cost_saved": (
                    str(record.cache_cost_saved) if record.cache_cost_saved is not None else None
                ),
                "currency": record.currency,
            },
        )
        return record

    async def persist_failure(
        self,
        session: AsyncSession,
        *,
        request_id: str,
        trace_id: str,
        provider_request_id: Optional[str],
        provider_id: Optional[int],
        model_id: Optional[int],
        provider_name: str,
        model_name: str,
        prompt: str,
        latency_ms: float,
        retry_count: int,
        error_code: str,
        error_type: str,
        error_message: str,
        layer: str,
        is_retryable: bool,
        response_source: str = "provider",
    ) -> tuple[LLMRequest, ApplicationError]:
        """Persist a failed LLM request and its linked ApplicationError record."""
        redact_prompts, _ = await self._resolve_redaction_flags(session)
        safe_prompt = apply_redaction(prompt, redact_prompts) or ""
        safe_error_message = scrub_secrets(error_message)
        status_value = "timeout" if error_code == "TIMEOUT" else "error"

        req_record = LLMRequest(
            request_id=request_id,
            trace_id=trace_id,
            provider_request_id=provider_request_id,
            provider_id=provider_id,
            model_id=model_id,
            provider_name=provider_name,
            model_name=model_name,
            prompt=safe_prompt,
            response=None,
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            latency_ms=latency_ms,
            retry_count=retry_count,
            cache_hit=False,
            status=status_value,
            completion_status=status_value,
            response_source=response_source,
            error_code=error_code,
            error_message=safe_error_message,
            estimated_cost=None,
            currency=None,
        )
        with traced_span(
            "db.write.persist_failure",
            attributes={"llmops.request_id": request_id, "llmops.error_code": error_code},
        ):
            session.add(req_record)
            await session.flush()

            err_record = ApplicationError(
                request_id=request_id,
                trace_id=trace_id,
                provider_request_id=provider_request_id,
                layer=layer,
                error_code=error_code,
                error_type=error_type,
                error_message=safe_error_message,
                is_retryable=is_retryable,
            )
            session.add(err_record)
            await session.commit()
            await session.refresh(req_record)
            await session.refresh(err_record)

        self._metrics.record_failure(
            provider=req_record.provider_name,
            model=req_record.model_name,
            status=req_record.status,
            error_code=error_code,
            latency_ms=req_record.latency_ms,
        )

        logger.error(
            "LLM request failed",
            extra={
                "request_id": req_record.request_id,
                "trace_id": req_record.trace_id,
                "provider_request_id": req_record.provider_request_id,
                "provider": req_record.provider_name,
                "model": req_record.model_name,
                "status": req_record.status,
                "completion_status": req_record.completion_status,
                "response_source": req_record.response_source,
                "error_code": error_code,
                "error_type": error_type,
                "error_message": safe_error_message,
                "latency_ms": req_record.latency_ms,
                "retry_count": req_record.retry_count,
            },
        )
        return req_record, err_record

    async def get_by_request_id(
        self,
        session: AsyncSession,
        request_id: str,
    ) -> Optional[LLMRequest]:
        """Look up a persisted request and its associated application errors by Request ID."""
        with traced_span("db.read.get_request", attributes={"llmops.request_id": request_id}):
            stmt = (
                select(LLMRequest)
                .options(selectinload(LLMRequest.errors))
                .where(LLMRequest.request_id == request_id)
            )
            return await session.scalar(stmt)

    async def list_requests(
        self,
        session: AsyncSession,
        *,
        search: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        status: Optional[str] = None,
        error_code: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[LLMRequest], int]:
        """Search and paginate persisted LLM request logs."""
        conditions = []
        if search:
            term = f"%{search.strip()}%"
            conditions.append(
                or_(
                    LLMRequest.request_id.ilike(term),
                    LLMRequest.trace_id.ilike(term),
                    LLMRequest.provider_request_id.ilike(term),
                    LLMRequest.prompt.ilike(term),
                    LLMRequest.response.ilike(term),
                    LLMRequest.error_message.ilike(term),
                )
            )
        if provider:
            conditions.append(LLMRequest.provider_name == provider)
        if model:
            conditions.append(LLMRequest.model_name == model)
        if status:
            conditions.append(LLMRequest.status == status)
        if error_code:
            conditions.append(LLMRequest.error_code == error_code)
        if start_date:
            conditions.append(LLMRequest.created_at >= start_date)
        if end_date:
            conditions.append(LLMRequest.created_at <= end_date)

        count_stmt = select(func.count(LLMRequest.id))
        if conditions:
            count_stmt = count_stmt.where(*conditions)
        total = int((await session.scalar(count_stmt)) or 0)

        offset = (page - 1) * page_size
        query_stmt = (
            select(LLMRequest)
            .options(selectinload(LLMRequest.errors))
            .where(*conditions)
            .order_by(LLMRequest.created_at.desc(), LLMRequest.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        items = list((await session.scalars(query_stmt)).all())
        return items, total
