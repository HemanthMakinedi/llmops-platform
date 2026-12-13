"""Cost calculation, versioned DB pricing management, and SQL-aggregated spend analytics."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal, Optional

from sqlalchemy import and_, case, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utc_now
from app.models.audit_log import AuditLog
from app.models.llm_request import LLMRequest
from app.models.model import LLMModel
from app.models.pricing import ModelPricing
from app.models.provider import Provider
from app.observability.tracing import traced_span
from app.services.audit_service import AuditService

COST_QUANT = Decimal("0.00000001")
ONE_MILLION = Decimal("1000000")


def _to_decimal(value: object) -> Decimal:
    if value is None:
        return Decimal("0.00000000")
    return Decimal(str(value)).quantize(COST_QUANT, rounding=ROUND_HALF_UP)


def _date_bucket_expr(session: AsyncSession, period: Literal["daily", "monthly"]):
    """Return SQL date truncation expression compatible with SQLite and PostgreSQL."""
    dialect_name = session.bind.dialect.name if session.bind is not None else "sqlite"
    if dialect_name == "postgresql":
        fmt = "YYYY-MM-DD" if period == "daily" else "YYYY-MM"
        return func.to_char(func.timezone("UTC", LLMRequest.created_at), fmt)
    fmt = "%Y-%m-%d" if period == "daily" else "%Y-%m"
    return func.strftime(fmt, LLMRequest.created_at)


@dataclass(frozen=True)
class CostCalculationResult:
    """Calculated request cost breakdown; cost fields remain None when uncomputable."""

    input_cost: Optional[Decimal]
    output_cost: Optional[Decimal]
    estimated_cost: Optional[Decimal]
    currency: Optional[str]
    status: Literal["available", "unavailable", "unpriced"]


@dataclass(frozen=True)
class PricingEntryView:
    """Versioned pricing entry joined with provider and model names."""

    id: int
    provider: str
    model: str
    input_price_per_million: Decimal
    output_price_per_million: Decimal
    currency: str
    effective_date: datetime
    created_at: datetime


@dataclass(frozen=True)
class CostOverviewSummary:
    """Aggregate spend overview calculated strictly from persisted llm_requests."""

    label: str
    currency: str
    total_requests: int
    priced_requests: int
    unpriced_or_unavailable_requests: int
    total_input_cost: Decimal
    total_output_cost: Decimal
    total_estimated_cost: Decimal
    total_cache_cost_saved: Decimal
    avg_cost_per_request: Decimal
    input_tokens: int
    output_tokens: int
    total_tokens: int


class CostService:
    """Manages configurable versioned pricing and SQL-aggregated spend analytics."""

    def __init__(self, audit_service: Optional[AuditService] = None) -> None:
        self._audit = audit_service or AuditService()

    async def get_effective_pricing(
        self,
        session: AsyncSession,
        *,
        model_id: int,
        at_time: Optional[datetime] = None,
    ) -> Optional[ModelPricing]:
        """Return the latest ModelPricing row effective at or before `at_time`."""
        ref_time = at_time or utc_now()
        with traced_span("db.read.effective_pricing", attributes={"model_id": model_id}):
            stmt = (
                select(ModelPricing)
                .where(
                    ModelPricing.model_id == model_id,
                    ModelPricing.effective_date <= ref_time,
                )
                .order_by(ModelPricing.effective_date.desc(), ModelPricing.id.desc())
                .limit(1)
            )
            return await session.scalar(stmt)

    async def calculate_request_cost(
        self,
        session: AsyncSession,
        *,
        model_id: int,
        input_tokens: Optional[int],
        output_tokens: Optional[int],
        at_time: Optional[datetime] = None,
    ) -> CostCalculationResult:
        """Compute input, output, and total estimated cost; never fabricates missing tokens."""
        if input_tokens is None or output_tokens is None:
            return CostCalculationResult(
                input_cost=None,
                output_cost=None,
                estimated_cost=None,
                currency=None,
                status="unavailable",
            )

        pricing = await self.get_effective_pricing(
            session,
            model_id=model_id,
            at_time=at_time,
        )
        if pricing is None:
            return CostCalculationResult(
                input_cost=None,
                output_cost=None,
                estimated_cost=None,
                currency=None,
                status="unpriced",
            )

        in_cost = (
            (Decimal(input_tokens) / ONE_MILLION) * pricing.input_price_per_million
        ).quantize(COST_QUANT, rounding=ROUND_HALF_UP)
        out_cost = (
            (Decimal(output_tokens) / ONE_MILLION) * pricing.output_price_per_million
        ).quantize(COST_QUANT, rounding=ROUND_HALF_UP)
        total_cost = (in_cost + out_cost).quantize(COST_QUANT, rounding=ROUND_HALF_UP)

        return CostCalculationResult(
            input_cost=in_cost,
            output_cost=out_cost,
            estimated_cost=total_cost,
            currency=pricing.currency,
            status="available",
        )

    async def list_pricing(
        self,
        session: AsyncSession,
        *,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> list[PricingEntryView]:
        """List all configured versioned pricing entries ordered newest effective_date first."""
        stmt = (
            select(ModelPricing, LLMModel, Provider)
            .join(LLMModel, ModelPricing.model_id == LLMModel.id)
            .join(Provider, LLMModel.provider_id == Provider.id)
        )
        if provider:
            stmt = stmt.where(Provider.name == provider)
        if model:
            stmt = stmt.where(LLMModel.name == model)
        stmt = stmt.order_by(
            Provider.name.asc(),
            LLMModel.name.asc(),
            ModelPricing.effective_date.desc(),
            ModelPricing.id.desc(),
        )

        rows = (await session.execute(stmt)).all()
        return [
            PricingEntryView(
                id=pricing.id,
                provider=prov.name,
                model=mdl.name,
                input_price_per_million=pricing.input_price_per_million,
                output_price_per_million=pricing.output_price_per_million,
                currency=pricing.currency,
                effective_date=pricing.effective_date,
                created_at=pricing.created_at,
            )
            for pricing, mdl, prov in rows
        ]

    async def add_pricing_version(
        self,
        session: AsyncSession,
        *,
        provider_name: str,
        model_name: str,
        input_price_per_million: Decimal,
        output_price_per_million: Decimal,
        currency: str = "USD",
        effective_date: Optional[datetime] = None,
        actor: str = "admin",
    ) -> tuple[PricingEntryView, AuditLog]:
        """Insert a new versioned pricing rule and automatically write an immutable AuditLog."""
        row = (
            await session.execute(
                select(LLMModel, Provider)
                .join(Provider, LLMModel.provider_id == Provider.id)
                .where(Provider.name == provider_name, LLMModel.name == model_name)
            )
        ).first()
        if row is None:
            raise LookupError(f"Model '{model_name}' for provider '{provider_name}' not found.")

        model_row, provider_row = row
        eff_dt = effective_date or utc_now()

        prev_pricing = await session.scalar(
            select(ModelPricing)
            .where(ModelPricing.model_id == model_row.id)
            .order_by(ModelPricing.effective_date.desc(), ModelPricing.id.desc())
            .limit(1)
        )
        prev_payload = (
            {
                "input_price_per_million": str(prev_pricing.input_price_per_million),
                "output_price_per_million": str(prev_pricing.output_price_per_million),
                "currency": prev_pricing.currency,
                "effective_date": prev_pricing.effective_date.isoformat(),
            }
            if prev_pricing is not None
            else None
        )

        price_quant = Decimal("0.000001")
        in_price = input_price_per_million.quantize(price_quant, rounding=ROUND_HALF_UP)
        out_price = output_price_per_million.quantize(price_quant, rounding=ROUND_HALF_UP)

        new_pricing = ModelPricing(
            model_id=model_row.id,
            input_price_per_million=in_price,
            output_price_per_million=out_price,
            currency=currency.upper(),
            effective_date=eff_dt,
        )
        session.add(new_pricing)
        await session.flush()

        new_payload = {
            "pricing_id": new_pricing.id,
            "input_price_per_million": str(in_price),
            "output_price_per_million": str(out_price),
            "currency": new_pricing.currency,
            "effective_date": new_pricing.effective_date.isoformat(),
        }
        audit_entry = await self._audit.record_change(
            session,
            entity_type="pricing",
            entity_id=f"{provider_row.name}:{model_row.name}",
            change_type="update" if prev_pricing is not None else "create",
            actor=actor,
            previous_value=prev_payload,
            new_value=new_payload,
            commit=False,
        )

        await session.commit()
        await session.refresh(new_pricing)
        await session.refresh(audit_entry)

        return (
            PricingEntryView(
                id=new_pricing.id,
                provider=provider_row.name,
                model=model_row.name,
                input_price_per_million=new_pricing.input_price_per_million,
                output_price_per_million=new_pricing.output_price_per_million,
                currency=new_pricing.currency,
                effective_date=new_pricing.effective_date,
                created_at=new_pricing.created_at,
            ),
            audit_entry,
        )

    @staticmethod
    def _build_filters(
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> list:
        conditions = []
        if start_date is not None:
            conditions.append(LLMRequest.created_at >= start_date)
        if end_date is not None:
            conditions.append(LLMRequest.created_at <= end_date)
        if provider:
            conditions.append(LLMRequest.provider_name == provider)
        if model:
            conditions.append(LLMRequest.model_name == model)
        return conditions

    @staticmethod
    def _cost_agg_columns() -> tuple:
        """Reusable SQLAlchemy aggregate expressions excluding prompt/response columns."""
        # Preserve historical compatibility: cache hits never contribute to upstream spend or tokens.
        non_cache = LLMRequest.cache_hit.is_(False)
        priced_expr = func.sum(case((LLMRequest.estimated_cost.is_not(None), 1), else_=0))
        in_cost_expr = func.coalesce(
            func.sum(case((non_cache, func.coalesce(LLMRequest.input_cost, 0)), else_=0)), 0
        )
        out_cost_expr = func.coalesce(
            func.sum(case((non_cache, func.coalesce(LLMRequest.output_cost, 0)), else_=0)), 0
        )
        tot_cost_expr = func.coalesce(
            func.sum(case((non_cache, func.coalesce(LLMRequest.estimated_cost, 0)), else_=0)), 0
        )
        saved_cost_expr = func.coalesce(func.sum(func.coalesce(LLMRequest.cache_cost_saved, 0)), 0)
        in_tok_expr = func.coalesce(
            func.sum(case((non_cache, func.coalesce(LLMRequest.input_tokens, 0)), else_=0)), 0
        )
        out_tok_expr = func.coalesce(
            func.sum(case((non_cache, func.coalesce(LLMRequest.output_tokens, 0)), else_=0)), 0
        )
        tot_tok_expr = func.coalesce(
            func.sum(case((non_cache, func.coalesce(LLMRequest.total_tokens, 0)), else_=0)), 0
        )
        curr_count_expr = func.count(distinct(LLMRequest.currency))
        curr_min_expr = func.min(LLMRequest.currency)
        return (
            func.count(LLMRequest.id).label("request_count"),
            func.coalesce(priced_expr, 0).label("priced_requests"),
            in_cost_expr.label("input_cost"),
            out_cost_expr.label("output_cost"),
            tot_cost_expr.label("estimated_cost"),
            saved_cost_expr.label("cache_cost_saved"),
            in_tok_expr.label("input_tokens"),
            out_tok_expr.label("output_tokens"),
            tot_tok_expr.label("total_tokens"),
            curr_count_expr.label("currency_count"),
            curr_min_expr.label("currency_min"),
        )

    @staticmethod
    def _row_to_group_dict(row) -> dict:
        currency = row.currency_min if row.currency_count == 1 and row.currency_min else "USD"
        return {
            "request_count": int(row.request_count or 0),
            "priced_requests": int(row.priced_requests or 0),
            "input_cost": _to_decimal(row.input_cost),
            "output_cost": _to_decimal(row.output_cost),
            "estimated_cost": _to_decimal(row.estimated_cost),
            "cache_cost_saved": _to_decimal(row.cache_cost_saved),
            "input_tokens": int(row.input_tokens or 0),
            "output_tokens": int(row.output_tokens or 0),
            "total_tokens": int(row.total_tokens or 0),
            "currency": currency,
        }

    async def get_overview(
        self,
        session: AsyncSession,
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> CostOverviewSummary:
        """Compute total spend, cache savings, and token totals using SQL aggregation."""
        conditions = self._build_filters(
            start_date=start_date,
            end_date=end_date,
            provider=provider,
            model=model,
        )
        with traced_span("db.read.cost_overview"):
            stmt = select(*self._cost_agg_columns())
            if conditions:
                stmt = stmt.where(and_(*conditions))
            row = (await session.execute(stmt)).one()

        agg = self._row_to_group_dict(row)
        total_req = agg["request_count"]
        priced = agg["priced_requests"]
        avg_cost = (
            (agg["estimated_cost"] / Decimal(priced)).quantize(COST_QUANT, rounding=ROUND_HALF_UP)
            if priced > 0
            else Decimal("0.00000000")
        )
        return CostOverviewSummary(
            label="Estimated Cost",
            currency=agg["currency"],
            total_requests=total_req,
            priced_requests=priced,
            unpriced_or_unavailable_requests=total_req - priced,
            total_input_cost=agg["input_cost"],
            total_output_cost=agg["output_cost"],
            total_estimated_cost=agg["estimated_cost"],
            total_cache_cost_saved=agg["cache_cost_saved"],
            avg_cost_per_request=avg_cost,
            input_tokens=agg["input_tokens"],
            output_tokens=agg["output_tokens"],
            total_tokens=agg["total_tokens"],
        )

    async def get_daily_costs(
        self,
        session: AsyncSession,
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> list[dict]:
        """Aggregate persisted request costs by UTC day (YYYY-MM-DD) in SQL."""
        conditions = self._build_filters(
            start_date=start_date,
            end_date=end_date,
            provider=provider,
            model=model,
        )
        day_expr = _date_bucket_expr(session, "daily").label("bucket")
        with traced_span("db.read.cost_daily"):
            stmt = select(day_expr, *self._cost_agg_columns())
            if conditions:
                stmt = stmt.where(and_(*conditions))
            stmt = stmt.group_by(day_expr).order_by(day_expr.asc())
            rows = (await session.execute(stmt)).all()

        return [
            {"date": str(row.bucket), "label": "Estimated Cost", **self._row_to_group_dict(row)}
            for row in rows
        ]

    async def get_monthly_costs(
        self,
        session: AsyncSession,
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> list[dict]:
        """Aggregate persisted request costs by UTC month (YYYY-MM) in SQL."""
        conditions = self._build_filters(
            start_date=start_date,
            end_date=end_date,
            provider=provider,
            model=model,
        )
        month_expr = _date_bucket_expr(session, "monthly").label("bucket")
        with traced_span("db.read.cost_monthly"):
            stmt = select(month_expr, *self._cost_agg_columns())
            if conditions:
                stmt = stmt.where(and_(*conditions))
            stmt = stmt.group_by(month_expr).order_by(month_expr.asc())
            rows = (await session.execute(stmt)).all()

        return [
            {"month": str(row.bucket), "label": "Estimated Cost", **self._row_to_group_dict(row)}
            for row in rows
        ]

    async def get_provider_costs(
        self,
        session: AsyncSession,
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> list[dict]:
        """Aggregate persisted request costs grouped by provider in SQL."""
        conditions = self._build_filters(start_date=start_date, end_date=end_date)
        with traced_span("db.read.cost_providers"):
            stmt = select(LLMRequest.provider_name.label("provider"), *self._cost_agg_columns())
            if conditions:
                stmt = stmt.where(and_(*conditions))
            stmt = stmt.group_by(LLMRequest.provider_name).order_by(LLMRequest.provider_name.asc())
            rows = (await session.execute(stmt)).all()

        return [
            {"provider": row.provider, "label": "Estimated Cost", **self._row_to_group_dict(row)}
            for row in rows
        ]

    async def get_model_costs(
        self,
        session: AsyncSession,
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        provider: Optional[str] = None,
    ) -> list[dict]:
        """Aggregate persisted request costs grouped by provider and model in SQL."""
        conditions = self._build_filters(
            start_date=start_date,
            end_date=end_date,
            provider=provider,
        )
        with traced_span("db.read.cost_models"):
            stmt = select(
                LLMRequest.provider_name.label("provider"),
                LLMRequest.model_name.label("model"),
                *self._cost_agg_columns(),
            )
            if conditions:
                stmt = stmt.where(and_(*conditions))
            stmt = stmt.group_by(LLMRequest.provider_name, LLMRequest.model_name).order_by(
                LLMRequest.provider_name.asc(),
                LLMRequest.model_name.asc(),
            )
            rows = (await session.execute(stmt)).all()

        return [
            {
                "provider": row.provider,
                "model": row.model,
                "label": "Estimated Cost",
                **self._row_to_group_dict(row),
            }
            for row in rows
        ]
