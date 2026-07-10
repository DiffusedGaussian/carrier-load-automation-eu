"""
OpenTelemetry setup — tracing, metrics, and business instrumentation.

Two independently toggled pipelines:

- **Traces** — exported over OTLP/HTTP when ``MONITORING__OTLP_ENDPOINT`` is
  set (e.g. ``http://tempo:4318`` in docker-compose). FastAPI requests and
  outbound httpx calls (the VIES lookup) are auto-instrumented; the voice-agent
  tool routes add domain attributes (outcome, offer, eligibility, …) to the
  request span so a single trace tells the story of one tool call.

- **Metrics** — exposed for Prometheus scraping at ``/metrics`` when
  ``MONITORING__PROMETHEUS_ENABLED=true``. Business instruments (calls by
  outcome, revenue booked, negotiation rounds) live here next to the standard
  HTTP server metrics.

With both settings off (the default for local dev and tests) every call in
this module is a no-op — instruments come from the OTel no-op providers and
nothing is exported.
"""

import logging
from functools import lru_cache
from types import SimpleNamespace

from opentelemetry import metrics, trace

from config.settings import AppSettings

logger = logging.getLogger(__name__)

_SERVICE_NAME = "carrier-load-api"


def setup_telemetry(app, settings: AppSettings) -> None:
    """Configure OTel providers and instrument the app. Safe to call when disabled."""
    otlp_endpoint = settings.monitoring.otlp_endpoint
    prometheus_enabled = settings.monitoring.prometheus_enabled

    if not otlp_endpoint and not prometheus_enabled:
        logger.info("Telemetry disabled (no OTLP endpoint, Prometheus off)")
        return

    from opentelemetry.sdk.resources import SERVICE_NAME, Resource

    resource = Resource.create({
        SERVICE_NAME: _SERVICE_NAME,
        "service.version": settings.version,
        "deployment.environment": settings.environment.value,
    })

    if otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        tracer_provider = TracerProvider(resource=resource)
        tracer_provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(endpoint=f"{otlp_endpoint.rstrip('/')}/v1/traces")
            )
        )
        trace.set_tracer_provider(tracer_provider)
        logger.info("Tracing enabled — OTLP endpoint %s", otlp_endpoint)

    if prometheus_enabled:
        from opentelemetry.exporter.prometheus import PrometheusMetricReader
        from opentelemetry.sdk.metrics import MeterProvider

        metrics.set_meter_provider(
            MeterProvider(resource=resource, metric_readers=[PrometheusMetricReader()])
        )
        logger.info("Metrics enabled — Prometheus scrape endpoint at /metrics")

    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    FastAPIInstrumentor.instrument_app(app, excluded_urls="health,metrics")
    HTTPXClientInstrumentor().instrument()


@lru_cache()
def get_instruments() -> SimpleNamespace:
    """
    Business metric instruments, created on first use.

    Lazy so they bind to the real MeterProvider set up in ``setup_telemetry``
    (module-import time would be too early and pin them to the no-op provider).
    """
    meter = metrics.get_meter("carrier_load_automation")
    return SimpleNamespace(
        calls_completed=meter.create_counter(
            "calls_completed",
            unit="1",
            description="Completed voice-agent calls, labelled by outcome",
        ),
        revenue_booked=meter.create_counter(
            "revenue_booked_eur",
            unit="1",
            description="Sum of agreed rates (EUR) on booked/transferred calls",
        ),
        negotiation_rounds=meter.create_histogram(
            "negotiation_rounds_per_call",
            unit="1",
            description="Negotiation rounds recorded at call completion",
        ),
        call_duration=meter.create_histogram(
            "call_duration",
            unit="s",
            description="Call duration reported by the voice agent",
        ),
        carrier_verifications=meter.create_counter(
            "carrier_verifications",
            unit="1",
            description="Carrier verification attempts, labelled by result",
        ),
        offers_evaluated=meter.create_counter(
            "negotiation_offers_evaluated",
            unit="1",
            description="Counter-offers evaluated, labelled by decision",
        ),
    )


def set_span_attributes(attributes: dict) -> None:
    """Attach domain attributes to the active request span (no-op when disabled)."""
    span = trace.get_current_span()
    for key, value in attributes.items():
        if value is not None:
            span.set_attribute(key, value)
