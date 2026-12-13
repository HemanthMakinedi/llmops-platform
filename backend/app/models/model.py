"""ORM model for LLM models exposed by providers."""

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.llm_request import LLMRequest
    from app.models.pricing import ModelPricing
    from app.models.provider import Provider
    from app.models.usage_metric import UsageMetric


class LLMModel(TimestampMixin, Base):
    """Represents a specific model served by a provider."""

    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("provider_id", "name", name="uq_models_provider_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    context_window: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    provider: Mapped["Provider"] = relationship(back_populates="models")
    pricing_entries: Mapped[List["ModelPricing"]] = relationship(
        back_populates="model",
        cascade="all, delete-orphan",
    )
    requests: Mapped[List["LLMRequest"]] = relationship(back_populates="model")
    usage_metrics: Mapped[List["UsageMetric"]] = relationship(back_populates="model")
