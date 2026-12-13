"""Monitoring API endpoints for KPIs, provider health, trends, and cache stats."""

from datetime import datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Settings, get_db, get_settings
from app.schemas.monitoring import (
    CacheStatsSchema,
    ModelBreakdownItem,
    MonitoringOverviewResponse,
    ProviderHealthItem,
    TrendBucketItem,
)
from app.services.cache_service import CacheService, get_cache_service
from app.services.monitoring_service import MonitoringService

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])


def get_monitoring_cache(settings: Settings = Depends(get_settings)) -> CacheService:
    """Dependency returning the CacheService singleton."""
    return get_cache_service(settings=settings)


def get_monitoring_service(
    cache_service: CacheService = Depends(get_monitoring_cache),
) -> MonitoringService:
    """Dependency returning MonitoringService."""
    return MonitoringService(cache_service=cache_service)


@router.get("/overview", response_model=MonitoringOverviewResponse)
async def get_monitoring_overview(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    provider: Optional[str] = Query(default=None, max_length=64),
    model: Optional[str] = Query(default=None, max_length=128),
    db: AsyncSession = Depends(get_db),
    monitoring_service: MonitoringService = Depends(get_monitoring_service),
) -> MonitoringOverviewResponse:
    """Return aggregated request, latency (incl. P50/P95/P99), reliability, token, and cache metrics."""
    overview = await monitoring_service.get_overview(
        db,
        start_date=start_date,
        end_date=end_date,
        provider=provider,
        model=model,
    )
    return MonitoringOverviewResponse(
        total_requests=overview.total_requests,
        successful_requests=overview.successful_requests,
        failed_requests=overview.failed_requests,
        success_rate_percent=overview.success_rate_percent,
        failure_rate_percent=overview.failure_rate_percent,
        avg_latency_ms=overview.avg_latency_ms,
        min_latency_ms=overview.min_latency_ms,
        max_latency_ms=overview.max_latency_ms,
        p50_latency_ms=overview.p50_latency_ms,
        p95_latency_ms=overview.p95_latency_ms,
        p99_latency_ms=overview.p99_latency_ms,
        total_retries=overview.total_retries,
        retried_requests=overview.retried_requests,
        retry_frequency_percent=overview.retry_frequency_percent,
        timeout_count=overview.timeout_count,
        timeout_frequency_percent=overview.timeout_frequency_percent,
        error_count=overview.error_count,
        error_frequency_percent=overview.error_frequency_percent,
        input_tokens=overview.input_tokens,
        output_tokens=overview.output_tokens,
        total_tokens=overview.total_tokens,
        requests_by_provider=overview.requests_by_provider,
        requests_by_model=overview.requests_by_model,
        errors_by_code=overview.errors_by_code,
        cache=CacheStatsSchema(
            enabled=overview.cache.enabled,
            backend=overview.cache.backend,
            cache_hits=overview.cache.cache_hits,
            cache_misses=overview.cache.cache_misses,
            cache_hit_ratio=overview.cache.cache_hit_ratio,
        ),
    )


@router.get("/providers", response_model=List[ProviderHealthItem])
async def get_provider_health(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    monitoring_service: MonitoringService = Depends(get_monitoring_service),
) -> List[ProviderHealthItem]:
    """Return provider availability and health derived strictly from real request outcomes."""
    items = await monitoring_service.get_provider_health(
        db,
        start_date=start_date,
        end_date=end_date,
    )
    return [
        ProviderHealthItem(
            provider=i.provider,
            total_requests=i.total_requests,
            successful_requests=i.successful_requests,
            failed_requests=i.failed_requests,
            availability_percent=i.availability_percent,
            error_rate_percent=i.error_rate_percent,
            timeout_count=i.timeout_count,
            retry_count=i.retry_count,
            avg_latency_ms=i.avg_latency_ms,
            status=i.status,
        )
        for i in items
    ]


@router.get("/models", response_model=List[ModelBreakdownItem])
async def get_model_breakdown(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    provider: Optional[str] = Query(default=None, max_length=64),
    db: AsyncSession = Depends(get_db),
    monitoring_service: MonitoringService = Depends(get_monitoring_service),
) -> List[ModelBreakdownItem]:
    """Return per-model request, latency, success rate, and token usage metrics."""
    items = await monitoring_service.get_model_breakdown(
        db,
        start_date=start_date,
        end_date=end_date,
        provider=provider,
    )
    return [
        ModelBreakdownItem(
            provider=i.provider,
            model=i.model,
            total_requests=i.total_requests,
            successful_requests=i.successful_requests,
            failed_requests=i.failed_requests,
            success_rate_percent=i.success_rate_percent,
            avg_latency_ms=i.avg_latency_ms,
            input_tokens=i.input_tokens,
            output_tokens=i.output_tokens,
            total_tokens=i.total_tokens,
        )
        for i in items
    ]


@router.get("/trends", response_model=List[TrendBucketItem])
async def get_monitoring_trends(
    granularity: Literal["hourly", "daily"] = Query(default="hourly"),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    provider: Optional[str] = Query(default=None, max_length=64),
    model: Optional[str] = Query(default=None, max_length=128),
    db: AsyncSession = Depends(get_db),
    monitoring_service: MonitoringService = Depends(get_monitoring_service),
) -> List[TrendBucketItem]:
    """Return hourly or daily time-series buckets derived from usage_metrics."""
    buckets = await monitoring_service.get_trends(
        db,
        granularity=granularity,
        start_date=start_date,
        end_date=end_date,
        provider=provider,
        model=model,
    )
    return [TrendBucketItem(**bucket) for bucket in buckets]


@router.get("/cache", response_model=CacheStatsSchema)
async def get_cache_metrics(
    cache_service: CacheService = Depends(get_monitoring_cache),
) -> CacheStatsSchema:
    """Return cache hits, misses, and hit ratio (tracked even when Redis is disabled)."""
    stats = cache_service.get_stats()
    return CacheStatsSchema(
        enabled=stats.enabled,
        backend=stats.backend,
        cache_hits=stats.cache_hits,
        cache_misses=stats.cache_misses,
        cache_hit_ratio=stats.cache_hit_ratio,
    )
