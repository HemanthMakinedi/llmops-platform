"""Pydantic schemas for cost analytics and configurable versioned model pricing."""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class CostOverviewResponse(BaseModel):
    """Aggregate estimated spend summary."""

    label: str = "Estimated Cost"
    currency: str
    total_requests: int
    priced_requests: int
    unpriced_or_unavailable_requests: int
    total_input_cost: Decimal
    total_output_cost: Decimal
    total_estimated_cost: Decimal
    total_cache_cost_saved: Decimal = Decimal("0.00000000")
    avg_cost_per_request: Decimal
    input_tokens: int
    output_tokens: int
    total_tokens: int


class DailyCostItem(BaseModel):
    """Daily spend bucket."""

    date: str
    label: str = "Estimated Cost"
    request_count: int
    priced_requests: int
    input_cost: Decimal
    output_cost: Decimal
    estimated_cost: Decimal
    cache_cost_saved: Decimal = Decimal("0.00000000")
    input_tokens: int
    output_tokens: int
    total_tokens: int
    currency: str


class MonthlyCostItem(BaseModel):
    """Monthly spend bucket."""

    month: str
    label: str = "Estimated Cost"
    request_count: int
    priced_requests: int
    input_cost: Decimal
    output_cost: Decimal
    estimated_cost: Decimal
    cache_cost_saved: Decimal = Decimal("0.00000000")
    input_tokens: int
    output_tokens: int
    total_tokens: int
    currency: str


class ProviderCostItem(BaseModel):
    """Cost breakdown by provider."""

    provider: str
    label: str = "Estimated Cost"
    request_count: int
    priced_requests: int
    input_cost: Decimal
    output_cost: Decimal
    estimated_cost: Decimal
    cache_cost_saved: Decimal = Decimal("0.00000000")
    input_tokens: int
    output_tokens: int
    total_tokens: int
    currency: str


class ModelCostItem(BaseModel):
    """Cost breakdown by model."""

    provider: str
    model: str
    label: str = "Estimated Cost"
    request_count: int
    priced_requests: int
    input_cost: Decimal
    output_cost: Decimal
    estimated_cost: Decimal
    cache_cost_saved: Decimal = Decimal("0.00000000")
    input_tokens: int
    output_tokens: int
    total_tokens: int
    currency: str


class ModelPricingItem(BaseModel):
    """Serialized versioned model pricing rule."""

    id: int
    provider: str
    model: str
    input_price_per_million: Decimal
    output_price_per_million: Decimal
    currency: str
    effective_date: datetime
    created_at: datetime


class ModelPricingCreateRequest(BaseModel):
    """Payload for adding a new versioned pricing rule."""

    provider: str = Field(..., min_length=1, max_length=64)
    model: str = Field(..., min_length=1, max_length=128)
    input_price_per_million: Decimal = Field(..., ge=Decimal("0"))
    output_price_per_million: Decimal = Field(..., ge=Decimal("0"))
    currency: str = Field(default="USD", min_length=3, max_length=8)
    effective_date: Optional[datetime] = None
    actor: str = Field(default="admin", min_length=1, max_length=128)
