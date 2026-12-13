"""ORM model for structured application and provider error records."""

from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin

if TYPE_CHECKING:
    from app.models.llm_request import LLMRequest


class ApplicationError(CreatedAtMixin, Base):
    """Tracks errors across API, Gateway, Provider, Cache, and Database layers."""

    __tablename__ = "application_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("llm_requests.request_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    trace_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    provider_request_id: Mapped[Optional[str]] = mapped_column(
        String(128), nullable=True, index=True
    )
    layer: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    error_type: Mapped[str] = mapped_column(String(128), nullable=False)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    is_retryable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    request: Mapped[Optional["LLMRequest"]] = relationship(back_populates="errors")
