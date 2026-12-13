"""OpenTelemetry TracerProvider initialization and span helpers."""

from contextlib import contextmanager
from typing import Any, Iterator, Mapping, Optional

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)

from app.core.config import Settings

_tracer_configured = False


def configure_tracing(settings: Settings) -> TracerProvider:
    """Configure the global OpenTelemetry TracerProvider safely for local or OTLP export."""
    global _tracer_configured
    provider = trace.get_tracer_provider()
    if _tracer_configured and isinstance(provider, TracerProvider):
        return provider

    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            "service.version": settings.app_version,
            "deployment.environment": settings.app_env,
        }
    )
    tracer_provider = TracerProvider(resource=resource)

    if settings.otel_exporter_otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
            OTLPSpanExporter,
        )

        otlp_exporter = OTLPSpanExporter(
            endpoint=settings.otel_exporter_otlp_endpoint,
            insecure=True,
        )
        tracer_provider.add_span_processor(BatchSpanProcessor(otlp_exporter))

    if settings.otel_console_export:
        tracer_provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(tracer_provider)
    _tracer_configured = True
    return tracer_provider


def get_tracer(name: str = "llmops.platform") -> trace.Tracer:
    """Return an OpenTelemetry Tracer instance."""
    return trace.get_tracer(name)


@contextmanager
def traced_span(
    name: str,
    *,
    tracer_name: str = "llmops.platform",
    attributes: Optional[Mapping[str, Any]] = None,
) -> Iterator[trace.Span]:
    """Context manager creating an OpenTelemetry span and setting safe attributes."""
    tracer = get_tracer(tracer_name)
    with tracer.start_as_current_span(name) as span:
        if attributes:
            for key, value in attributes.items():
                if value is not None:
                    span.set_attribute(key, value)
        yield span
