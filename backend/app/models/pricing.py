"""ORM model for time-versioned model token pricing."""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, utc_now

if TYPE_CHECKING:
    from app.models.model import LLMModel


class ModelPricing(CreatedAtMixin, Base):
    """Stores configurable per-million-token pricing with effective dates."""

    __tablename__ = "model_pricing"
    __table_args__ = (
        Index("ix_model_pricing_model_effective", "model_id", "effective_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    input_price_per_million: Mapped[Decimal] = mapped_column(
        Numeric(12, 6),
        nullable=False,
    )
    output_price_per_million: Mapped[Decimal] = mapped_column(
        Numeric(12, 6),
        nullable=False,
    )
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    effective_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    model: Mapped["LLMModel"] = relationship(back_populates="pricing_entries")
