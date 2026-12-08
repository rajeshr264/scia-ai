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

### Amendment M4 T0 (2026-12-08, Draft): one ledger in Postgres for every caller

Written by Claude under the M4 prompt, which asked for this ledger. The Developer reviews it in the P08 PR.

| File | What changes |
|---|---|
| `scia/router/spend.py` | `PostgresSpendLedger(url, caller, real=True, cap_usd=5.0)`: `reserve`, `settle`, `release`, `total`, `rows`; table `spend`; `ledger_from_env(environ, role, default_file)`; `caller_name(role, environ)`. `SpendLedger` gets the same `reserve`, `settle` and `release` |
| `scia/router/router.py` | `estimate_usd(model, messages, tools)`; `call_model` reserves before the call and settles or releases after it |
| `scia/agent/loop.py` | `AgentConfig.spend`, passed to `call_model` |
| `scia/web/app.py`, `scripts/run_evals.py`, `scia/triage/activities.py` | each builds its ledger with `ledger_from_env`, as `scia-web`, `eval-harness` or `scia-llm` |

7. **One ledger, every caller.** With `SCIA_DATABASE_URL` set, the scia-llm pods, the web app and the eval harness all write to one `spend` table. Each row names its caller: `scia-llm/<pod>`, `scia-web/<pod>` (the pod name only inside Kubernetes) or `eval-harness`. Without the URL, real calls use the JSON file as before.
8. **Reserve the worst case first.** Before a call, `call_model` works out the most it can cost: the input at one token per 2 characters of JSON, the output at `max_tokens`. It reserves that amount under one Postgres advisory lock.
9. **The cap counts calls in flight.** A reservation is refused (`SpendCapReached`) when today's real spend, plus open reservations, plus this one would pass the cap. Callers spending at once can therefore never pass the cap together. After the reply, the row settles to the real cost. A call that fails releases its row at $0.
10. **Fail closed, and never undercount.** A reservation needs Postgres: if Postgres is down, no call is made. If Postgres goes down after a reply, the row stays reserved at its worst case, which is never less than the real cost. A pod killed mid-call also leaves its row reserved, so that day's headroom shrinks by the worst case. That errs on the safe side.
11. **Fake calls leave rows that never count.** With `SCIA_FAKE_MODEL=on` the ledger writes rows marked `real = false`, priced at the list price from the fake reply's tokens. They never count toward the cap. A fake eval run keeps its results and logs in `data/fake/`, apart from the real charts.

## Out of scope

- ~~Wiring the ledger into the evaluation harness and the web app; a shared ledger for many pods.~~ Done in amendment M4 T0.
- Expiring reservations left by a killed pod (rule 10 keeps them counted for the day).
- Model routing (ADR-016, Proposed).

## Check

`uv run python scripts/cost_report.py --tag r6-` on the P04 crash run prints three checks marked `ok` and 5 unlogged attempts.

Amendment M4 T0: `tests/test_spend_ledger.py::test_rule11_two_workers_and_the_harness_spending_at_once_stop_at_the_cap` passes against Postgres. A fake-model run then shows `spend` rows from both scia-llm pods, a scia-web pod and the eval harness, all marked not real.
