"""Pydantic schemas for LLM Gateway completion requests and responses."""

from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.providers.base import FaultSimulationType


class CompletionRequest(BaseModel):
    """Inbound completion request payload."""

    prompt: str = Field(..., min_length=1, max_length=100_000)
    provider: Optional[str] = Field(default=None, max_length=64)
    model: Optional[str] = Field(default=None, max_length=128)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(default=None, ge=1, le=32_768)
    timeout_seconds: Optional[float] = Field(default=None, gt=0.0, le=300.0)
    use_cache: bool = Field(
        default=True,
        description="Whether to check/populate the optional cache layer for this request.",
    )
    simulate_fault: Optional[FaultSimulationType] = Field(
        default=None,
        description="Fault simulation mode (effective only for MockProvider).",
    )
    simulate_fail_attempts: int = Field(
        default=0,
        ge=0,
        le=10,
        description="Number of initial attempts to fail before succeeding (MockProvider only).",
    )
    simulate_no_usage: bool = Field(
        default=False,
        description="Simulate a provider omitting token usage metadata (MockProvider only).",
    )

    @field_validator("prompt")
    @classmethod
    def validate_prompt_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Prompt must contain non-whitespace characters.")
        return value


class TokenUsageResponse(BaseModel):
    """Normalized token usage block; never fabricates unavailable usage."""

    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    status: Literal["available", "unavailable"]


class EstimatedCostResponse(BaseModel):
    """Normalized estimated cost breakdown; fields remain None when uncomputable."""

    input_cost: Optional[Decimal] = None
    output_cost: Optional[Decimal] = None
    estimated_cost: Optional[Decimal] = None
    cache_cost_saved: Optional[Decimal] = None
    currency: Optional[str] = None
    label: str = "Estimated Cost"
    status: Literal["available", "unavailable", "unpriced"]


class CompletionResponse(BaseModel):
    """Normalized gateway completion response."""

    request_id: str
    trace_id: str
    provider_request_id: Optional[str] = None
    provider: str
    model: str
    response: str
    completion_status: Optional[str] = None
    response_source: str
    usage: TokenUsageResponse
    cost: EstimatedCostResponse
    latency_ms: float
    retry_count: int
    status: Literal["success"]
