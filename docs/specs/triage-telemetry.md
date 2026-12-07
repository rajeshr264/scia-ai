# Spec: traces and logs for the triage workflows (P06)

- **Status:** Draft, written by Claude under the [durable workflows plan](../plans/durable-workflows.md) (P06), which says to build without waiting. The Developer reviews it in the phase PR.
- **Serves:** [PRD](../PRD.md) R22 (every failure explainable from traces); [ADR-012](../adr/012-observability.md) update of 2026-12-06 (D11).

## Files

| File | What it holds |
|---|---|
| `scia/triage/telemetry.py` | `setup_tracing(environ, service)`, `plugins(environ)`, `TraceContextFilter`, `setup_logging()` |
| `scia/triage/activities.py` | one span per Activity attempt |
| `scia/triage/workflows.py` | `scia.step_failed` and `scia.case_closed` spans, replay-safe |
| `scia/web/logs.py` | `ALLOWED_FIELDS` gains `case_id`, `workflow_id`, `trace_id`, `span_id`, `step`, `attempt`, `outcome` |
| `k8s/workers.yaml` | `SCIA_OTLP_ENDPOINT` to the collector |

## Rules

1. **Off unless asked.** With `SCIA_OTLP_ENDPOINT` unset, no tracer provider and no plugin: tests and laptop runs behave as before.
2. **Replay-safe.** The provider comes from Temporal's `create_tracer_provider`, and the client uses `OpenTelemetryPlugin(add_temporal_spans=True)`, so a replayed workflow does not emit its spans again.
3. **A span per Activity attempt,** named `scia.<step>`, with `scia.step`, `scia.case_id`, `scia.workflow_id`, `scia.attempt`, `scia.outcome` (`ok` or `error`), and on a model step `gen_ai.request.model`, `scia.input_tokens`, `scia.output_tokens`, `scia.cost_usd`. A failed attempt has status ERROR and `error.type`. Its cost is set when the call returned before the failure.
4. **No patient text in a span.** No note, no quote, no model text, no exception message: exceptions are not recorded on spans, only their type.
5. **The workflow's own spans.** When a model step fails for good: `scia.step_failed` with step, attempts and error type. At close: `scia.case_closed` with route, review status, labels, escalation level, model calls, tokens, cost, failed step and attempts, stop reason.
6. **One trace per interaction, joined by workflow ID.** The nightly start is one trace (its children join it); each review Update is another. Every SCIA span carries `scia.workflow_id`, so a Jaeger search on that tag finds all traces for one case.
7. **Logs** are JSON lines from the web app's `JsonFormatter`. A filter adds `trace_id` and `span_id` from the current span, and `workflow_id` and `case_id` inside an Activity.

## Out of scope

Metrics; Loki; spans from the web app's chat (it has its own transcript store).

## Check

Run 20 cases with one case's parse step forced to fail. In Jaeger, a search on that case's `scia.workflow_id` shows three `scia.llm_parse` spans with status ERROR, attempts 1 to 3, each with its cost, and a `scia.case_closed` span with `scia.failed_step=llm_parse` and `scia.failed_attempts=3`. A worker log line for that case has `case_id`, `workflow_id` and `trace_id`.
