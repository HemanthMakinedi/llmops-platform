"""ORM model for configured LLM providers."""

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.llm_request import LLMRequest
    from app.models.model import LLMModel
    from app.models.usage_metric import UsageMetric


class Provider(TimestampMixin, Base):
    """Represents a registered LLM provider backend (e.g. mock, openai-compatible)."""

    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    provider_type: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    timeout_seconds: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    models: Mapped[List["LLMModel"]] = relationship(
        back_populates="provider",
        cascade="all, delete-orphan",
    )
    requests: Mapped[List["LLMRequest"]] = relationship(back_populates="provider")
    usage_metrics: Mapped[List["UsageMetric"]] = relationship(back_populates="provider")
