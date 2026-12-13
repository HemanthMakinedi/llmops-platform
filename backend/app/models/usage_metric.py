"""ORM model for rolled-up hourly/daily usage and cost metrics."""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.model import LLMModel
    from app.models.provider import Provider


class UsageMetric(TimestampMixin, Base):
    """Materialized aggregation bucket derived strictly from persisted llm_requests."""

    __tablename__ = "usage_metrics"
    __table_args__ = (
        UniqueConstraint(
            "bucket_granularity",
            "bucket_start",
            "provider_id",
            "model_id",
            name="uq_usage_metrics_bucket",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bucket_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    bucket_granularity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("providers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    total_requests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failure_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_estimated_cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 8),
        default=Decimal("0"),
        nullable=False,
    )
    avg_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    provider: Mapped["Provider"] = relationship(back_populates="usage_metrics")
    model: Mapped["LLMModel"] = relationship(back_populates="usage_metrics")
