"""Database-backed monitoring metrics via SQLAlchemy aggregations without loading text blobs."""

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.llm_request import LLMRequest
from app.models.model import LLMModel
from app.models.provider import Provider
from app.models.usage_metric import UsageMetric
from app.observability.tracing import traced_span
from app.services.cache_service import CacheService, CacheStats


def calculate_percentile(sorted_values: list[float], percentile: float) -> float:
    """Calculate percentile (0-100) using linear interpolation on a pre-sorted list."""
    if not sorted_values:
        return 0.0
    n = len(sorted_values)
    if n == 1:
        return round(float(sorted_values[0]), 3)

    rank = (n - 1) * (percentile / 100.0)
    lower_idx = math.floor(rank)
    upper_idx = math.ceil(rank)
    if lower_idx == upper_idx:
        return round(float(sorted_values[int(rank)]), 3)

    lower_val = sorted_values[lower_idx]
    upper_val = sorted_values[upper_idx]
    interpolated = lower_val + (rank - lower_idx) * (upper_val - lower_val)
    return round(float(interpolated), 3)


def truncate_to_bucket(dt: datetime, granularity: Literal["hourly", "daily"]) -> datetime:
    """Truncate a datetime to UTC hour or UTC day boundary."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if granularity == "daily":
        return utc_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return utc_dt.replace(minute=0, second=0, microsecond=0)


def _bucket_key_expr(session: AsyncSession, granularity: Literal["hourly", "daily"]):
    """Return SQL grouping key string for hourly or daily buckets across SQLite and PostgreSQL."""
    dialect_name = session.bind.dialect.name if session.bind is not None else "sqlite"
    if dialect_name == "postgresql":
        fmt = "YYYY-MM-DD" if granularity == "daily" else "YYYY-MM-DD HH24:00:00"
        return func.to_char(func.timezone("UTC", LLMRequest.created_at), fmt)
    fmt = "%Y-%m-%d" if granularity == "daily" else "%Y-%m-%d %H:00:00"
    return func.strftime(fmt, LLMRequest.created_at)


def _parse_bucket_dt(bucket_str: str, granularity: Literal["hourly", "daily"]) -> datetime:
    fmt = "%Y-%m-%d" if granularity == "daily" else "%Y-%m-%d %H:%M:%S"
    return datetime.strptime(bucket_str, fmt).replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class ProviderHealthSummary:
    """Provider availability and reliability calculated strictly from real request outcomes."""

    provider: str
    total_requests: int
    successful_requests: int
    failed_requests: int
    availability_percent: Optional[float]
    error_rate_percent: Optional[float]
    timeout_count: int
    retry_count: int
    avg_latency_ms: float
    status: Literal["healthy", "degraded", "unhealthy", "no_data"]


@dataclass(frozen=True)
class ModelBreakdownSummary:
    """Per-model request, reliability, latency, and token metrics."""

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


@dataclass(frozen=True)
class MonitoringOverview:
    """Comprehensive monitoring summary calculated from actual persisted requests."""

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

    requests_by_provider: dict[str, int]
    requests_by_model: dict[str, int]
    errors_by_code: dict[str, int]
    cache: CacheStats


class MonitoringService:
    """Computes monitoring KPIs, percentiles, provider health, and usage_metrics via SQL."""

    def __init__(self, cache_service: Optional[CacheService] = None) -> None:
        self._cache = cache_service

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

    async def get_overview(
        self,
        session: AsyncSession,
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> MonitoringOverview:
        """Compute KPIs, percentiles, and breakdowns via SQL without loading prompts/responses."""
        conditions = self._build_filters(
            start_date=start_date,
            end_date=end_date,
            provider=provider,
            model=model,
        )
        non_cache = LLMRequest.cache_hit.is_(False)
        timeout_cond = or_(LLMRequest.status == "timeout", LLMRequest.error_code == "TIMEOUT")

        with traced_span(
            "db.read.monitoring_overview",
            attributes={"provider": provider, "model": model},
        ):
            agg_stmt = select(
                func.count(LLMRequest.id).label("total"),
                func.coalesce(
                    func.sum(case((LLMRequest.status == "success", 1), else_=0)), 0
                ).label("successful"),
                func.coalesce(func.min(LLMRequest.latency_ms), 0.0).label("min_lat"),
                func.coalesce(func.max(LLMRequest.latency_ms), 0.0).label("max_lat"),
                func.coalesce(func.avg(LLMRequest.latency_ms), 0.0).label("avg_lat"),
                func.coalesce(func.sum(LLMRequest.retry_count), 0).label("total_retries"),
                func.coalesce(
                    func.sum(case((LLMRequest.retry_count > 0, 1), else_=0)), 0
                ).label("retried_requests"),
                func.coalesce(func.sum(case((timeout_cond, 1), else_=0)), 0).label("timeout_count"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.input_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("input_tokens"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.output_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("output_tokens"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.total_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("total_tokens"),
            )
            if conditions:
                agg_stmt = agg_stmt.where(and_(*conditions))
            agg_row = (await session.execute(agg_stmt)).one()

            # Load only the single sorted numeric latency column for exact P50/P95/P99.
            lat_stmt = select(LLMRequest.latency_ms).order_by(LLMRequest.latency_ms.asc())
            if conditions:
                lat_stmt = lat_stmt.where(and_(*conditions))
            latencies = [float(v) for v in (await session.scalars(lat_stmt)).all()]

            prov_stmt = select(LLMRequest.provider_name, func.count(LLMRequest.id))
            model_stmt = select(LLMRequest.model_name, func.count(LLMRequest.id))
            err_stmt = select(
                func.coalesce(LLMRequest.error_code, "UNKNOWN"),
                func.count(LLMRequest.id),
            ).where(LLMRequest.status != "success")
            if conditions:
                prov_stmt = prov_stmt.where(and_(*conditions))
                model_stmt = model_stmt.where(and_(*conditions))
                err_stmt = err_stmt.where(and_(*conditions))

            prov_rows = (
                await session.execute(prov_stmt.group_by(LLMRequest.provider_name))
            ).all()
            model_rows = (
                await session.execute(model_stmt.group_by(LLMRequest.model_name))
            ).all()
            err_rows = (
                await session.execute(
                    err_stmt.group_by(func.coalesce(LLMRequest.error_code, "UNKNOWN"))
                )
            ).all()

        total = int(agg_row.total or 0)
        successful = int(agg_row.successful or 0)
        failed = total - successful

        success_rate = round((successful / total) * 100.0, 2) if total > 0 else 0.0
        failure_rate = round((failed / total) * 100.0, 2) if total > 0 else 0.0

        avg_lat = round(float(agg_row.avg_lat or 0.0), 3) if total > 0 else 0.0
        min_lat = round(float(agg_row.min_lat or 0.0), 3) if total > 0 else 0.0
        max_lat = round(float(agg_row.max_lat or 0.0), 3) if total > 0 else 0.0
        p50 = calculate_percentile(latencies, 50.0)
        p95 = calculate_percentile(latencies, 95.0)
        p99 = calculate_percentile(latencies, 99.0)

        total_retries = int(agg_row.total_retries or 0)
        retried_requests = int(agg_row.retried_requests or 0)
        retry_freq = round((retried_requests / total) * 100.0, 2) if total > 0 else 0.0

        timeout_count = int(agg_row.timeout_count or 0)
        timeout_freq = round((timeout_count / total) * 100.0, 2) if total > 0 else 0.0

        cache_stats = (
            self._cache.get_stats()
            if self._cache is not None
            else CacheStats(
                enabled=False,
                backend="disabled",
                cache_hits=0,
                cache_misses=0,
                cache_hit_ratio=0.0,
            )
        )

        return MonitoringOverview(
            total_requests=total,
            successful_requests=successful,
            failed_requests=failed,
            success_rate_percent=success_rate,
            failure_rate_percent=failure_rate,
            avg_latency_ms=avg_lat,
            min_latency_ms=min_lat,
            max_latency_ms=max_lat,
            p50_latency_ms=p50,
            p95_latency_ms=p95,
            p99_latency_ms=p99,
            total_retries=total_retries,
            retried_requests=retried_requests,
            retry_frequency_percent=retry_freq,
            timeout_count=timeout_count,
            timeout_frequency_percent=timeout_freq,
            error_count=failed,
            error_frequency_percent=failure_rate,
            input_tokens=int(agg_row.input_tokens or 0),
            output_tokens=int(agg_row.output_tokens or 0),
            total_tokens=int(agg_row.total_tokens or 0),
            requests_by_provider={str(name): int(cnt) for name, cnt in prov_rows},
            requests_by_model={str(name): int(cnt) for name, cnt in model_rows},
            errors_by_code={str(code): int(cnt) for code, cnt in err_rows},
            cache=cache_stats,
        )

    async def get_provider_health(
        self,
        session: AsyncSession,
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> list[ProviderHealthSummary]:
        """Calculate real provider availability purely from SQL-aggregated request outcomes."""
        conditions = self._build_filters(start_date=start_date, end_date=end_date)
        timeout_cond = or_(LLMRequest.status == "timeout", LLMRequest.error_code == "TIMEOUT")

        with traced_span("db.read.monitoring_provider_health"):
            stmt = select(
                LLMRequest.provider_name.label("provider"),
                func.count(LLMRequest.id).label("total"),
                func.coalesce(
                    func.sum(case((LLMRequest.status == "success", 1), else_=0)), 0
                ).label("successful"),
                func.coalesce(func.sum(case((timeout_cond, 1), else_=0)), 0).label("timeouts"),
                func.coalesce(func.sum(LLMRequest.retry_count), 0).label("retries"),
                func.coalesce(func.avg(LLMRequest.latency_ms), 0.0).label("avg_lat"),
            )
            if conditions:
                stmt = stmt.where(and_(*conditions))
            stmt = stmt.group_by(LLMRequest.provider_name)
            agg_rows = (await session.execute(stmt)).all()
            registered_names = list(
                (await session.scalars(select(Provider.name).order_by(Provider.name.asc()))).all()
            )

        by_provider = {row.provider: row for row in agg_rows}
        all_names = sorted(set(registered_names) | set(by_provider.keys()))

        summaries: list[ProviderHealthSummary] = []
        for provider_name in all_names:
            row = by_provider.get(provider_name)
            if row is None or int(row.total or 0) == 0:
                summaries.append(
                    ProviderHealthSummary(
                        provider=provider_name,
                        total_requests=0,
                        successful_requests=0,
                        failed_requests=0,
                        availability_percent=None,
                        error_rate_percent=None,
                        timeout_count=0,
                        retry_count=0,
                        avg_latency_ms=0.0,
                        status="no_data",
                    )
                )
                continue

            total = int(row.total)
            successful = int(row.successful or 0)
            failed = total - successful
            availability = round((successful / total) * 100.0, 2)
            error_rate = round((failed / total) * 100.0, 2)

            if availability >= 95.0:
                health_status: Literal["healthy", "degraded", "unhealthy"] = "healthy"
            elif availability >= 50.0:
                health_status = "degraded"
            else:
                health_status = "unhealthy"

            summaries.append(
                ProviderHealthSummary(
                    provider=provider_name,
                    total_requests=total,
                    successful_requests=successful,
                    failed_requests=failed,
                    availability_percent=availability,
                    error_rate_percent=error_rate,
                    timeout_count=int(row.timeouts or 0),
                    retry_count=int(row.retries or 0),
                    avg_latency_ms=round(float(row.avg_lat or 0.0), 3),
                    status=health_status,
                )
            )

        return summaries

    async def get_model_breakdown(
        self,
        session: AsyncSession,
        *,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        provider: Optional[str] = None,
    ) -> list[ModelBreakdownSummary]:
        """Compute per-model metrics using SQL GROUP BY without loading prompt/response text."""
        conditions = self._build_filters(
            start_date=start_date,
            end_date=end_date,
            provider=provider,
        )
        non_cache = LLMRequest.cache_hit.is_(False)

        with traced_span("db.read.monitoring_model_breakdown", attributes={"provider": provider}):
            stmt = select(
                LLMRequest.provider_name.label("provider"),
                LLMRequest.model_name.label("model"),
                func.count(LLMRequest.id).label("total"),
                func.coalesce(
                    func.sum(case((LLMRequest.status == "success", 1), else_=0)), 0
                ).label("successful"),
                func.coalesce(func.avg(LLMRequest.latency_ms), 0.0).label("avg_lat"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.input_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("input_tokens"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.output_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("output_tokens"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.total_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("total_tokens"),
            )
            if conditions:
                stmt = stmt.where(and_(*conditions))
            stmt = stmt.group_by(LLMRequest.provider_name, LLMRequest.model_name).order_by(
                LLMRequest.provider_name.asc(),
                LLMRequest.model_name.asc(),
            )
            rows = (await session.execute(stmt)).all()

        results: list[ModelBreakdownSummary] = []
        for row in rows:
            total = int(row.total or 0)
            successful = int(row.successful or 0)
            failed = total - successful
            results.append(
                ModelBreakdownSummary(
                    provider=row.provider,
                    model=row.model,
                    total_requests=total,
                    successful_requests=successful,
                    failed_requests=failed,
                    success_rate_percent=round((successful / total) * 100.0, 2) if total else 0.0,
                    avg_latency_ms=round(float(row.avg_lat or 0.0), 3),
                    input_tokens=int(row.input_tokens or 0),
                    output_tokens=int(row.output_tokens or 0),
                    total_tokens=int(row.total_tokens or 0),
                )
            )
        return results

    async def refresh_usage_metrics(
        self,
        session: AsyncSession,
        *,
        granularity: Literal["hourly", "daily"] = "hourly",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> list[UsageMetric]:
        """Rebuild hourly or daily usage_metrics buckets via SQL aggregation."""
        conditions = self._build_filters(start_date=start_date, end_date=end_date)
        conditions.extend(
            [
                LLMRequest.provider_id.is_not(None),
                LLMRequest.model_id.is_not(None),
            ]
        )
        non_cache = LLMRequest.cache_hit.is_(False)
        bucket_expr = _bucket_key_expr(session, granularity).label("bucket_key")

        stmt = (
            select(
                bucket_expr,
                LLMRequest.provider_id.label("provider_id"),
                LLMRequest.model_id.label("model_id"),
                func.count(LLMRequest.id).label("total_requests"),
                func.coalesce(
                    func.sum(case((LLMRequest.status == "success", 1), else_=0)), 0
                ).label("success_count"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.input_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("input_tokens"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.output_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("output_tokens"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.total_tokens, 0)), else_=0)
                    ),
                    0,
                ).label("total_tokens"),
                func.coalesce(
                    func.sum(
                        case((non_cache, func.coalesce(LLMRequest.estimated_cost, 0)), else_=0)
                    ),
                    0,
                ).label("total_estimated_cost"),
                func.coalesce(func.avg(LLMRequest.latency_ms), 0.0).label("avg_latency_ms"),
            )
            .where(and_(*conditions))
            .group_by(bucket_expr, LLMRequest.provider_id, LLMRequest.model_id)
            .order_by(bucket_expr.asc())
        )
        agg_rows = (await session.execute(stmt)).all()

        with traced_span(
            "db.write.refresh_usage_metrics",
            attributes={"granularity": granularity, "bucket_count": len(agg_rows)},
        ):
            existing_rows = list(
                (
                    await session.scalars(
                        select(UsageMetric).where(UsageMetric.bucket_granularity == granularity)
                    )
                ).all()
            )
            existing_map = {
                (
                    truncate_to_bucket(m.bucket_start, granularity),
                    m.provider_id,
                    m.model_id,
                ): m
                for m in existing_rows
            }

            updated_rows: list[UsageMetric] = []
            for row in agg_rows:
                bucket_dt = _parse_bucket_dt(str(row.bucket_key), granularity)
                total = int(row.total_requests or 0)
                success_count = int(row.success_count or 0)
                failure_count = total - success_count
                tot_cost = Decimal(str(row.total_estimated_cost or 0)).quantize(Decimal("0.00000001"))
                avg_lat = round(float(row.avg_latency_ms or 0.0), 3)

                key = (bucket_dt, int(row.provider_id), int(row.model_id))
                existing = existing_map.get(key)
                if existing is None:
                    metric_row = UsageMetric(
                        bucket_start=bucket_dt,
                        bucket_granularity=granularity,
                        provider_id=int(row.provider_id),
                        model_id=int(row.model_id),
                        total_requests=total,
                        success_count=success_count,
                        failure_count=failure_count,
                        input_tokens=int(row.input_tokens or 0),
                        output_tokens=int(row.output_tokens or 0),
                        total_tokens=int(row.total_tokens or 0),
                        total_estimated_cost=tot_cost,
                        avg_latency_ms=avg_lat,
                    )
                    session.add(metric_row)
                    updated_rows.append(metric_row)
                else:
                    existing.total_requests = total
                    existing.success_count = success_count
                    existing.failure_count = failure_count
                    existing.input_tokens = int(row.input_tokens or 0)
                    existing.output_tokens = int(row.output_tokens or 0)
                    existing.total_tokens = int(row.total_tokens or 0)
                    existing.total_estimated_cost = tot_cost
                    existing.avg_latency_ms = avg_lat
                    updated_rows.append(existing)

            await session.commit()
            return updated_rows

    async def get_trends(
        self,
        session: AsyncSession,
        *,
        granularity: Literal["hourly", "daily"] = "hourly",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> list[dict]:
        """Refresh usage_metrics and aggregate time-series buckets in SQL."""
        await self.refresh_usage_metrics(
            session,
            granularity=granularity,
            start_date=start_date,
            end_date=end_date,
        )

        conditions = [UsageMetric.bucket_granularity == granularity]
        if start_date is not None:
            conditions.append(
                UsageMetric.bucket_start >= truncate_to_bucket(start_date, granularity)
            )
        if end_date is not None:
            conditions.append(
                UsageMetric.bucket_start <= truncate_to_bucket(end_date, granularity)
            )

        if provider:
            prov_id = await session.scalar(select(Provider.id).where(Provider.name == provider))
            if prov_id is None:
                return []
            conditions.append(UsageMetric.provider_id == prov_id)

        if model:
            model_ids = list(
                (await session.scalars(select(LLMModel.id).where(LLMModel.name == model))).all()
            )
            if not model_ids:
                return []
            conditions.append(UsageMetric.model_id.in_(model_ids))

        stmt = (
            select(
                UsageMetric.bucket_start.label("bucket_start"),
                func.coalesce(func.sum(UsageMetric.total_requests), 0).label("total_requests"),
                func.coalesce(func.sum(UsageMetric.success_count), 0).label("success_count"),
                func.coalesce(func.sum(UsageMetric.failure_count), 0).label("failure_count"),
                func.coalesce(func.sum(UsageMetric.input_tokens), 0).label("input_tokens"),
                func.coalesce(func.sum(UsageMetric.output_tokens), 0).label("output_tokens"),
                func.coalesce(func.sum(UsageMetric.total_tokens), 0).label("total_tokens"),
                func.coalesce(func.sum(UsageMetric.total_estimated_cost), 0).label(
                    "total_estimated_cost"
                ),
                func.coalesce(
                    func.sum(UsageMetric.avg_latency_ms * UsageMetric.total_requests), 0.0
                ).label("weighted_latency_sum"),
            )
            .where(and_(*conditions))
            .group_by(UsageMetric.bucket_start)
            .order_by(UsageMetric.bucket_start.asc())
        )
        rows = (await session.execute(stmt)).all()

        trends: list[dict] = []
        for row in rows:
            tot = int(row.total_requests or 0)
            fail_cnt = int(row.failure_count or 0)
            avg_lat = round(float(row.weighted_latency_sum or 0.0) / tot, 3) if tot > 0 else 0.0
            err_rate = round((fail_cnt / tot) * 100.0, 2) if tot > 0 else 0.0
            trends.append(
                {
                    "bucket_start": row.bucket_start,
                    "granularity": granularity,
                    "total_requests": tot,
                    "success_count": int(row.success_count or 0),
                    "failure_count": fail_cnt,
                    "input_tokens": int(row.input_tokens or 0),
                    "output_tokens": int(row.output_tokens or 0),
                    "total_tokens": int(row.total_tokens or 0),
                    "total_estimated_cost": Decimal(str(row.total_estimated_cost or 0)),
                    "avg_latency_ms": avg_lat,
                    "error_rate_percent": err_rate,
                }
            )
        return trends
