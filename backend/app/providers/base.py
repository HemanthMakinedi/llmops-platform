"""Provider abstraction contract and normalized ProviderResult model."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

FaultSimulationType = Literal["timeout", "provider_error", "network_error", "rate_limit"]


@dataclass(frozen=True)
class ProviderRequest:
    """Normalized input payload passed from the LLM Gateway to a provider."""

    prompt: str
    model: str
    temperature: float = 0.7
    max_tokens: Optional[int] = None
    timeout_seconds: float = 30.0
    simulate_fault: Optional[FaultSimulationType] = None
    simulate_fail_attempts: int = 0
    simulate_no_usage: bool = False
    attempt: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderUsage:
    """Normalized token usage returned by a provider when available."""

    input_tokens: Optional[int]
    output_tokens: Optional[int]
    total_tokens: Optional[int]


@dataclass(frozen=True)
class ProviderResult:
    """Normalized response contract returned by every provider implementation."""

    content: str
    provider: str
    model: str
    provider_request_id: Optional[str] = None
    completion_status: Optional[str] = "stop"
    usage: Optional[ProviderUsage] = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class BaseProvider(ABC):
    """Abstract base class all LLM providers must implement."""

    provider_name: str

    @abstractmethod
    async def generate(self, request: ProviderRequest) -> ProviderResult:
        """Execute a completion request and return a normalized ProviderResult."""
        raise NotImplementedError
