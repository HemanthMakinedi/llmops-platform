"""Top-level API v1 router."""

from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.cost import router as cost_router
from app.api.v1.gateway import router as gateway_router
from app.api.v1.logs import router as logs_router
from app.api.v1.monitoring import router as monitoring_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(gateway_router)
api_router.include_router(logs_router)
api_router.include_router(admin_router)
api_router.include_router(monitoring_router)
api_router.include_router(cost_router)
