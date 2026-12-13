"""Tests for /health and /ready endpoints."""

import httpx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import health as health_module
from app.models.provider import Provider


async def test_health_endpoint_returns_ok(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "LLMOps Platform"
    assert data["environment"] == "test"
    assert "timestamp" in data


async def test_readiness_endpoint_ready_with_seeded_db(client: httpx.AsyncClient) -> None:
    response = await client.get("/ready")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["checks"]["database"]["status"] == "up"
    assert data["checks"]["providers"]["status"] == "up"
    assert data["checks"]["redis"]["status"] == "disabled"


async def test_readiness_returns_503_when_no_providers_enabled(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    await db_session.execute(update(Provider).values(is_enabled=False))
    await db_session.commit()

    response = await client.get("/ready")
    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "not_ready"
    assert data["checks"]["providers"]["status"] == "down"


async def test_readiness_returns_503_when_database_fails(
    client: httpx.AsyncClient,
    monkeypatch,
) -> None:
    async def _broken_db(_session: AsyncSession) -> bool:
        raise RuntimeError("simulated DB failure")

    monkeypatch.setattr(health_module, "check_db_connectivity", _broken_db)

    response = await client.get("/ready")
    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "not_ready"
    assert data["checks"]["database"]["status"] == "down"


async def test_providers_catalog_endpoint(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/providers")
    assert response.status_code == 200
    providers = {p["name"]: p for p in response.json()}
    assert "mock" in providers
    assert providers["mock"]["is_enabled"] is True
    model_names = {m["name"] for m in providers["mock"]["models"]}
    assert "mock-gpt-4o-mini" in model_names
