"""ORM model for database-persisted runtime system configuration."""

from typing import Any, Optional

from sqlalchemy import JSON, Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class SystemConfig(TimestampMixin, Base):
    """Stores runtime configuration entries manageable via database and audited."""

    __tablename__ = "system_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    value: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    value_type: Mapped[str] = mapped_column(String(32), default="string", nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
