"""Prometheus metrics registry and recording helpers."""

from typing import Optional

from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest

LATENCY_BUCKETS = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
    20.0,
    30.0,
    60.0,
)


class MetricsCollector:
    """Encapsulates Prometheus counters and histograms for LLMOps observability."""

    def __init__(self, registry: Optional[CollectorRegistry] = None) -> None:
        self.registry = registry or CollectorRegistry(auto_describe=True)

        self.request_count = Counter(
            "request_count",
            "Total number of LLM gateway requests",
            labelnames=("provider", "model", "status"),
            registry=self.registry,
        )
        self.success_count = Counter(
            "success_count",
            "Total number of successful LLM gateway requests",
            labelnames=("provider", "model"),
            registry=self.registry,
        )
        self.failure_count = Counter(
            "failure_count",
            "Total number of failed LLM gateway requests",
            labelnames=("provider", "model", "error_code"),
            registry=self.registry,
        )
        self.request_latency_seconds = Histogram(
            "request_latency_seconds",
            "LLM gateway request latency in seconds",
            labelnames=("provider", "model"),
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.provider_errors = Counter(
            "provider_errors",
            "Total provider errors encountered (including retries)",
            labelnames=("provider", "error_code"),
            registry=self.registry,
        )
        self.token_usage = Counter(
            "token_usage",
            "Total tokens processed when reported by provider",
            labelnames=("provider", "model", "token_type"),
            registry=self.registry,
        )
        self.estimated_cost = Counter(
            "estimated_cost",
            "Cumulative estimated cost in configured currency",
            labelnames=("provider", "model", "currency"),
            registry=self.registry,
        )
        self.cache_cost_saved = Counter(
            "cache_cost_saved",
            "Cumulative upstream estimated cost saved by cache hits",
            labelnames=("provider", "model", "currency"),
            registry=self.registry,
        )
        self.cache_hits = Counter(
            "cache_hits",
            "Total cache hits across gateway and analytics lookups",
            registry=self.registry,
        )
        self.cache_misses = Counter(
            "cache_misses",
            "Total cache misses across gateway and analytics lookups",
            registry=self.registry,
        )

    def record_success(
        self,
        *,
        provider: str,
        model: str,
        latency_ms: float,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
        total_tokens: Optional[int] = None,
        estimated_cost_amount: Optional[float] = None,
        cache_cost_saved_amount: Optional[float] = None,
        currency: Optional[str] = None,
        response_source: str = "provider",
    ) -> None:
        """Record Prometheus metrics for a successful completion without billing cache hits."""
        self.request_count.labels(provider=provider, model=model, status="success").inc()
        self.success_count.labels(provider=provider, model=model).inc()
        self.request_latency_seconds.labels(provider=provider, model=model).observe(
            max(0.0, latency_ms / 1000.0)
        )

        if response_source == "cache":
            if cache_cost_saved_amount is not None and cache_cost_saved_amount > 0:
                self.cache_cost_saved.labels(
                    provider=provider,
                    model=model,
                    currency=currency or "USD",
                ).inc(cache_cost_saved_amount)
            return

        if input_tokens is not None and input_tokens > 0:
            self.token_usage.labels(provider=provider, model=model, token_type="input").inc(
                input_tokens
            )
        if output_tokens is not None and output_tokens > 0:
            self.token_usage.labels(provider=provider, model=model, token_type="output").inc(
                output_tokens
            )
        if total_tokens is not None and total_tokens > 0:
            self.token_usage.labels(provider=provider, model=model, token_type="total").inc(
                total_tokens
            )
        if estimated_cost_amount is not None and estimated_cost_amount > 0:
            self.estimated_cost.labels(
                provider=provider,
                model=model,
                currency=currency or "USD",
            ).inc(estimated_cost_amount)

    def record_failure(
        self,
        *,
        provider: str,
        model: str,
        status: str,
        error_code: str,
        latency_ms: float,
    ) -> None:
        """Record Prometheus metrics for a failed or timed-out completion."""
        self.request_count.labels(provider=provider, model=model, status=status).inc()
        self.failure_count.labels(
            provider=provider,
            model=model,
            error_code=error_code,
        ).inc()
        self.request_latency_seconds.labels(provider=provider, model=model).observe(
            max(0.0, latency_ms / 1000.0)
        )

    def record_provider_error(self, *, provider: str, error_code: str) -> None:
        """Record an individual provider error attempt (including retries)."""
        self.provider_errors.labels(provider=provider, error_code=error_code).inc()

    def record_cache_hit(self) -> None:
        """Increment Prometheus cache_hits counter."""
        self.cache_hits.inc()

    def record_cache_miss(self) -> None:
        """Increment Prometheus cache_misses counter."""
        self.cache_misses.inc()

    def export_latest(self) -> bytes:
        """Render all registered Prometheus metrics in text exposition format."""
        return generate_latest(self.registry)


_default_collector = MetricsCollector()


def get_metrics_collector() -> MetricsCollector:
    """Return the singleton MetricsCollector instance."""
    return _default_collector
