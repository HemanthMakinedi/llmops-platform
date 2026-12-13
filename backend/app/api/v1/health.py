"""Health (liveness) and readiness endpoints for Docker and Kubernetes."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Settings, get_db, get_settings
from app.db.session import check_db_connectivity
from app.models.provider import Provider
from app.schemas.health import DependencyCheck, HealthResponse, ReadinessResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, status_code=status.HTTP_200_OK)
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return lightweight API liveness status."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/ready", response_model=ReadinessResponse)
async def readiness_check(
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ReadinessResponse:
    """Verify database connectivity, provider readiness, and optional Redis cache."""
    checks: dict[str, DependencyCheck] = {}
    is_ready = True

    # 1. Database connectivity
    try:
        db_ok = await check_db_connectivity(db)
        checks["database"] = DependencyCheck(
            status="up" if db_ok else "down",
            detail="Database responded to SELECT 1" if db_ok else "Database check returned false",
        )
        if not db_ok:
            is_ready = False
    except Exception as exc:
        is_ready = False
        checks["database"] = DependencyCheck(status="down", detail=str(exc))

    # 2. Enabled providers availability
    if checks["database"].status == "up":
        try:
            enabled_providers = (
                await db.scalars(select(Provider).where(Provider.is_enabled.is_(True)))
            ).all()
            if not enabled_providers:
                is_ready = False
                checks["providers"] = DependencyCheck(
                    status="down",
                    detail="No enabled LLM providers configured",
                )
            else:
                names = [p.name for p in enabled_providers]
                if "openai-compatible" in names and not settings.openai_compatible_api_key:
                    checks["providers"] = DependencyCheck(
                        status="degraded",
                        detail=f"Enabled: {', '.join(names)} (openai-compatible API key missing)",
                    )
                else:
                    checks["providers"] = DependencyCheck(
                        status="up",
                        detail=f"Enabled providers: {', '.join(names)}",
                    )
        except Exception as exc:
            is_ready = False
            checks["providers"] = DependencyCheck(status="down", detail=str(exc))
    else:
        checks["providers"] = DependencyCheck(
            status="down",
            detail="Skipped because database is unavailable",
        )

    # 3. Optional Redis availability (non-blocking unless explicitly required)
    if not settings.redis_enabled:
        checks["redis"] = DependencyCheck(status="disabled", detail="Redis caching is disabled")
    else:
        checks["redis"] = await _check_redis(settings.redis_url)

    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        checks=checks,
        timestamp=datetime.now(timezone.utc),
    )


async def _check_redis(redis_url: str) -> DependencyCheck:
    """Ping Redis when enabled; report degraded without blocking core API readiness."""
    try:
        import redis.asyncio as redis_async

        client = redis_async.from_url(redis_url, socket_connect_timeout=1.5)
        try:
            pong = await client.ping()
            return DependencyCheck(
                status="up" if pong else "degraded",
                detail="Redis responded to PING" if pong else "Redis PING returned false",
            )
        finally:
            await client.aclose()
    except Exception as exc:
        return DependencyCheck(status="degraded", detail=f"Redis unavailable: {exc}")
