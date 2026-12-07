"""P06: spans and log fields for the triage workflows (spec: docs/specs/triage-telemetry.md).

One in-memory tracer provider for this module, made with Temporal's replay-safe factory."""

import io
import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from scia.triage.telemetry import TraceContextFilter, plugins, setup_tracing
from temporalio.contrib.opentelemetry import OpenTelemetryPlugin, create_tracer_provider
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Replayer, Worker

from scia.router.router import load_router_config
from scia.triage.activities import TriageActivities, load_cases
from scia.triage.fake import fake_parse_completion, fake_triage_completion
from scia.triage.model import CLINICAL_QUEUE, LLM_QUEUE, CaseInput, CaseSettings
from scia.triage.store import init_triage_store
from scia.triage.workflows import WORKFLOWS, CaseTriageWorkflow
from scia.web.logs import JsonFormatter

ROOT = Path(__file__).resolve().parent.parent
CASES = load_cases(ROOT / "data" / "eval" / "scm_cases.jsonl")
CASE = next(c for c in CASES.values() if not c["rule"])
EXPORTER = InMemorySpanExporter()
PROVIDER = create_tracer_provider()
PROVIDER.add_span_processor(SimpleSpanProcessor(EXPORTER))
trace.set_tracer_provider(PROVIDER)


# --- Rule 1 --------------------------------------------------------------------------------

def test_tracing_is_off_without_an_endpoint():
    assert setup_tracing({}, "scia-test") is None
    assert plugins({}) == []


def test_plugin_is_on_with_an_endpoint():
    [plugin] = plugins({"SCIA_OTLP_ENDPOINT": "http://collector:4318"})
    assert isinstance(plugin, OpenTelemetryPlugin)


# --- Rules 3 to 6: a failed parse step, end to end -----------------------------------------

@pytest.fixture
async def failed_case(tmp_path):
    EXPORTER.clear()
    try:
        env = await WorkflowEnvironment.start_time_skipping(
            plugins=[OpenTelemetryPlugin(add_temporal_spans=True)])
    except (OSError, RuntimeError) as exc:
        pytest.skip(f"Temporal test server not available: {exc}")
    init_triage_store(tmp_path / "t.db")
    acts = TriageActivities(
        store=tmp_path / "t.db", cases_path=ROOT / "data" / "eval" / "scm_cases.jsonl",
        router_config=load_router_config(ROOT / "config" / "models.yaml"),
        router_log=tmp_path / "r.db",
        complete_triage=fake_triage_completion, complete_parse=fake_parse_completion)
    pool = ThreadPoolExecutor(4)
    settings = CaseSettings(fail_step="llm_parse", reminder_after_s=60, escalate_after_s=120,
                            deadline_after_s=180)
    async with (Worker(env.client, task_queue=CLINICAL_QUEUE, workflows=WORKFLOWS,
                       activities=acts.clinical(), activity_executor=pool),
                Worker(env.client, task_queue=LLM_QUEUE, activities=acts.llm(),
                       activity_executor=pool)):
        handle = await env.client.start_workflow(
            CaseTriageWorkflow.run, CaseInput(CASE["case_id"], "2026-12-07", settings),
            id=f"triage-{CASE['case_id']}-{uuid.uuid4().hex[:6]}", task_queue=CLINICAL_QUEUE)
        outcome = await handle.result()
        history = await handle.fetch_history()
    await env.shutdown()
    yield handle.id, outcome, history, list(EXPORTER.get_finished_spans())


def named(spans, name):
    return [s for s in spans if s.name == name]


async def test_each_failed_attempt_is_a_span_with_its_cost_and_error_type(failed_case):
    wid, _, _, spans = failed_case
    parse = sorted(named(spans, "scia.llm_parse"), key=lambda s: s.attributes["scia.attempt"])
    assert [s.attributes["scia.attempt"] for s in parse] == [1, 2, 3]
    for s in parse:
        assert s.status.status_code == trace.StatusCode.ERROR
        assert s.attributes["error.type"] == "InjectedFailure"
        assert s.attributes["scia.outcome"] == "error"
        assert s.attributes["scia.cost_usd"] > 0
        assert s.attributes["scia.workflow_id"] == wid
    [triage] = named(spans, "scia.llm_triage")
    assert triage.attributes["scia.outcome"] == "ok"
    assert triage.attributes["scia.input_tokens"] > 0


async def test_the_workflow_spans_name_the_failed_step_attempts_and_cost(failed_case):
    wid, outcome, _, spans = failed_case
    [failed] = named(spans, "scia.step_failed")
    assert (failed.attributes["scia.step"], failed.attributes["scia.attempts"]) == (
        "llm_parse", 3)
    [closed] = named(spans, "scia.case_closed")
    assert closed.attributes["scia.failed_step"] == "llm_parse"
    assert closed.attributes["scia.failed_attempts"] == 3
    assert closed.attributes["scia.cost_usd"] == pytest.approx(outcome.cost_usd)
    assert closed.attributes["scia.workflow_id"] == wid
    # All of the case's spans share one trace: the start of the workflow.
    assert len({s.context.trace_id for s in [*named(spans, "scia.llm_parse"), closed]}) == 1


async def test_no_span_holds_note_text_or_model_text(failed_case):
    _, _, _, spans = failed_case
    words = [CASE["pre_op_note"][:20], "scheduled for", "Label:", "PMH"]
    for s in spans:
        text = json.dumps({k: str(v) for k, v in (s.attributes or {}).items()})
        text += " ".join(str(e.attributes) for e in s.events)
        for w in words:
            assert w not in text, (s.name, w)


async def test_replay_emits_no_spans(failed_case):
    _, _, history, _ = failed_case
    EXPORTER.clear()
    await Replayer(workflows=WORKFLOWS,
                   plugins=[OpenTelemetryPlugin(add_temporal_spans=True)]
                   ).replay_workflow(history)
    assert named(EXPORTER.get_finished_spans(), "scia.case_closed") == []


# --- Rule 7: log fields ---------------------------------------------------------------------

def test_log_line_carries_trace_workflow_and_case_ids():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(TraceContextFilter())
    log = logging.getLogger("scia.test.telemetry")
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    with trace.get_tracer("t").start_as_current_span("s") as span:
        log.info("model step", extra={"workflow_id": "r7-triage-SCM-001",
                                      "case_id": "SCM-001", "step": "llm_parse"})
    line = json.loads(stream.getvalue())
    assert line["trace_id"] == format(span.get_span_context().trace_id, "032x")
    assert (line["workflow_id"], line["case_id"], line["step"]) == (
        "r7-triage-SCM-001", "SCM-001", "llm_parse")
