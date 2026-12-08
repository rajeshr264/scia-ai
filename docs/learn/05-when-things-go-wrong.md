# When things go wrong

SCIA breaks itself on purpose. A **fault injector** runs 13 named failure **scenarios** (drills), each with a **seed** so it can be rerun exactly, and each with a list of what must hold afterwards. A load generator keeps 10 to 20 triage cases open at once, and simulated clinicians answer by seeded profiles. Spec: [ADR-019](../adr/019-simulation-and-faults.md).

All numbers below come from run `m3m` ([report](../devlog/sim-runs/m3m/report.md), 2026-12-07, seed 7, fake model, laptop k3s). The rerun `m3n` with the same seed ([report](../devlog/sim-runs/m3n/report.md)) also passed 13 of 13, which is the "same result twice" check. **Time to recover** is from the fault until the affected cases move again. **Extra model calls** are calls beyond what the same cases make with no fault. The fake model's cost is priced at list price but no money was spent.

| # | Scenario | What was done | What must hold | Checks passed | Recover | Extra calls |
|---|---|---|---|---|---|---|
| 1 | llm-worker-dies-mid-call | Kill a model worker during a model call | Case finishes; the trace shows attempt 2 | 7 of 7 | 12.5 s | 5 |
| 2 | worker-dies-after-model-reply | Kill after the model replied, before the result is recorded | Case finishes; the repeated paid call shows in the cost report | 5 of 5 | 12.7 s | 1 |
| 3 | clinical-worker-dies-after-write | Kill the clinical worker just after a write | No duplicate write or notice | 6 of 6 | 55.3 s | 0 |
| 4 | temporal-server-down | Stop the Temporal server with cases waiting | All timers fire after restart; no case lost | 4 of 4 | 1.5 s | 0 |
| 5 | postgres-down | Stop Postgres during writes | Writes retry; audit fails closed; no duplicates | 5 of 5 | 16.4 s | 0 |
| 6 | model-rate-limited | The fake model returns rate-limit errors | Backoff; the cap on calls at once holds; backlog drains | 6 of 6 | 14.0 s | 40 |
| 7 | model-outage | The fake model fails every call | Retries, then human review with reason `model_unavailable`; no case lost | 6 of 6 | 2.2 s | 20 |
| 8 | bad-model-output | Unparseable model output | The parse step defaults to Maybe, as in the paper | 4 of 4 | none | 0 |
| 9 | guard-rejects | Output quotes a field the role may not see | The guard blocks; the case goes to human review | 5 of 5 | none | 0 |
| 10 | no-reviewer | The hospitalist never answers | Reminder, escalation, then `not_reviewed` at the deadline | 4 of 4 | none | 0 |
| 11 | deploy-mid-wait | Deploy new workflow code while cases wait | Old cases finish on old code; new cases use new code | 4 of 4 | none | 0 |
| 12 | burst-20 | 20 cases released at once | The cap on calls at once holds; the simulator's alert fires above 20 open | 5 of 5 | 11.0 s | 0 |
| 13 | network-partition-worker | Cut a worker's network to Temporal | The worker stalls, then recovers; no step lost | 5 of 5 | 2.8 s | 5 |

"None" means the scenario has no outage to recover from.

## What the traces showed

For each failed or retried case the report links its saved trace. The trace alone shows the step that failed, the attempt number and the cost spent ([ADR-012](../adr/012-observability.md)). For example:

- **Drill 1.** The model step shows attempt 1 cut off and attempt 2 finishing. The 5 extra calls are the 5 calls that were running on the killed pod (the other pod kept working).
- **Drill 2.** The model call shows twice: the first reply was lost with the worker before Temporal recorded it. That one repeated call cost $0.000011 at list price, and the cost report counts it.
- **Drill 13.** The cut-off worker's calls are retried elsewhere: 5 extra calls, $0.000055 at list price.

## What it means

- Across all 13 drills, no case was lost and nothing was written or notified twice.
- Crashes cost repeated model calls, not lost work. Each repeat shows in the trace and the cost report.
- These are single runs on one laptop node with simulated clinicians. See [Limits](10-limits-and-honesty.md) for what they don't show, such as a review arriving during a fault.
