"""Search, filter, and detail lookup endpoints for LLM request logs."""

import math
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Settings, get_db, get_settings
from app.schemas.logs import PaginatedRequestLogsResponse, RequestLogItem
from app.services.logging_service import LoggingService

router = APIRouter(tags=["Logs"])


def get_logging_service(settings: Settings = Depends(get_settings)) -> LoggingService:
    """Dependency returning LoggingService."""
    return LoggingService(settings=settings)


@router.get("/logs", response_model=PaginatedRequestLogsResponse)
async def list_request_logs(
    search: Optional[str] = Query(default=None, max_length=256),
    provider: Optional[str] = Query(default=None, max_length=64),
    model: Optional[str] = Query(default=None, max_length=128),
    status_filter: Optional[str] = Query(default=None, alias="status", max_length=32),
    error_code: Optional[str] = Query(default=None, max_length=64),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    logging_service: LoggingService = Depends(get_logging_service),
) -> PaginatedRequestLogsResponse:
    """List persisted LLM request logs with search, filters, and pagination."""
    items, total = await logging_service.list_requests(
        db,
        search=search,
        provider=provider,
        model=model,
        status=status_filter,
        error_code=error_code,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 0
    return PaginatedRequestLogsResponse(
        items=[RequestLogItem.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/logs/{request_id}", response_model=RequestLogItem)
async def get_request_log(
    request_id: str,
    db: AsyncSession = Depends(get_db),
    logging_service: LoggingService = Depends(get_logging_service),
) -> RequestLogItem:
    """Retrieve full persisted metadata and linked errors for a single Request ID."""
    record = await logging_service.get_by_request_id(db, request_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Request log '{request_id}' not found.",
        )
    return RequestLogItem.model_validate(record)
