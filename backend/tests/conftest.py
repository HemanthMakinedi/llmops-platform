"""Shared pytest fixtures for isolated database and FastAPI client testing."""

from collections.abc import AsyncGenerator
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy import event

from app.api.deps import get_db, get_settings
from app.api.v1.gateway import get_gateway_cache
from app.api.v1.monitoring import get_monitoring_cache
from app.core.config import Settings
from app.db.base import Base
from app.db.seed import seed_initial_data
from app.main import create_app
from app.services.cache_service import CacheService, reset_cache_service


@pytest.fixture(autouse=True)
def _reset_singleton_cache() -> None:
    """Ensure singleton cache counters do not leak across test cases."""
    reset_cache_service()


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Provide isolated test settings backed by a temporary SQLite database."""
    db_file = tmp_path / "test_llmops.db"
    return Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        mock_provider_enabled=True,
        mock_provider_latency_ms=0,
        openai_compatible_enabled=False,
        redis_enabled=False,
    )


@pytest.fixture
async def db_session(test_settings: Settings) -> AsyncGenerator[AsyncSession, None]:
    """Create a fresh SQLite schema and seeded session for each test."""
    engine = create_async_engine(
        test_settings.database_url,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async with session_factory() as session:
        await seed_initial_data(session, test_settings)
        yield session

    await engine.dispose()


@pytest.fixture
async def client(
    db_session: AsyncSession,
    test_settings: Settings,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    """Provide an HTTPX AsyncClient wired to the FastAPI app with test overrides."""
    app = create_app()
    test_cache = CacheService(settings=test_settings)

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_gateway_cache] = lambda: test_cache
    app.dependency_overrides[get_monitoring_cache] = lambda: test_cache

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client

    app.dependency_overrides.clear()
