"""Immutable administrative audit trail and runtime config service."""

import logging
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import sanitize_mapping
from app.models.audit_log import AuditLog
from app.models.system_config import SystemConfig

logger = logging.getLogger("app.audit")


class AuditService:
    """Writes and queries append-only audit logs for administrative changes."""

    async def record_change(
        self,
        session: AsyncSession,
        *,
        entity_type: str,
        entity_id: str,
        change_type: str,
        actor: str = "system",
        previous_value: Optional[dict[str, Any]] = None,
        new_value: Optional[dict[str, Any]] = None,
        commit: bool = True,
    ) -> AuditLog:
        """Persist an immutable audit log record with sensitive fields masked."""
        safe_prev = sanitize_mapping(previous_value) if previous_value is not None else None
        safe_new = sanitize_mapping(new_value) if new_value is not None else None

        entry = AuditLog(
            entity_type=entity_type,
            entity_id=entity_id,
            change_type=change_type,
            actor=actor,
            previous_value=safe_prev,
            new_value=safe_new,
        )
        session.add(entry)
        if commit:
            await session.commit()
            await session.refresh(entry)
        else:
            await session.flush()

        logger.info(
            "Administrative audit event recorded",
            extra={
                "entity_type": entity_type,
                "entity_id": entity_id,
                "change_type": change_type,
                "actor": actor,
            },
        )
        return entry

    async def list_audit_logs(
        self,
        session: AsyncSession,
        *,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
        change_type: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[AuditLog], int]:
        """Search and paginate immutable administrative audit records."""
        conditions = []
        if entity_type:
            conditions.append(AuditLog.entity_type == entity_type)
        if entity_id:
            conditions.append(AuditLog.entity_id == entity_id)
        if change_type:
            conditions.append(AuditLog.change_type == change_type)

        count_stmt = select(func.count(AuditLog.id))
        if conditions:
            count_stmt = count_stmt.where(*conditions)
        total = int((await session.scalar(count_stmt)) or 0)

        offset = (page - 1) * page_size
        stmt = (
            select(AuditLog)
            .where(*conditions)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        items = list((await session.scalars(stmt)).all())
        return items, total

    async def list_system_config(self, session: AsyncSession) -> list[SystemConfig]:
        """Return all runtime system configuration entries ordered by key."""
        stmt = select(SystemConfig).order_by(SystemConfig.key.asc())
        return list((await session.scalars(stmt)).all())

    async def upsert_system_config(
        self,
        session: AsyncSession,
        *,
        key: str,
        value: Any,
        value_type: str = "string",
        description: Optional[str] = None,
        is_sensitive: bool = False,
        actor: str = "admin",
    ) -> tuple[SystemConfig, AuditLog]:
        """Create or update a runtime system configuration entry and log an immutable audit record."""
        existing = await session.scalar(select(SystemConfig).where(SystemConfig.key == key))
        if existing is None:
            config_row = SystemConfig(
                key=key,
                value=value,
                value_type=value_type,
                description=description,
                is_sensitive=is_sensitive,
            )
            session.add(config_row)
            await session.flush()
            audit_entry = await self.record_change(
                session,
                entity_type="system_config",
                entity_id=key,
                change_type="create",
                actor=actor,
                previous_value=None,
                new_value={"value": "[REDACTED]" if is_sensitive else value, "value_type": value_type},
                commit=False,
            )
        else:
            prev_val = "[REDACTED]" if existing.is_sensitive else existing.value
            existing.value = value
            if description is not None:
                existing.description = description
            audit_entry = await self.record_change(
                session,
                entity_type="system_config",
                entity_id=key,
                change_type="update",
                actor=actor,
                previous_value={"value": prev_val},
                new_value={"value": "[REDACTED]" if existing.is_sensitive else value},
                commit=False,
            )
            config_row = existing

        await session.commit()
        await session.refresh(config_row)
        await session.refresh(audit_entry)
        return config_row, audit_entry
