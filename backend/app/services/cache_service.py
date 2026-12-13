"""Optional Redis caching service with hit/miss/ratio tracking even when Redis is disabled."""

import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Any, Optional

from app.core.config import Settings
from app.observability.metrics import MetricsCollector, get_metrics_collector
from app.providers.base import ProviderResult, ProviderUsage

logger = logging.getLogger("app.cache")


@dataclass(frozen=True)
class CacheStats:
    """Snapshot of cache performance counters."""

    enabled: bool
    backend: str
    cache_hits: int
    cache_misses: int
    cache_hit_ratio: float


class CacheService:
    """Optional Redis cache wrapper that tracks hits, misses, and hit ratio unconditionally."""

    def __init__(
        self,
        settings: Settings,
        *,
        metrics: Optional[MetricsCollector] = None,
        redis_client: Optional[Any] = None,
    ) -> None:
        self._settings = settings
        self._metrics = metrics or get_metrics_collector()
        self._redis_client = redis_client
        self._hits = 0
        self._misses = 0

    @property
    def enabled(self) -> bool:
        """Whether Redis caching is enabled by configuration."""
        return bool(self._settings.redis_enabled)

    def _get_client(self) -> Optional[Any]:
        if not self.enabled:
            return None
        if self._redis_client is None:
            import redis.asyncio as redis_async

            self._redis_client = redis_async.from_url(
                self._settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
        return self._redis_client

    @staticmethod
    def build_completion_key(
        *,
        provider: str,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: Optional[int],
    ) -> str:
        """Build a deterministic SHA-256 cache key for completion requests."""
        raw = json.dumps(
            {
                "provider": provider,
                "model": model,
                "prompt": prompt,
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
            sort_keys=True,
        )
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return f"llmops:completion:{digest}"

    def _record_hit(self) -> None:
        self._hits += 1
        self._metrics.record_cache_hit()

    def _record_miss(self) -> None:
        self._misses += 1
        self._metrics.record_cache_miss()

    async def get_completion(self, key: str) -> Optional[ProviderResult]:
        """Look up a cached completion result; tracks misses even when Redis is disabled."""
        client = self._get_client()
        if client is None:
            self._record_miss()
            return None

        try:
            raw = await client.get(key)
        except Exception as exc:
            logger.warning("Redis cache get failed; bypassing cache: %s", exc)
            self._record_miss()
            return None

        if not raw:
            self._record_miss()
            return None

        try:
            data = json.loads(raw)
            usage_data = data.get("usage")
            usage = (
                ProviderUsage(
                    input_tokens=usage_data.get("input_tokens"),
                    output_tokens=usage_data.get("output_tokens"),
                    total_tokens=usage_data.get("total_tokens"),
                )
                if isinstance(usage_data, dict)
                else None
            )
            result = ProviderResult(
                content=data["content"],
                provider=data["provider"],
                model=data["model"],
                provider_request_id=data.get("provider_request_id"),
                completion_status=data.get("completion_status"),
                usage=usage,
                raw_metadata=data.get("raw_metadata") or {},
            )
            self._record_hit()
            return result
        except Exception as exc:
            logger.warning("Corrupt cache payload ignored for %s: %s", key, exc)
            self._record_miss()
            return None

    async def set_completion(
        self,
        key: str,
        result: ProviderResult,
        *,
        ttl_seconds: Optional[int] = None,
    ) -> bool:
        """Store a normalized ProviderResult in Redis when enabled."""
        client = self._get_client()
        if client is None:
            return False

        payload = {
            "content": result.content,
            "provider": result.provider,
            "model": result.model,
            "provider_request_id": result.provider_request_id,
            "completion_status": result.completion_status,
            "usage": (
                {
                    "input_tokens": result.usage.input_tokens,
                    "output_tokens": result.usage.output_tokens,
                    "total_tokens": result.usage.total_tokens,
                }
                if result.usage is not None
                else None
            ),
            "raw_metadata": result.raw_metadata,
        }
        ttl = ttl_seconds or self._settings.cache_ttl_seconds
        try:
            await client.set(key, json.dumps(payload), ex=ttl)
            return True
        except Exception as exc:
            logger.warning("Redis cache set failed: %s", exc)
            return False

    async def get_json(self, key: str) -> Optional[Any]:
        """Fetch a cached JSON payload (e.g. analytics or metadata); tracks hits/misses."""
        client = self._get_client()
        if client is None:
            self._record_miss()
            return None

        try:
            raw = await client.get(key)
        except Exception as exc:
            logger.warning("Redis JSON cache get failed: %s", exc)
            self._record_miss()
            return None

        if not raw:
            self._record_miss()
            return None

        try:
            data = json.loads(raw)
            self._record_hit()
            return data
        except Exception:
            self._record_miss()
            return None

    async def set_json(
        self,
        key: str,
        value: Any,
        *,
        ttl_seconds: Optional[int] = None,
    ) -> bool:
        """Store a JSON-serializable payload in Redis when enabled."""
        client = self._get_client()
        if client is None:
            return False
        ttl = ttl_seconds or self._settings.analytics_cache_ttl_seconds
        try:
            await client.set(key, json.dumps(value, default=str), ex=ttl)
            return True
        except Exception as exc:
            logger.warning("Redis JSON cache set failed: %s", exc)
            return False

    def get_stats(self) -> CacheStats:
        """Return cache hits, misses, and hit ratio."""
        total = self._hits + self._misses
        ratio = round(self._hits / total, 4) if total > 0 else 0.0
        return CacheStats(
            enabled=self.enabled,
            backend="redis" if self.enabled else "disabled",
            cache_hits=self._hits,
            cache_misses=self._misses,
            cache_hit_ratio=ratio,
        )

    def reset_stats(self) -> None:
        """Reset in-memory hit/miss counters (primarily for test isolation)."""
        self._hits = 0
        self._misses = 0

    async def close(self) -> None:
        """Close the underlying Redis client if one was opened."""
        if self._redis_client is not None and hasattr(self._redis_client, "aclose"):
            await self._redis_client.aclose()
            self._redis_client = None


_cache_service: Optional[CacheService] = None


def get_cache_service(settings: Settings) -> CacheService:
    """Return process-wide CacheService singleton."""
    global _cache_service
    if _cache_service is None:
        _cache_service = CacheService(settings=settings)
    return _cache_service


def reset_cache_service() -> None:
    """Reset the singleton CacheService (used in tests)."""
    global _cache_service
    _cache_service = None
