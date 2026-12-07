# ADR-012: Which tool shows the assistant's chain of actions?

- **Status:** Draft until 2026-12-06; see the dated update under Decision: OpenTelemetry and Jaeger (D11).
- **Date drafted:** 2026-11-20

## Question

Later, which observability tool is hooked up to SCIA, and what must SCIA record now so the hookup is small?

## Why it matters

When an answer is wrong, the cause is somewhere in the chain: the question, a model call, a tool call, a guard decision, the next model call. Reading that chain is how bugs are found and how eval failures are explained. The Developer wants to filter the chain for one user question and see which actions ran one after another and which ran at the same time.

## How these tools see a chain

They draw a **trace**: a tree of steps for one request. Each step, called a span, has a start time, an end time and a parent, which is the step that caused it.

- **One after another:** a step starts after the step before it ends.
- **At the same time:** two steps under the same parent have overlapping times.

With one agent, steps run at the same time only when the model asks for several tools in one reply.

## What SCIA records from the start

[PRD](../PRD.md) R5a already asks the transcript store to keep, for each step: the request ID, its own ID, its parent's ID, what kind of step it is, the agent ID, and the start and end times. With those fields the hookup is an export of records SCIA already has.

## Options

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. Own transcript store only | Query the transcript SQLite file by hand. This is the state today. | Nothing extra to run. | No picture of the chain. Slow to read. |
| B. Langfuse, self-hosted | An open-source tracing and eval platform run on your own machine. | Traces stay local. Widely used. Also compares eval runs over time. | Several services to run in Docker. |
| C. Arize Phoenix, local | A tracing and eval app that runs on your own machine. The Developer has used Arize's open-source tooling before. | Traces stay local. Light to start. | Its license is source-available, not an approved open-source license. Check that this suits a public repo's story. |
| D. A hosted tool | A vendor's cloud service, such as LangSmith or Braintrust. | No setup. | Traces hold patient data and would leave the machine. Weak for this demo's story. |

## Sub-questions

1. **Common format.** OpenTelemetry has a set of naming rules for model and agent steps. Tools that read it can be swapped without changing SCIA. Sources disagree on whether those rules are final yet, so check their status when this is picked up. Should SCIA's export use that format?
2. **Patient data in traces.** A trace holds full prompts and tool results. Is the tool only ever run locally? Is PII masking ([ADR-011](011-pii-masking.md)) applied before export?
3. **One tool or two.** The same tools also store eval results over time. Should the observability tool and the eval results viewer be the same tool?

## What the Developer has said so far

- "Debug design as a backlog item: I want an observability tool for AI agents hooked up so I can filter the agentic chain of actions and be able to see what were the parallel and serial actions taken based on one user query."
- Earlier, in the evals repo: wants an eval platform to compare runs over time.

## Recommendation

Record the step fields now (R5a). Later, pick a tool that runs on your own machine, option B or C, and export in the common format so the choice can change later. Option D does not fit a demo about keeping patient data inside.

## Decision

_The Developer writes this._

### Update, 2026-12-06: OpenTelemetry, with Jaeger as the trace store

Picked by the Developer on 2026-12-04 ([decision log](../devlog/2026-12-04-temporal-containers-simulation-decisions.md), picks 14 and 15) and set as D11 in the [durable workflows plan](../plans/durable-workflows.md). Drafted by Claude for his review. Serves [PRD](../PRD.md) R22 (every failure explainable from traces).

- **Decided (D11):** spans in OpenTelemetry, sent through an OpenTelemetry collector to **Jaeger**. One trace per workflow interaction, joined by workflow ID, so all traces for one case can be found together.
- **What a span holds:** step, model, tokens, cost, attempt number, outcome and error type. **No patient text** (plan rule A9); the transcript store stays the place for content ([ADR-007](007-audit-log.md)).
- **Temporal:** its Python SDK's OpenTelemetry plugin, with the replay-safe tracer provider, so a replay doesn't emit spans twice.
- **Logs:** JSON, with case ID, workflow ID and trace ID added to the allowed fields.
- **Built so far (P01):** the collector and Jaeger v2 run in laptop k3s; a test span went through to Jaeger ([cluster services](../specs/cluster-services.md)). Nothing in SCIA sends spans yet (P06).
- **Not chosen now:** Loki for logs, unless time allows; a hosted tracing service.

**Built 2026-12-07 (P06, [spec](../specs/triage-telemetry.md)), drafted by Claude for review:** the triage workers send spans through the collector to Jaeger with Temporal's `OpenTelemetryPlugin` and replay-safe tracer provider. Each Activity attempt is a span with step, attempt, outcome, error type, model, tokens and cost. The workflow adds `scia.step_failed` and `scia.case_closed`. For a case whose parse step failed three times in a drill (run r7), the one trace showed the failed step, all three attempts with their cost, and the close. Worker logs are JSON with case ID, workflow ID and trace ID.


_Fill in after the decision._

## Sources

- MLflow, "Best Open-Source LLM Tracing Tools in 2026": https://mlflow.org/articles/tags/llm-tracing-platforms/
- MLflow, "Top 5 Agent Observability Tools in 2026": https://mlflow.org/top-5-agent-observability-tools/
- OpenObserve, "Langfuse alternatives": https://openobserve.ai/blog/langfuse-alternatives/
- "OpenTelemetry GenAI Semantic Conventions" (dev.to): https://dev.to/gabrielanhaia/opentelemetry-genai-semantic-conventions-your-llm-traces-should-look-like-this-in-2026-3ff6
