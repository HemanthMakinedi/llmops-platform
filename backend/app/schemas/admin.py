"""Pydantic schemas for audit logs and runtime system configuration."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class AuditLogItem(BaseModel):
    """Serialized immutable audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: str
    change_type: str
    actor: str
    previous_value: Optional[Dict[str, Any]] = None
    new_value: Optional[Dict[str, Any]] = None
    created_at: datetime


class PaginatedAuditLogsResponse(BaseModel):
    """Paginated list of audit log records."""

    items: List[AuditLogItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class SystemConfigItem(BaseModel):
    """Serialized runtime configuration record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    value: Optional[Any] = None
    value_type: str
    description: Optional[str] = None
    is_sensitive: bool
    created_at: datetime
    updated_at: datetime


class SystemConfigUpdateRequest(BaseModel):
    """Payload to update or create a runtime system configuration entry."""

    value: Any
    value_type: str = Field(default="string", max_length=32)
    description: Optional[str] = Field(default=None, max_length=512)
    is_sensitive: bool = False
    actor: str = Field(default="admin", min_length=1, max_length=128)


class ProviderModelCatalogItem(BaseModel):
    """Serialized model metadata exposed for playground and filters."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    display_name: str
    context_window: Optional[int] = None
    is_enabled: bool


class ProviderCatalogItem(BaseModel):
    """Serialized provider with its registered models."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    provider_type: str
    is_enabled: bool
    timeout_seconds: float
    max_retries: int
    models: List[ProviderModelCatalogItem] = []
