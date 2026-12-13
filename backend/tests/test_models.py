"""Tests for ORM schema, seeded data, config, and secret redaction."""

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import apply_redaction, sanitize_mapping, scrub_secrets
from app.models import (
    ApplicationError,
    AuditLog,
    LLMModel,
    LLMRequest,
    ModelPricing,
    Provider,
    SystemConfig,
    UsageMetric,
)


async def test_all_expected_tables_created(db_session: AsyncSession) -> None:
    conn = await db_session.connection()
    table_names = await conn.run_sync(lambda sync_conn: set(inspect(sync_conn).get_table_names()))
    expected = {
        "providers",
        "models",
        "model_pricing",
        "llm_requests",
        "application_errors",
        "usage_metrics",
        "audit_logs",
        "system_config",
    }
    assert expected.issubset(table_names)


async def test_seed_creates_providers_models_and_system_config(db_session: AsyncSession) -> None:
    mock_provider = await db_session.scalar(select(Provider).where(Provider.name == "mock"))
    assert mock_provider is not None
    assert mock_provider.is_enabled is True

    mock_model = await db_session.scalar(
        select(LLMModel).where(LLMModel.name == "mock-gpt-4o-mini")
    )
    assert mock_model is not None

    pricing = await db_session.scalar(
        select(ModelPricing).where(ModelPricing.model_id == mock_model.id)
    )
    assert pricing is not None
    assert pricing.input_price_per_million == 0
    assert pricing.output_price_per_million == 0

    timeout_cfg = await db_session.scalar(
        select(SystemConfig).where(SystemConfig.key == "gateway.timeout_seconds")
    )
    assert timeout_cfg is not None
    assert timeout_cfg.value == 30.0


async def test_llm_request_supports_new_fields_and_nullable_tokens(
    db_session: AsyncSession,
) -> None:
    provider = await db_session.scalar(select(Provider).where(Provider.name == "mock"))
    model = await db_session.scalar(select(LLMModel).where(LLMModel.name == "mock-gpt-4o-mini"))
    assert provider is not None
    assert model is not None

    req_id = str(uuid.uuid4())
    record = LLMRequest(
        request_id=req_id,
        trace_id="0123456789abcdef0123456789abcdef",
        provider_request_id="prov-req-123",
        provider_id=provider.id,
        model_id=model.id,
        provider_name=provider.name,
        model_name=model.name,
        prompt="Hello",
        response="World",
        input_tokens=None,
        output_tokens=None,
        total_tokens=None,
        latency_ms=12.5,
        retry_count=0,
        cache_hit=False,
        status="success",
        completion_status="stop",
        response_source="provider",
        estimated_cost=None,
        currency="USD",
    )
    db_session.add(record)
    await db_session.flush()

    err = ApplicationError(
        request_id=req_id,
        trace_id=record.trace_id,
        provider_request_id="prov-req-123",
        layer="provider",
        error_code="RATE_LIMIT",
        error_type="RateLimitError",
        error_message="Transient 429",
        is_retryable=True,
    )
    audit = AuditLog(
        entity_type="system_config",
        entity_id="gateway.timeout_seconds",
        change_type="update",
        actor="admin",
        previous_value={"value": 30.0},
        new_value={"value": 45.0},
    )
    usage = UsageMetric(
        bucket_start=datetime.now(timezone.utc),
        bucket_granularity="hourly",
        provider_id=provider.id,
        model_id=model.id,
        total_requests=1,
        success_count=1,
        failure_count=0,
    )
    db_session.add_all([err, audit, usage])
    await db_session.commit()

    fetched = await db_session.scalar(
        select(LLMRequest).where(LLMRequest.request_id == req_id)
    )
    assert fetched is not None
    assert fetched.provider_request_id == "prov-req-123"
    assert fetched.completion_status == "stop"
    assert fetched.response_source == "provider"
    assert fetched.input_tokens is None
    assert fetched.estimated_cost is None


async def test_unique_request_id_enforced(db_session: AsyncSession) -> None:
    provider = await db_session.scalar(select(Provider).where(Provider.name == "mock"))
    model = await db_session.scalar(select(LLMModel).where(LLMModel.name == "mock-gpt-4o-mini"))
    assert provider is not None
    assert model is not None

    duplicate_id = str(uuid.uuid4())
    for _ in range(2):
        db_session.add(
            LLMRequest(
                request_id=duplicate_id,
                trace_id="abcdefabcdefabcdefabcdefabcdefab",
                provider_id=provider.id,
                model_id=model.id,
                provider_name=provider.name,
                model_name=model.name,
                prompt="Test",
                latency_ms=5.0,
                status="success",
                response_source="provider",
            )
        )
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


def test_secret_scrubbing_and_redaction() -> None:
    assert "[REDACTED]" in scrub_secrets("Authorization: Bearer secret-token-123")
    assert "[REDACTED_KEY]" in scrub_secrets("Key is sk-abc1234567890xyz")
    assert apply_redaction("sensitive prompt", True) == "[REDACTED]"
    sanitized = sanitize_mapping({"api_key": "sk-1234567890abcd", "provider": "mock"})
    assert sanitized["api_key"] == "[REDACTED]"
    assert sanitized["provider"] == "mock"
