"""Cost tracking analytics and configurable versioned pricing endpoints."""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.cost import (
    CostOverviewResponse,
    DailyCostItem,
    ModelCostItem,
    ModelPricingCreateRequest,
    ModelPricingItem,
    MonthlyCostItem,
    ProviderCostItem,
)
from app.services.cost_service import CostService

router = APIRouter(prefix="/cost", tags=["Cost Tracking"])


def get_cost_service() -> CostService:
    """Dependency returning CostService."""
    return CostService()


@router.get("/overview", response_model=CostOverviewResponse)
async def get_cost_overview(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    provider: Optional[str] = Query(default=None, max_length=64),
    model: Optional[str] = Query(default=None, max_length=128),
    db: AsyncSession = Depends(get_db),
    cost_service: CostService = Depends(get_cost_service),
) -> CostOverviewResponse:
    """Return total estimated spend, input/output cost split, and per-request average."""
    summary = await cost_service.get_overview(
        db,
        start_date=start_date,
        end_date=end_date,
        provider=provider,
        model=model,
    )
    return CostOverviewResponse(
        label=summary.label,
        currency=summary.currency,
        total_requests=summary.total_requests,
        priced_requests=summary.priced_requests,
        unpriced_or_unavailable_requests=summary.unpriced_or_unavailable_requests,
        total_input_cost=summary.total_input_cost,
        total_output_cost=summary.total_output_cost,
        total_estimated_cost=summary.total_estimated_cost,
        total_cache_cost_saved=summary.total_cache_cost_saved,
        avg_cost_per_request=summary.avg_cost_per_request,
        input_tokens=summary.input_tokens,
        output_tokens=summary.output_tokens,
        total_tokens=summary.total_tokens,
    )


@router.get("/daily", response_model=List[DailyCostItem])
async def get_daily_cost_breakdown(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    provider: Optional[str] = Query(default=None, max_length=64),
    model: Optional[str] = Query(default=None, max_length=128),
    db: AsyncSession = Depends(get_db),
    cost_service: CostService = Depends(get_cost_service),
) -> List[DailyCostItem]:
    """Return daily estimated spend buckets."""
    items = await cost_service.get_daily_costs(
        db,
        start_date=start_date,
        end_date=end_date,
        provider=provider,
        model=model,
    )
    return [DailyCostItem(**item) for item in items]


@router.get("/monthly", response_model=List[MonthlyCostItem])
async def get_monthly_cost_breakdown(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    provider: Optional[str] = Query(default=None, max_length=64),
    model: Optional[str] = Query(default=None, max_length=128),
    db: AsyncSession = Depends(get_db),
    cost_service: CostService = Depends(get_cost_service),
) -> List[MonthlyCostItem]:
    """Return monthly estimated spend buckets."""
    items = await cost_service.get_monthly_costs(
        db,
        start_date=start_date,
        end_date=end_date,
        provider=provider,
        model=model,
    )
    return [MonthlyCostItem(**item) for item in items]


@router.get("/providers", response_model=List[ProviderCostItem])
async def get_provider_cost_breakdown(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    cost_service: CostService = Depends(get_cost_service),
) -> List[ProviderCostItem]:
    """Return estimated spend grouped by provider."""
    items = await cost_service.get_provider_costs(
        db,
        start_date=start_date,
        end_date=end_date,
    )
    return [ProviderCostItem(**item) for item in items]


@router.get("/models", response_model=List[ModelCostItem])
async def get_model_cost_breakdown(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    provider: Optional[str] = Query(default=None, max_length=64),
    db: AsyncSession = Depends(get_db),
    cost_service: CostService = Depends(get_cost_service),
) -> List[ModelCostItem]:
    """Return estimated spend grouped by model."""
    items = await cost_service.get_model_costs(
        db,
        start_date=start_date,
        end_date=end_date,
        provider=provider,
    )
    return [ModelCostItem(**item) for item in items]


@router.get("/pricing", response_model=List[ModelPricingItem])
async def list_model_pricing(
    provider: Optional[str] = Query(default=None, max_length=64),
    model: Optional[str] = Query(default=None, max_length=128),
    db: AsyncSession = Depends(get_db),
    cost_service: CostService = Depends(get_cost_service),
) -> List[ModelPricingItem]:
    """List versioned pricing entries configured in the database."""
    entries = await cost_service.list_pricing(db, provider=provider, model=model)
    return [
        ModelPricingItem(
            id=e.id,
            provider=e.provider,
            model=e.model,
            input_price_per_million=e.input_price_per_million,
            output_price_per_million=e.output_price_per_million,
            currency=e.currency,
            effective_date=e.effective_date,
            created_at=e.created_at,
        )
        for e in entries
    ]


@router.post("/pricing", response_model=ModelPricingItem, status_code=status.HTTP_201_CREATED)
async def create_model_pricing(
    payload: ModelPricingCreateRequest,
    db: AsyncSession = Depends(get_db),
    cost_service: CostService = Depends(get_cost_service),
) -> ModelPricingItem:
    """Create a new versioned pricing rule and automatically record an immutable audit log."""
    try:
        entry, _ = await cost_service.add_pricing_version(
            db,
            provider_name=payload.provider,
            model_name=payload.model,
            input_price_per_million=payload.input_price_per_million,
            output_price_per_million=payload.output_price_per_million,
            currency=payload.currency,
            effective_date=payload.effective_date,
            actor=payload.actor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return ModelPricingItem(
        id=entry.id,
        provider=entry.provider,
        model=entry.model,
        input_price_per_million=entry.input_price_per_million,
        output_price_per_million=entry.output_price_per_million,
        currency=entry.currency,
        effective_date=entry.effective_date,
        created_at=entry.created_at,
    )
