"""Pydantic schemas for monitoring overview, provider health, trends, and cache stats."""

from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel


class CacheStatsSchema(BaseModel):
    """Cache hits, misses, and hit ratio telemetry."""

    enabled: bool
    backend: str
    cache_hits: int
    cache_misses: int
    cache_hit_ratio: float


class MonitoringOverviewResponse(BaseModel):
    """Aggregated monitoring KPIs computed from actual persisted requests."""

    total_requests: int
    successful_requests: int
    failed_requests: int
    success_rate_percent: float
    failure_rate_percent: float

    avg_latency_ms: float
    min_latency_ms: float
    max_latency_ms: float
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float

    total_retries: int
    retried_requests: int
    retry_frequency_percent: float
    timeout_count: int
    timeout_frequency_percent: float
    error_count: int
    error_frequency_percent: float

    input_tokens: int
    output_tokens: int
    total_tokens: int

    requests_by_provider: Dict[str, int]
    requests_by_model: Dict[str, int]
    errors_by_code: Dict[str, int]
    cache: CacheStatsSchema


class ProviderHealthItem(BaseModel):
    """Provider health and availability computed from actual request outcomes."""

    provider: str
    total_requests: int
    successful_requests: int
    failed_requests: int
    availability_percent: Optional[float] = None
    error_rate_percent: Optional[float] = None
    timeout_count: int
    retry_count: int
    avg_latency_ms: float
    status: Literal["healthy", "degraded", "unhealthy", "no_data"]


class ModelBreakdownItem(BaseModel):
    """Per-model request, latency, and token metrics."""

    provider: str
    model: str
    total_requests: int
    successful_requests: int
    failed_requests: int
    success_rate_percent: float
    avg_latency_ms: float
    input_tokens: int
    output_tokens: int
    total_tokens: int


class TrendBucketItem(BaseModel):
    """Hourly or daily aggregated bucket from usage_metrics."""

    bucket_start: datetime
    granularity: Literal["hourly", "daily"]
    total_requests: int
    success_count: int
    failure_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    total_estimated_cost: Decimal
    avg_latency_ms: float
    error_rate_percent: float
