# P07: simulation and fault injection (2026-12-07 UTC)

Plan: [durable workflows](../plans/durable-workflows.md), P07 (M3). Spec: [simulation](../specs/simulation.md). Laptop k3s in Colima, Temporal dev server, Postgres 18, Jaeger in memory. **Fake model for every run; real spend $0.**

## Gate runs

Both runs: `uv run scripts/simulate.py --all --seed 7`, with run IDs `m3m` and `m3n`, one after the other.

| Run | Report | Scenarios passed | Workflows started / deduplicated |
|---|---|---|---|
| m3m | [report](sim-runs/m3m/report.md) | 13 of 13 | 146 / 0 |
| m3n | [report](sim-runs/m3n/report.md) | 13 of 13 | 146 / 0 |

`uv run scripts/sim_compare.py docs/devlog/sim-runs/m3m/report.json docs/devlog/sim-runs/m3n/report.json` printed nothing and exited 0: **the gate is met.** Every check gave the same pass or fail, and every case in all 13 scenarios ended in the same state (labels, review status, escalation level, stop reason, record rows, notices by kind).

## What each scenario showed (run m3m; m3n matches)

| # | Scenario | Proof |
|---|---|---|
| 1 | llm-worker-dies-mid-call | 1 SIGKILL; 5 calls cut off, each retried once (highest attempt 2); a `scia.llm_triage` span with `scia.attempt=2`; cut-off calls priced at $0.000055 *estimated*, kept out of the total |
| 2 | worker-dies-after-model-reply | 1 SIGKILL after the reply; the cost report shows the parse step paid twice, extra $0.000011 |
| 3 | clinical-worker-dies-after-write | 2 SIGKILLs (after a committed write, after a reminder); 1 record row and 1 notice of each kind for both cases; each retry found its own row (`tries=2`) and wrote nothing |
| 4 | temporal-server-down | Temporal off 120 s with 20 cases; all 14 unanswered cases got reminder, escalation and deadline after it came back |
| 5 | postgres-down | Writes retried 5 to 6 times; 0 duplicate rows; the web chat during the outage: HTTP 503, nothing looked up; after: HTTP 200 |
| 6 | model-rate-limited | Gaps of 1 s then 2 s between attempts in history; at most 10 calls open at once (2 pods x 5 slots); every case got a model label |
| 7 | model-outage | 5 min outage: 10 of 10 cases to a person as `model_unavailable`, label Maybe, 3 tries each; cases started after the outage got model answers |
| 8 | bad-model-output | Both cases Maybe, `parse_ok` false |
| 9 | guard-rejects | Both cases `guard_blocked`, Maybe, sent to a person; the blocked values found 0 times in 10 KB of worker logs and 305 KB of saved traces |
| 10 | no-reviewer | Reminder at 20.3 s, escalation to the lead at 40.3 to 40.4 s, not reviewed at 60.3 to 60.4 s |
| 11 | deploy-mid-wait | Cases started before the deploy ran only on `v1`; cases after, only on the new build |
| 12 | burst-20 | Alert silent at 20 open workflows, fires at 21; cap held at 10 |
| 13 | network-partition-worker | The cut pod's call timed out on its heartbeat; the cut pod swallowed attempt 2 too (a one-way cut), and attempt 3 finished on the other pod; Temporal saw the cut pod poll again 2.8 s after the heal |

Traces: the JSON of every faulted case is saved beside each report (`sim-runs/<run>/traces/`). The Jaeger links in the reports work only while that Jaeger pod lives. A search of both runs' reports and traces for note text, "PMH", "Label:" and insurance IDs found nothing.

## Attempts at the gate

| Pair | Result | Cause | Fix |
|---|---|---|---|
| m3a | stopped | Run A's report charged 429 retries as extra cost | Extra cost = money past one paid call per step |
| m3c, m3d | 13/13 and 13/13, 14 cases differ | **The laptop slept** three times; on wake every timer fired at once | `host_stayed_awake` check per scenario; the Mac set to stay awake (a `caffeinate` call in the simulator was removed 2026-12-07 at the Developer's request) |
| m3e | void | The laptop slept for 7 hours (lid closed) | None possible in code: keep the lid open |
| m3g, m3h | 13/13 and 13/13, 6 cases differ (reminder count) | The simulated clinicians queried each workflow in turn; slow queries held up answers | Answers run concurrently; hospitalist taken from the inbox row |
| m3i, m3j | 13/13 and 12/13, 2 differences | A one-way cut lets the pod still receive tasks, so it can swallow several attempts; Postgres down 64 s outlasts the 60 s window | Partition retry bound names the cut pod; postgres-down clinicians never answer |
| m3k, m3l | 13/13 and 13/13, 1 case differs | In the partition scenario, Temporal (not the seed) picks the cut pod, so a case can lose 1 or 2 attempts and miss the 20 s reminder | The Developer's pick: partition-scenario clinicians never answer |
| m3m, m3n | 13/13 and 13/13, **empty diff** | | |

## Traps

- **A sleeping laptop** freezes the cluster's VM. The run looks fine from inside (the monotonic clock does not count sleep) but every workflow timer fires on wake. `pmset -g log` showed each stall. `caffeinate -i -s` stops idle sleep, not a closed lid.
- **A NetworkPolicy does not cut an open connection** on k3s, so the drill also drops packets to Temporal in the pod's network namespace. That cut is one-way: the pod still receives tasks through polls it sent before.
- **Timers count from the case's start.** Any delay before the inbox (a lost attempt, an outage) eats the 20/40/60 s drill window. Checks on end state hold only if the delay is shorter than the reminder.
- `temporal worker deployment describe -o json` keeps the current build at `routingConfig.currentVersionBuildID`.
- Jaeger's v3 API returns whole traces; the nightly trace holds every case, so spans are filtered by `scia.case_id`.
