"""Traces and log fields for the triage workers (spec docs/specs/triage-telemetry.md).

Off unless SCIA_OTLP_ENDPOINT is set (rule 1). The tracer provider is Temporal's replay-safe
one (rule 2). Spans carry IDs, steps, models, tokens, cost and outcomes: never patient text."""

import logging
import sys
from collections.abc import Mapping
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from temporalio import activity
from temporalio.contrib.opentelemetry import OpenTelemetryPlugin, create_tracer_provider

from scia.web.logs import JsonFormatter

ENDPOINT_VAR = "SCIA_OTLP_ENDPOINT"  # e.g. http://otel-collector.scia-infra.svc.cluster.local:4318
TRACER = "scia.triage"


def setup_tracing(environ: Mapping[str, str], service: str) -> TracerProvider | None:
    endpoint = environ.get(ENDPOINT_VAR)
    if not endpoint:
        return None
    provider = create_tracer_provider(resource=Resource.create({"service.name": service}))
    provider.add_span_processor(BatchSpanProcessor(
        OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces")))
    trace.set_tracer_provider(provider)
    return provider


def plugins(environ: Mapping[str, str]) -> list[Any]:
    return [OpenTelemetryPlugin(add_temporal_spans=True)] if environ.get(ENDPOINT_VAR) else []


def case_id_of(workflow_id: str) -> str:
    """'r7-triage-SCM-001' -> 'SCM-001'. Workflow IDs are built from case IDs (P04 rule 1)."""
    return workflow_id.rsplit("triage-", 1)[-1]


class TraceContextFilter(logging.Filter):
    """Rule 7: trace and span IDs from the current span; workflow and case IDs in an Activity."""

    def filter(self, record: logging.LogRecord) -> bool:
        ctx = trace.get_current_span().get_span_context()
        if ctx.is_valid:
            record.trace_id = format(ctx.trace_id, "032x")
            record.span_id = format(ctx.span_id, "016x")
        if activity.in_activity() and not hasattr(record, "workflow_id"):
            wid = activity.info().workflow_id or ""
            record.workflow_id = wid
            record.case_id = case_id_of(wid)
        return True


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(TraceContextFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)


@contextmanager
def step_span(step: str, case_id: str, workflow_id: str, attempt: int, **extra: Any):
    """Rule 3: one span per Activity attempt. Exceptions set ERROR and error.type only."""
    tracer = trace.get_tracer(TRACER)
    attributes = {"scia.step": step, "scia.case_id": case_id, "scia.workflow_id": workflow_id,
                  "scia.attempt": attempt, **extra}
    with tracer.start_as_current_span(f"scia.{step}", attributes=attributes,
                                      record_exception=False,
                                      set_status_on_exception=False) as span:
        try:
            yield span
        except BaseException as err:
            span.set_attribute("scia.outcome", "error")
            span.set_attribute("error.type", getattr(err, "type", None) or type(err).__name__)
            span.set_status(trace.StatusCode.ERROR)
            raise
        span.set_attribute("scia.outcome", "ok")
