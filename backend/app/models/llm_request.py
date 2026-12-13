"""ORM model for persisted LLM gateway requests and responses."""

from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin

if TYPE_CHECKING:
    from app.models.application_error import ApplicationError
    from app.models.model import LLMModel
    from app.models.provider import Provider


class LLMRequest(CreatedAtMixin, Base):
    """Immutable audit and telemetry record for every gateway LLM request."""

    __tablename__ = "llm_requests"
    __table_args__ = (
        Index("ix_llm_requests_created_status", "created_at", "status"),
        Index("ix_llm_requests_provider_created", "provider_id", "created_at"),
        Index("ix_llm_requests_model_created", "model_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider_request_id: Mapped[Optional[str]] = mapped_column(
        String(128), nullable=True, index=True
    )

    provider_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("providers.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    model_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("models.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    provider_name: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)

    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    input_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    completion_status: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True, index=True
    )
    response_source: Mapped[str] = mapped_column(
        String(32), default="provider", nullable=False, index=True
    )
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    input_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 8), nullable=True)
    output_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 8), nullable=True)
    estimated_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 8), nullable=True)
    cache_cost_saved: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 8), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)

    provider: Mapped[Optional["Provider"]] = relationship(back_populates="requests")
    model: Mapped[Optional["LLMModel"]] = relationship(back_populates="requests")
    errors: Mapped[List["ApplicationError"]] = relationship(back_populates="request")
