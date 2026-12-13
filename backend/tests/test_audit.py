"""Tests for Phase 4 AuditService and AuditLog immutability."""

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.services.audit_service import AuditService


async def test_system_config_update_creates_searchable_audit_trail(
    client: httpx.AsyncClient,
) -> None:
    update_resp = await client.put(
        "/api/v1/admin/config/gateway.timeout_seconds",
        json={
            "value": 45.0,
            "value_type": "float",
            "description": "Increased timeout for slow models",
            "actor": "platform-admin",
        },
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["value"] == 45.0

    audit_resp = await client.get(
        "/api/v1/audit-logs",
        params={"entity_type": "system_config", "entity_id": "gateway.timeout_seconds"},
    )
    assert audit_resp.status_code == 200
    data = audit_resp.json()
    assert data["total"] == 1
    entry = data["items"][0]
    assert entry["change_type"] == "update"
    assert entry["actor"] == "platform-admin"
    assert entry["previous_value"] == {"value": 30.0}
    assert entry["new_value"] == {"value": 45.0}


async def test_sensitive_config_values_are_masked_in_audit_and_api(
    client: httpx.AsyncClient,
) -> None:
    resp = await client.put(
        "/api/v1/admin/config/external.webhook_secret",
        json={
            "value": "super-secret-value",
            "value_type": "string",
            "is_sensitive": True,
            "actor": "sec-admin",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["value"] == "[REDACTED]"

    cfg_list = (await client.get("/api/v1/admin/config")).json()
    secret_entry = next(item for item in cfg_list if item["key"] == "external.webhook_secret")
    assert secret_entry["value"] == "[REDACTED]"

    audit_resp = await client.get(
        "/api/v1/audit-logs",
        params={"entity_id": "external.webhook_secret"},
    )
    audit_entry = audit_resp.json()["items"][0]
    assert audit_entry["new_value"]["value"] == "[REDACTED]"


async def test_audit_log_records_are_immutable(db_session: AsyncSession) -> None:
    service = AuditService()
    entry = await service.record_change(
        db_session,
        entity_type="pricing",
        entity_id="mock-gpt-4o",
        change_type="update",
        actor="admin",
        previous_value={"input_price": "0.0"},
        new_value={"input_price": "0.5"},
    )

    entry_id = entry.id
    loaded = await db_session.scalar(select(AuditLog).where(AuditLog.id == entry_id))
    assert loaded is not None

    loaded.actor = "tampered-actor"
    with pytest.raises(PermissionError, match="immutable"):
        await db_session.flush()
    await db_session.rollback()

    loaded_again = await db_session.scalar(select(AuditLog).where(AuditLog.id == entry_id))
    assert loaded_again is not None
    await db_session.delete(loaded_again)
    with pytest.raises(PermissionError, match="immutable"):
        await db_session.flush()
    await db_session.rollback()
