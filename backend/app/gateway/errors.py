"""Typed exceptions and structured error codes for gateway and provider layers."""

from enum import Enum


class ErrorCode(str, Enum):
    """Standardized structured error codes across gateway and logging layers."""

    RATE_LIMIT = "RATE_LIMIT"
    TIMEOUT = "TIMEOUT"
    NETWORK_ERROR = "NETWORK_ERROR"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    CONFIGURATION_ERROR = "CONFIGURATION_ERROR"


class GatewayError(Exception):
    """Base exception for all LLM Gateway and Provider errors."""

    def __init__(
        self,
        message: str,
        *,
        error_type: str = "GatewayError",
        error_code: ErrorCode = ErrorCode.PROVIDER_ERROR,
        status_code: int = 500,
        is_retryable: bool = False,
        layer: str = "gateway",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_type = error_type
        self.error_code = error_code
        self.status_code = status_code
        self.is_retryable = is_retryable
        self.layer = layer


class ProviderNotFoundError(GatewayError):
    """Raised when the requested provider is not registered."""

    def __init__(self, provider_name: str) -> None:
        super().__init__(
            f"Provider '{provider_name}' was not found.",
            error_type="ProviderNotFoundError",
            error_code=ErrorCode.VALIDATION_ERROR,
            status_code=404,
            is_retryable=False,
            layer="gateway",
        )


class ProviderDisabledError(GatewayError):
    """Raised when the requested provider is disabled."""

    def __init__(self, provider_name: str) -> None:
        super().__init__(
            f"Provider '{provider_name}' is currently disabled.",
            error_type="ProviderDisabledError",
            error_code=ErrorCode.VALIDATION_ERROR,
            status_code=400,
            is_retryable=False,
            layer="gateway",
        )


class ModelNotFoundError(GatewayError):
    """Raised when the requested model is not found or disabled for a provider."""

    def __init__(self, provider_name: str, model_name: str) -> None:
        super().__init__(
            f"Model '{model_name}' is not available for provider '{provider_name}'.",
            error_type="ModelNotFoundError",
            error_code=ErrorCode.VALIDATION_ERROR,
            status_code=404,
            is_retryable=False,
            layer="gateway",
        )


class ProviderConfigurationError(GatewayError):
    """Raised when required provider configuration (such as API key) is missing."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            error_type="ProviderConfigurationError",
            error_code=ErrorCode.CONFIGURATION_ERROR,
            status_code=503,
            is_retryable=False,
            layer="provider",
        )


class ProviderTimeoutError(GatewayError):
    """Raised when an upstream provider request exceeds the configured timeout."""

    def __init__(self, message: str = "Provider request timed out.") -> None:
        super().__init__(
            message,
            error_type="ProviderTimeoutError",
            error_code=ErrorCode.TIMEOUT,
            status_code=504,
            is_retryable=True,
            layer="provider",
        )


class ProviderNetworkError(GatewayError):
    """Raised when an upstream provider call fails due to a network/connection error."""

    def __init__(self, message: str = "Network error communicating with provider.") -> None:
        super().__init__(
            message,
            error_type="ProviderNetworkError",
            error_code=ErrorCode.NETWORK_ERROR,
            status_code=502,
            is_retryable=True,
            layer="provider",
        )


class ProviderRateLimitError(GatewayError):
    """Raised when an upstream provider returns HTTP 429 / rate limit."""

    def __init__(self, message: str = "Provider rate limit exceeded.") -> None:
        super().__init__(
            message,
            error_type="ProviderRateLimitError",
            error_code=ErrorCode.RATE_LIMIT,
            status_code=429,
            is_retryable=True,
            layer="provider",
        )


class ProviderExecutionError(GatewayError):
    """Raised when a provider returns an error response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        is_retryable: bool = True,
    ) -> None:
        super().__init__(
            message,
            error_type="ProviderExecutionError",
            error_code=ErrorCode.PROVIDER_ERROR,
            status_code=status_code,
            is_retryable=is_retryable,
            layer="provider",
        )
