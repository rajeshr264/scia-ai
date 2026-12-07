# Spec: cost per case, the daily spend cap, and the cost report (P05)

- **Status:** Draft, written by Claude under the [durable workflows plan](../plans/durable-workflows.md) (P05), which says to build without waiting. The Developer reviews it in the phase PR.
- **Serves:** [PRD](../PRD.md) R22 (cost of every case known); [ADR-016](../adr/016-cost-per-case.md) (Decided for cost tracking; routing stays Proposed).

## Files

| File | What it holds |
|---|---|
| `scia/router/spend.py` | `SpendLedger(path, cap_usd=5.0)`: `total(day)`, `check(day)`, `add(day, provider, usd)`; `SpendCapReached` |
| `scia/router/router.py` | `call_model(..., spend=None)`: checks the cap before a call, adds the cost after |
| `scia/triage/cost.py` | `cost_report(calls, cases) -> CostReport`, `format_report(report)` |
| `scripts/cost_report.py` | `--tag r6-`: the report for one run, from the Postgres router log and `triage_cases` |
| `scia/triage/workflows.py` | the per-case limit (already in P04) and the `spend_cap` stop |

## Rules

1. **Every model Activity returns tokens and cost** (built in P04); the workflow keeps the running total per case and writes it in `triage_cases`.
2. **Per-case limit.** When a case's model cost reaches `cost_limit_usd` (default $0.05), it makes no more model calls: label Maybe, `stop_reason = cost_limit`, and it goes to review like any other case.
3. **Daily cap.** The ledger is a JSON file `{day: {provider: usd}}`, days in UTC, written under a file lock. `call_model` with a ledger refuses a call when today's total is at or over the cap (`SpendCapReached`), and adds the cost of each call that returns. The fake model is never given a ledger.
4. **A capped case.** The model Activity turns `SpendCapReached` into a non-retryable error; the workflow records `stop_reason = spend_cap` and sends the case to review with label Maybe.
5. **The report** reads router rows (request ID `<workflow ID>/<step>/<attempt>`) and `triage_cases`. It gives cost and calls per case, per step and for the run; the extra cost of retries (every row past one per step); and **unlogged attempts**: gaps in a step's attempt numbers, which a crash mid-call leaves (P04 devlog).
6. **Totals add up.** The report checks and prints: per-case sum = run total; per-step sum = run total; run total = cost the workflows recorded + cost of attempts the workflows did not count (failed attempts, and attempts before the one that returned).

## Out of scope

- Wiring the ledger into the evaluation harness and the web app (both keep working without it); a shared ledger for many pods (real runs are started from the laptop).
- Model routing (ADR-016, Proposed).

## Check

`uv run python scripts/cost_report.py --tag r6-` on the P04 crash run prints three checks marked `ok` and 5 unlogged attempts.
