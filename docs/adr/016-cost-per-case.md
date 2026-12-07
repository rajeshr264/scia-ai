# ADR-016: How is the cost of each case tracked, and which model does each step use?

- **Status:** Decided for cost tracking and one model (D5, D6, D13). **Proposed** for model routing, which is backlog until the model evals. Drafted by Claude on 2026-12-06 from the [durable workflows plan](../plans/durable-workflows.md); the Developer reviews it.
- **Date drafted:** 2026-12-06
- **Serves:** [PRD](../PRD.md) R9 (router), R20 (triage workflow), R22 (operational goal: cost per case known).

## Question

A triage case makes several model calls: triage, then parse, and more when a call is retried. What does one case cost, who caps it, and which model runs each step?

## Why it matters

A hospital asks what the automation costs per case before it asks how clever it is. Stanford's triage paper does not report cost ([PRD](../PRD.md) section 2, use case 2). A retry after a worker dies can pay for the same call twice; without per-case numbers, that cost is invisible.

## Options

| Option | What it is | Gain | Cost |
|---|---|---|---|
| A. Router log only | Keep today's `calls` table; add up by request | Already built | No case or step in the row; retries can't be told apart |
| B. Per case, from each Activity | Every model Activity returns tokens and cost; the workflow keeps a running total per case and step | Cost per case, per step and per retry, in history and traces | One more field in each Activity result |
| C. A billing service | Separate service reads usage | Fits a big platform | Far too much for SCIA |

## Decision

**Decided (D5, D6, D13), 2026-12-05, from the Developer's plan:**

1. **Option B.** Every model Activity returns tokens and cost, from LiteLLM's cost data checked against the published price ([containerize spec, section G](../specs/containerize-phase1.md)). The workflow keeps a running total per case.
2. **A per-case cost limit** sends the case to human review instead of more model calls.
3. **One model for now (D5):** the Haiku model SCIA already uses (`haiku`, Claude Haiku 5.5), through LiteLLM. Each model call is its own Activity, so it shows in history and traces.
4. **Retries belong to Temporal only (D6).** LiteLLM retries are off, so every paid try is one Activity attempt that history counts.
5. **Spend cap (D13):** a fake model for builds, tests and drills; real models only in marked runs, with a hard cap of $5 a day across all providers, from a spend file.

**Proposed: model routing is backlog.** Routing between models waits for the model evals (plan Part D, bake-off B2). Before routing, those evals must show, on the 200 labeled cases: accuracy, sensitivity and specificity per group; the parse-failure rate; cost per case; latency p50 and p95.

### Update, 2026-12-07: built in P05

Drafted by Claude; the Developer reviews it. Cost tracking (options B, 1 to 5 above) is built: [cost-tracking spec](../specs/cost-tracking.md). The per-case limit and the daily cap each send a case to review with label Maybe (`stop_reason` `cost_limit` or `spend_cap`). `scripts/cost_report.py` gives cost per case, step and run, and checks that the totals add up. One finding from the P04 crash run: a model call cut off by a crash leaves no router row, so the report also counts **unlogged attempts** from gaps in attempt numbers (5 in that run). With a real model those calls may still be billed. **Model routing stays Proposed** until the model evals (plan Part D, B2) show, on the 200 labeled cases: accuracy, sensitivity and specificity per group; the parse-failure rate; cost per case; latency p50 and p95.

## What follows from it

- P05 builds the cost report and the per-case limit; P07 counts the extra cost of repeated calls in each drill.
- **Reopen if:** a second model passes the evals, or the $5 cap blocks a needed run.
