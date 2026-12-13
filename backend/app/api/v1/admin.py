"""Administrative endpoints for immutable audit logs and runtime system config."""

import math
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db
from app.models.provider import Provider
from app.schemas.admin import (
    AuditLogItem,
    PaginatedAuditLogsResponse,
    ProviderCatalogItem,
    SystemConfigItem,
    SystemConfigUpdateRequest,
)
from app.services.audit_service import AuditService

router = APIRouter(tags=["Administration"])


def get_audit_service() -> AuditService:
    """Dependency returning AuditService."""
    return AuditService()


@router.get("/audit-logs", response_model=PaginatedAuditLogsResponse)
async def list_audit_logs(
    entity_type: Optional[str] = Query(default=None, max_length=64),
    entity_id: Optional[str] = Query(default=None, max_length=128),
    change_type: Optional[str] = Query(default=None, max_length=32),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> PaginatedAuditLogsResponse:
    """Search and paginate immutable administrative audit logs."""
    items, total = await audit_service.list_audit_logs(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        change_type=change_type,
        page=page,
        page_size=page_size,
    )
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 0
    return PaginatedAuditLogsResponse(
        items=[AuditLogItem.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/admin/config", response_model=List[SystemConfigItem])
async def list_system_config(
    db: AsyncSession = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> List[SystemConfigItem]:
    """List runtime system configuration entries (masking sensitive values)."""
    rows = await audit_service.list_system_config(db)
    sanitized: list[SystemConfigItem] = []
    for row in rows:
        item = SystemConfigItem.model_validate(row)
        if item.is_sensitive:
            item.value = "[REDACTED]"
        sanitized.append(item)
    return sanitized


@router.put("/admin/config/{key}", response_model=SystemConfigItem)
async def upsert_system_config(
    key: str,
    payload: SystemConfigUpdateRequest,
    db: AsyncSession = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> SystemConfigItem:
    """Update or create a runtime system configuration entry and record an audit log."""
    config_row, _ = await audit_service.upsert_system_config(
        db,
        key=key,
        value=payload.value,
        value_type=payload.value_type,
        description=payload.description,
        is_sensitive=payload.is_sensitive,
        actor=payload.actor,
    )
    item = SystemConfigItem.model_validate(config_row)
    if item.is_sensitive:
        item.value = "[REDACTED]"
    return item


@router.get("/providers", response_model=List[ProviderCatalogItem])
async def list_providers_catalog(
    db: AsyncSession = Depends(get_db),
) -> List[ProviderCatalogItem]:
    """List registered providers and their models for UI selectors and filters."""
    stmt = select(Provider).options(selectinload(Provider.models)).order_by(Provider.name.asc())
    providers = list((await db.scalars(stmt)).all())
    return [ProviderCatalogItem.model_validate(p) for p in providers]
