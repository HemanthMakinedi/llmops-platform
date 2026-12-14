"""FastAPI application factory, observability initialization, and lifespan management."""

import logging
import secrets
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST

from app.api.deps import get_db, get_settings
from app.api.v1.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import Settings
from app.core.logging import configure_logging
from app.db.seed import seed_initial_data
from app.db.session import dispose_engine, get_session_factory
from app.gateway.errors import ErrorCode
from app.gateway.service import generate_request_id, generate_trace_id
from app.observability.metrics import get_metrics_collector
from app.observability.tracing import configure_tracing, traced_span
from app.services.cache_service import get_cache_service
from app.services.logging_service import LoggingService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize logging, tracing, and seed data on startup; dispose resources on shutdown."""
    settings: Settings = get_settings()
    configure_logging(settings.log_level)
    configure_tracing(settings)
    app.state.http_client = httpx.AsyncClient(
        limits=httpx.Limits(
            max_keepalive_connections=20,
            max_connections=100,
            keepalive_expiry=30.0,
        )
    )
    logger.info("Starting %s (%s)", settings.app_name, settings.app_env)

    try:
        session_factory = get_session_factory()
        async with session_factory() as session:
            await seed_initial_data(session, settings)
    except Exception as exc:
        logger.warning("Startup seed skipped or deferred: %s", exc)

    yield

    await get_cache_service(settings).close()
    http_client = getattr(app.state, "http_client", None)
    if http_client is not None:
        await http_client.aclose()
        app.state.http_client = None
    await dispose_engine()
    logger.info("Stopped %s", settings.app_name)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    settings = get_settings()
    configure_tracing(settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.app_debug,
        lifespan=lifespan,
    )
    app.state.http_client = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Trace-ID"],
    )

    @app.middleware("http")
    async def otel_request_span_middleware(request: Request, call_next):
        with traced_span(
            "api.request.received",
            attributes={
                "http.method": request.method,
                "http.route": request.url.path,
            },
        ) as span:
            response = await call_next(request)
            span.set_attribute("http.status_code", response.status_code)
            return response

    @app.middleware("http")
    async def api_key_auth_middleware(request: Request, call_next):
        """Optionally protect all application endpoints with a shared API key."""
        # Let CORS handle browser preflight requests before API-key enforcement.
        # Keep the liveness endpoint public, including its trailing-slash form.
        if (
            not settings.api_auth_enabled
            or request.method == "OPTIONS"
            or request.url.path.rstrip("/") == "/health"
        ):
            return await call_next(request)

        configured_key = settings.api_auth_api_key
        if not configured_key:
            return JSONResponse(
                status_code=503,
                content={"detail": "API authentication is enabled but no API key is configured."},
            )

        supplied_key = request.headers.get("X-API-Key", "")
        if not supplied_key or not secrets.compare_digest(supplied_key, configured_key):
            return JSONResponse(
                status_code=401,
                headers={"WWW-Authenticate": "ApiKey"},
                content={"detail": "A valid API key is required."},
            )

        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        request_id = generate_request_id()
        trace_id = generate_trace_id()
        error_detail = "; ".join(
            f"{'.'.join(str(loc) for loc in err.get('loc', []))}: {err.get('msg')}"
            for err in exc.errors()
        )

        if request.url.path.rstrip("/").endswith("/completions"):
            resolved_settings = app.dependency_overrides.get(get_settings, get_settings)()
            db_dep = app.dependency_overrides.get(get_db, get_db)
            logging_service = LoggingService(settings=resolved_settings)
            db_gen = db_dep()
            try:
                session = await anext(db_gen)
                await logging_service.persist_failure(
                    session,
                    request_id=request_id,
                    trace_id=trace_id,
                    provider_request_id=None,
                    provider_id=None,
                    model_id=None,
                    provider_name="unknown",
                    model_name="unknown",
                    prompt="[INVALID_PAYLOAD]",
                    latency_ms=0.0,
                    retry_count=0,
                    error_code=ErrorCode.VALIDATION_ERROR.value,
                    error_type="RequestValidationError",
                    error_message=error_detail or "Request validation failed",
                    layer="api",
                    is_retryable=False,
                    response_source="validation",
                )
            except Exception as persist_exc:
                logger.warning("Could not persist validation error: %s", persist_exc)
            finally:
                await db_gen.aclose()

        return JSONResponse(
            status_code=422,
            headers={
                "X-Request-ID": request_id,
                "X-Trace-ID": trace_id,
            },
            content={
                "detail": exc.errors(),
                "error_code": ErrorCode.VALIDATION_ERROR.value,
                "error_type": "RequestValidationError",
                "request_id": request_id,
                "trace_id": trace_id,
                "status": "error",
            },
        )

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics() -> Response:
        """Expose Prometheus metrics in text exposition format."""
        payload = get_metrics_collector().export_latest()
        return Response(content=payload, media_type=CONTENT_TYPE_LATEST)

    app.include_router(health_router)
    app.include_router(api_router)
    return app


app = create_app()
