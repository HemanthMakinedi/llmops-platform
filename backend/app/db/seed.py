"""Idempotent database seeding for default providers, models, and runtime config."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.model import LLMModel
from app.models.pricing import ModelPricing
from app.models.provider import Provider
from app.models.system_config import SystemConfig


async def seed_initial_data(session: AsyncSession, settings: Settings) -> None:
    """Ensure baseline providers, models, mock pricing, and runtime config exist."""
    mock_provider = await _get_or_create_provider(
        session=session,
        name="mock",
        provider_type="mock",
        base_url=None,
        is_enabled=settings.mock_provider_enabled,
        timeout_seconds=settings.gateway_timeout_seconds,
        max_retries=settings.gateway_max_retries,
    )

    openai_provider = await _get_or_create_provider(
        session=session,
        name="openai-compatible",
        provider_type="openai_compatible",
        base_url=settings.openai_compatible_base_url,
        is_enabled=settings.openai_compatible_enabled,
        timeout_seconds=settings.gateway_timeout_seconds,
        max_retries=settings.gateway_max_retries,
    )

    await _get_or_create_model(
        session=session,
        provider_id=openai_provider.id,
        name=settings.openai_compatible_default_model,
        display_name=settings.openai_compatible_default_model,
        context_window=128000,
    )

    mock_mini = await _get_or_create_model(
        session=session,
        provider_id=mock_provider.id,
        name="mock-gpt-4o-mini",
        display_name="Mock GPT-4o Mini",
        context_window=128000,
    )
    mock_full = await _get_or_create_model(
        session=session,
        provider_id=mock_provider.id,
        name="mock-gpt-4o",
        display_name="Mock GPT-4o",
        context_window=128000,
    )

    # Mock provider is strictly zero-cost execution.
    for model in (mock_mini, mock_full):
        await _ensure_zero_mock_pricing(session, model.id)

    # Seed non-sensitive runtime config defaults if absent.
    defaults = [
        (
            "gateway.timeout_seconds",
            settings.gateway_timeout_seconds,
            "float",
            "Default upstream provider timeout in seconds",
        ),
        (
            "gateway.max_retries",
            settings.gateway_max_retries,
            "int",
            "Maximum retry attempts for transient provider errors",
        ),
        (
            "logging.redact_prompts",
            settings.redact_prompts,
            "bool",
            "Redact prompt payloads before persisting logs",
        ),
        (
            "logging.redact_responses",
            settings.redact_responses,
            "bool",
            "Redact response payloads before persisting logs",
        ),
        (
            "cache.enabled",
            settings.redis_enabled,
            "bool",
            "Enable optional Redis caching layer",
        ),
    ]
    for key, value, value_type, description in defaults:
        existing = await session.scalar(select(SystemConfig).where(SystemConfig.key == key))
        if existing is None:
            session.add(
                SystemConfig(
                    key=key,
                    value=value,
                    value_type=value_type,
                    description=description,
                    is_sensitive=False,
                )
            )

    await session.commit()


async def _get_or_create_provider(
    session: AsyncSession,
    *,
    name: str,
    provider_type: str,
    base_url: str | None,
    is_enabled: bool,
    timeout_seconds: float,
    max_retries: int,
) -> Provider:
    provider = await session.scalar(select(Provider).where(Provider.name == name))
    if provider is None:
        provider = Provider(
            name=name,
            provider_type=provider_type,
            base_url=base_url,
            is_enabled=is_enabled,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        session.add(provider)
        await session.flush()
    return provider


async def _get_or_create_model(
    session: AsyncSession,
    *,
    provider_id: int,
    name: str,
    display_name: str,
    context_window: int,
) -> LLMModel:
    model = await session.scalar(
        select(LLMModel).where(
            LLMModel.provider_id == provider_id,
            LLMModel.name == name,
        )
    )
    if model is None:
        model = LLMModel(
            provider_id=provider_id,
            name=name,
            display_name=display_name,
            context_window=context_window,
            is_enabled=True,
        )
        session.add(model)
        await session.flush()
    return model


async def _ensure_zero_mock_pricing(session: AsyncSession, model_id: int) -> None:
    existing = await session.scalar(
        select(ModelPricing).where(ModelPricing.model_id == model_id)
    )
    if existing is None:
        session.add(
            ModelPricing(
                model_id=model_id,
                input_price_per_million=Decimal("0.000000"),
                output_price_per_million=Decimal("0.000000"),
                currency="USD",
            )
        )
