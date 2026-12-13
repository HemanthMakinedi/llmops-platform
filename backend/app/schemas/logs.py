"""Pydantic schemas for request log search, detail views, and errors."""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class ApplicationErrorSchema(BaseModel):
    """Serialized ApplicationError associated with a request."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: Optional[str] = None
    trace_id: Optional[str] = None
    provider_request_id: Optional[str] = None
    layer: str
    error_code: str
    error_type: str
    error_message: str
    is_retryable: bool
    created_at: datetime


class RequestLogItem(BaseModel):
    """Serialized LLMRequest record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: str
    trace_id: str
    provider_request_id: Optional[str] = None
    provider_name: str
    model_name: str
    prompt: str
    response: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    latency_ms: float
    retry_count: int
    cache_hit: bool
    status: str
    completion_status: Optional[str] = None
    response_source: str
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    input_cost: Optional[Decimal] = None
    output_cost: Optional[Decimal] = None
    estimated_cost: Optional[Decimal] = None
    cache_cost_saved: Optional[Decimal] = None
    currency: Optional[str] = None
    created_at: datetime
    errors: List[ApplicationErrorSchema] = []


class PaginatedRequestLogsResponse(BaseModel):
    """Paginated list of persisted request logs."""

    items: List[RequestLogItem]
    total: int
    page: int
    page_size: int
    total_pages: int
