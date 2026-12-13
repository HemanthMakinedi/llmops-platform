"""Tests for Phase 5 optional Redis CacheService and hit/miss/ratio metrics."""

from collections.abc import AsyncGenerator

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_settings
from app.api.v1.gateway import get_gateway_cache
from app.api.v1.monitoring import get_monitoring_cache
from app.core.config import Settings
from app.main import create_app
from app.services.cache_service import CacheService


class FakeAsyncRedis:
    """Minimal async Redis fake for deterministic unit/integration testing."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None):
        self.store[key] = value
        return True

    async def aclose(self) -> None:
        return None


class BrokenAsyncRedis:
    """Simulates unreachable Redis server."""

    async def get(self, _key: str):
        raise ConnectionError("Redis connection refused")

    async def set(self, _key: str, _value: str, ex: int | None = None):
        raise ConnectionError("Redis connection refused")

    async def aclose(self) -> None:
        return None


async def test_cache_metrics_tracked_when_redis_disabled(client: httpx.AsyncClient) -> None:
    r1 = await client.post("/api/v1/completions", json={"prompt": "Cache disabled test"})
    r2 = await client.post("/api/v1/completions", json={"prompt": "Cache disabled test"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["response_source"] == "provider"
    assert r2.json()["response_source"] == "provider"

    cache_resp = await client.get("/api/v1/monitoring/cache")
    assert cache_resp.status_code == 200
    stats = cache_resp.json()
    assert stats["enabled"] is False
    assert stats["backend"] == "disabled"
    assert stats["cache_hits"] == 0
    assert stats["cache_misses"] == 2
    assert stats["cache_hit_ratio"] == 0.0


async def test_cache_hits_misses_and_ratio_with_redis_enabled(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    cfg = test_settings.model_copy(update={"redis_enabled": True})
    fake_redis = FakeAsyncRedis()
    cache = CacheService(settings=cfg, redis_client=fake_redis)

    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_gateway_cache] = lambda: cache
    app.dependency_overrides[get_monitoring_cache] = lambda: cache

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as ac:
        first = await ac.post(
            "/api/v1/completions",
            json={"prompt": "Deterministic cached prompt", "temperature": 0.0},
        )
        second = await ac.post(
            "/api/v1/completions",
            json={"prompt": "Deterministic cached prompt", "temperature": 0.0},
        )
        cache_stats = (await ac.get("/api/v1/monitoring/cache")).json()
        second_log = (await ac.get(f"/api/v1/logs/{second.json()['request_id']}")).json()

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["response_source"] == "provider"
    assert second.json()["response_source"] == "cache"
    assert second.json()["response"] == first.json()["response"]
    assert second_log["cache_hit"] is True
    assert second_log["response_source"] == "cache"

    assert cache_stats["enabled"] is True
    assert cache_stats["backend"] == "redis"
    assert cache_stats["cache_hits"] == 1
    assert cache_stats["cache_misses"] == 1
    assert cache_stats["cache_hit_ratio"] == 0.5


async def test_redis_outage_falls_back_gracefully(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    cfg = test_settings.model_copy(update={"redis_enabled": True})
    cache = CacheService(settings=cfg, redis_client=BrokenAsyncRedis())

    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_gateway_cache] = lambda: cache
    app.dependency_overrides[get_monitoring_cache] = lambda: cache

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as ac:
        resp = await ac.post("/api/v1/completions", json={"prompt": "Fallback test"})

    assert resp.status_code == 200
    assert resp.json()["response_source"] == "provider"
    assert cache.get_stats().cache_misses == 1
