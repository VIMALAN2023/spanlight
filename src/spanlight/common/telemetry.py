"""OpenTelemetry setup.

Every service calls `setup_tracing(service_name)` once at startup. Spans go to the OTel
Collector over OTLP/HTTP (`OTEL_EXPORTER_OTLP_ENDPOINT`, default http://localhost:4318).
Nothing here is Spanlight-specific: point the endpoint at any OTLP backend and the
traces still make sense, because the attributes follow the GenAI semantic conventions.
"""

from __future__ import annotations

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from spanlight import __version__
from spanlight.common.config import get_settings

_configured = False


def setup_tracing(service_name: str, *, processor: SpanProcessor | None = None) -> TracerProvider:
    """Install a global TracerProvider for this process.

    `processor` lets tests plug in an in-memory exporter. Without it, spans are exported
    over OTLP unless `SPANLIGHT_OTEL_DISABLED` is set.
    """
    global _configured
    settings = get_settings()
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": __version__,
            "deployment.environment.name": settings.environment,
        }
    )
    provider = TracerProvider(resource=resource)
    if processor is not None:
        provider.add_span_processor(processor)
    elif not os.getenv("SPANLIGHT_OTEL_DISABLED"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))

    if not _configured:
        trace.set_tracer_provider(provider)
        _configured = True
    return provider


def preview(text: str | None) -> str:
    """Truncate content for a span attribute, or drop it when content capture is off."""
    settings = get_settings()
    if not settings.capture_content or text is None:
        return ""
    limit = settings.content_max_chars
    return text if len(text) <= limit else text[: limit - 1] + "…"
