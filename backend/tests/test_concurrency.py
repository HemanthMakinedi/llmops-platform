"""Concurrency tests with MockProvider verifying 10 and 50 concurrent completions."""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_db, get_settings
from app.api.v1.gateway import get_gateway_cache
from app.api.v1.monitoring import get_monitoring_cache
from app.core.config import Settings
from app.db.base import Base
from app.db.seed import seed_initial_data
from app.main import create_app
from app.models.llm_request import LLMRequest
from app.services.cache_service import CacheService


@pytest.mark.parametrize("concurrency", [10, 50])
async def test_concurrent_completions_unique_ids_and_persistence(
    tmp_path: Path,
    concurrency: int,
) -> None:
    db_file = tmp_path / f"concurrent_{concurrency}.db"
    cfg = Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        mock_provider_enabled=True,
        mock_provider_latency_ms=5,
        openai_compatible_enabled=False,
        redis_enabled=False,
    )

    engine = create_async_engine(
        cfg.database_url,
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _configure_sqlite(dbapi_conn, _conn_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async with session_factory() as seed_session:
        await seed_initial_data(seed_session, cfg)

    app = create_app()
    cache = CacheService(settings=cfg)

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_gateway_cache] = lambda: cache
    app.dependency_overrides[get_monitoring_cache] = lambda: cache

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        tasks = [
            client.post(
                "/api/v1/completions",
                json={
                    "prompt": f"Concurrent request payload #{i}",
                    "provider": "mock",
                    "model": "mock-gpt-4o-mini",
                },
            )
            for i in range(concurrency)
        ]
        responses = await asyncio.gather(*tasks)

        assert len(responses) == concurrency
        request_ids: list[str] = []
        trace_ids: list[str] = []

        for resp in responses:
            assert resp.status_code == 200
            body = resp.json()
            assert uuid.UUID(body["request_id"]).version == 4
            assert len(body["trace_id"]) == 32
            request_ids.append(body["request_id"])
            trace_ids.append(body["trace_id"])

        assert len(set(request_ids)) == concurrency
        assert len(set(trace_ids)) == concurrency

        logs_resp = await client.get("/api/v1/logs", params={"page": 1, "page_size": 100})
        assert logs_resp.status_code == 200
        assert logs_resp.json()["total"] == concurrency

    async with session_factory() as verify_session:
        persisted = (await verify_session.scalars(select(LLMRequest))).all()
        assert len(persisted) == concurrency
        assert {r.request_id for r in persisted} == set(request_ids)
        assert {r.trace_id for r in persisted} == set(trace_ids)

    await engine.dispose()
