"""Provider registry mapping provider types to concrete BaseProvider instances."""

from typing import Dict, Optional

import httpx

from app.core.config import Settings
from app.gateway.errors import ProviderNotFoundError
from app.providers.base import BaseProvider
from app.providers.mock_provider import MockProvider
from app.providers.openai_provider import OpenAICompatibleProvider


class ProviderRegistry:
    """Resolves concrete provider adapters from configuration or test overrides."""

    def __init__(
        self,
        settings: Settings,
        *,
        overrides: Optional[Dict[str, BaseProvider]] = None,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._settings = settings
        self._providers: Dict[str, BaseProvider] = {
            "mock": MockProvider(latency_ms=settings.mock_provider_latency_ms),
            "openai_compatible": OpenAICompatibleProvider(
                base_url=settings.openai_compatible_base_url,
                api_key=settings.openai_compatible_api_key,
                http_client=http_client,
            ),
        }
        if overrides:
            self._providers.update(overrides)

    def get(self, provider_type: str, base_url: Optional[str] = None) -> BaseProvider:
        """Return a configured provider adapter for the given provider_type."""
        if provider_type not in self._providers:
            raise ProviderNotFoundError(provider_type)

        adapter = self._providers[provider_type]
        if (
            provider_type == "openai_compatible"
            and base_url
            and isinstance(adapter, OpenAICompatibleProvider)
            and base_url.rstrip("/") != adapter.base_url
        ):
            return OpenAICompatibleProvider(
                base_url=base_url,
                api_key=self._settings.openai_compatible_api_key,
                http_client=adapter._external_client,
            )
        return adapter

    def register(self, provider_type: str, provider: BaseProvider) -> None:
        """Register or replace a provider adapter (useful for testing/extensibility)."""
        self._providers[provider_type] = provider
