# Should triage run on a durable engine (Temporal) or on a careful plain worker with a Postgres job table?
Status: Awaiting Developer decision
Provisional default: (a) Temporal, used by later phases until decided

Bake-off B1 of the [durable workflows plan](../../plans/durable-workflows.md) (P08). Decision records: [ADR-009](../../adr/009-temporal.md) and [ADR-019](../../adr/019-simulation-and-faults.md). Written by Claude on 2026-12-08.

## Options

- **(a) Temporal.** What SCIA runs today: `scia/triage/workflows.py` and `scia/triage/worker.py`, with pinned worker versioning, heartbeats on model steps and SCIA's payload codec.
- **(b) A careful plain worker with a Postgres job table.** Not a straw man ([prototype](../../../prototypes/b1-durable-engine/README.md)):
  - jobs are claimed with `FOR UPDATE SKIP LOCKED`;
  - leases expire (model jobs: the heartbeat time, extended by heartbeats; clinical jobs: 30 s);
  - completion is fenced by lease owner and attempt;
  - retries back off (model 1 s then 2 s, 3 attempts; clinical doubling to 30 s, 20 attempts);
  - writes and notifies use the same idempotency keys as (a);
  - a deadline sweeper runs the human wait;
  - model text is sealed with the same codec key.
  
  It reuses SCIA's step code unchanged, through temporalio's `ActivityEnvironment`, so only the engine differs.

## How we measured (setup, sample size, seed, cost spent)

- Laptop k3s (Colima), the same cluster, Postgres and fake model for both options. Option (b) ran as its own Deployments: `b1-llm` ×2 and `b1-clinical` ×1.
- The 13 P07 fault scenarios, 10 to 20 cases each, seed 7, the same case picks.
  - **(a):** run `m3m`, 2026-12-07 ([report](../../devlog/sim-runs/m3m/report.md)).
  - **(b):** run `b1a`, 2026-12-08 ([report](../../devlog/sim-runs/b1a/report.md)), 126 workflows started.
- Scenario 4 (Temporal server down) is N/A for (b): it has no Temporal server. Its one dependency, Postgres, is stopped in scenario 5.
- The comparison table and line counts are made by a script: [compare-m3m.md](../../devlog/sim-runs/b1a/compare-m3m.md).
- Lines of code use one rule for both options ([`prototypes/loc.py`](../../../prototypes/loc.py)): lines with code, not blank, comment or docstring lines. Each option counts only its own engine and worker code. The step code both share is not counted.
- **Cost spent:** $0 (fake model).

## Results (table of metrics per option)

| Metric | (a) Temporal | (b) Postgres job table |
|---|---|---|
| Scenarios passed | 13 of 13 | 11 of 12, 1 N/A |
| Cases lost, all scenarios | 0 | 0 |
| Duplicate writes or first notices, all scenarios | 0 | 0 |
| Time to recover, model worker SIGKILL mid-call (01) | 12.5 s | 12.9 s |
| Time to recover, clinical worker SIGKILL after write (03) | 55.3 s | 54.9 s |
| Time to recover, Postgres down (05) | 16.4 s | 4.6 s |
| Time to recover, worker network cut (13) | 2.8 s | 0.8 s |
| Extra model calls, worker network cut (13) | 5 | 3 |
| Deploy while cases wait (11) | pass: old cases stay on the old build | **fail**: 5 of 5 old cases moved to the new build mid-case |
| Lines of code, own engine and worker | 317 | 475 |
| Moving parts to operate | Temporal server, Postgres, workflow and activity workers, worker deployment versions | Postgres, activity workers (the sweeper runs inside them) |

**How the human wait is built** (reminder, then escalation, then deadline):
- **(a)** The workflow code waits for a review signal with `wait_condition` and a timeout, three times in a row. The waiting is in plain code, about 20 lines in `workflows.py`, and Temporal keeps the timers.
- **(b)** Each case row holds `reminder_at`, `escalate_at`, `deadline_at` and two "sent" flags. A sweeper in every worker takes a Postgres try-lock each second and moves cases that are due. A row lock makes a late review and the deadline take turns. The wait is spread across the schema, the sweeper and `review()`.

## What the numbers mean (plain words, 5 lines max)

1. Both options lost no case and wrote or notified nothing twice, in every crash, outage and partition we can run on one laptop.
2. Recovery times are close. (b) came back faster after Postgres went down and after a network cut; we did not trace why.
3. (b) needs about 50% more code of its own, and the human wait becomes timer columns and a sweeper, not a few lines of plain workflow code.
4. (b) has no version pinning. A deploy moves cases that are already open onto new code. To fix it, (b) would need a build column, workers that only claim their own build, and old workers kept running: code (a) gets from Temporal.
5. (a) runs one more service, the Temporal server, and it is the bigger thing to learn.

## Recommendation and why

Keep **(a) Temporal** as the provisional default.
- Both options were equally safe in our tests.
- (a) needs less code of its own.
- It keeps the human wait as readable plain code.
- It pins open cases to the code they started on, which (b) failed.

The price is one more service to run and learn.

## What would change this decision

- Running the Temporal server (on its own VM, D10) proves costly or fragile in practice, for example its upgrades or its database.
- Triage stays a few short steps with no long human wait, so the timer code in (b) shrinks and pinning matters less.
- A multi-node test shows a loss or duplicate in (a) that (b) avoids. One laptop node can't show this.

## Cost to undo if we pick wrong

Medium.
- **Step code stays.** Both options run the same step functions, so a switch only replaces the engine and the worker (317 or 475 lines) plus the deployment files.
- **Cases in flight.** Open cases on the old engine must finish there, or be closed and restarted on the new one.
- **Dropping Temporal** also drops its history view and worker versioning. The audit log and `triage_cases` stay in SCIA's Postgres either way.
