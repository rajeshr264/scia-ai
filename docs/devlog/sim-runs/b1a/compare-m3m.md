# B1: option (a) run m3m against option (b) run b1a

Made on 2026-12-08 by `uv run python prototypes/b1-durable-engine/compare_b1.py m3m b1a` and `prototypes/loc.py`. Do not edit by hand.

| # | Scenario | (a) m3m: lost / dup / recover s / extra calls / result | (b) b1a: lost / dup / recover s / extra calls / result |
|---|---|---|---|
| 01 | llm-worker-dies-mid-call | 0 / 0 / 12.5 / 5 / pass | 0 / 0 / 12.9 / 5 / pass |
| 02 | worker-dies-after-model-reply | 0 / 0 / 12.7 / 1 / pass | 0 / 0 / 12.8 / 1 / pass |
| 03 | clinical-worker-dies-after-write | 0 / 0 / 55.3 / 0 / pass | 0 / 0 / 54.9 / 0 / pass |
| 04 | temporal-server-down | 0 / 0 / 1.5 / 0 / pass | N/A: option (b) has no Temporal server; its one dependency is Postgres, stopped in postgres-down |
| 05 | postgres-down | 0 / 0 / 16.4 / 0 / pass | 0 / 0 / 4.6 / 0 / pass |
| 06 | model-rate-limited | 0 / 0 / 14.0 / 40 / pass | 0 / 0 / 12.6 / 40 / pass |
| 07 | model-outage | 0 / 0 / 2.2 / 20 / pass | 0 / 0 / 2.3 / 20 / pass |
| 08 | bad-model-output | 0 / 0 / None / 0 / pass | 0 / 0 / None / 0 / pass |
| 09 | guard-rejects | 0 / 0 / None / 0 / pass | 0 / 0 / None / 0 / pass |
| 10 | no-reviewer | 0 / 0 / None / 0 / pass | 0 / 0 / None / 0 / pass |
| 11 | deploy-mid-wait | 0 / 0 / None / 0 / pass | 0 / 0 / None / 0 / FAIL: old_cases_on_old_build_new_on_new |
| 12 | burst-20 | 0 / 0 / 11.0 / 0 / pass | 0 / 0 / 14.8 / 0 / pass |
| 13 | network-partition-worker | 0 / 0 / 2.8 / 5 / pass | 0 / 0 / 0.8 / 3 / pass |

Totals: (a) lost 0, duplicates 0; (b) lost 0, duplicates 0

## Lines of code (prototypes/loc.py)

```
   246  scia/triage/workflows.py
    71  scia/triage/worker.py
   317  total
   346  prototypes/b1-durable-engine/b1jobs/engine.py
    39  prototypes/b1-durable-engine/b1jobs/steps.py
    90  prototypes/b1-durable-engine/b1jobs/worker.py
   475  total
```
