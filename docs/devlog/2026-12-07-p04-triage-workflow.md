# P04: SCM triage workflow on Temporal (2026-12-07 UTC)

Plan: [durable workflows](../plans/durable-workflows.md), P04. Spec: [scm-triage-workflow](../specs/scm-triage-workflow.md). Laptop k3s in Colima, Temporal dev server (CLI 1.10.1), temporalio 1.37.0, Postgres 18.7. **Fake model for every run; no spend.**

## Runs

Each run: `scripts/triage_run.py --cases 20 --review-half`, a seeded sample of the 200 synthetic cases. The script confirms every other case as its hospitalist; the rest go through reminder, escalation and deadline.

| Run | What happened mid-run | Closed | By rule / reviewed / not reviewed | Result rows | First notices | Rows with `tries` > 1 | Activities retried |
|---|---|---|---|---|---|---|---|
| r2 | nothing | 20/20 | 3 / 9 / 8 | 20 | 17 | 0 | 0 |
| r3 | `kubectl delete` scia-clinical and one scia-llm pod | 20/20 | 2 / 9 / 9 | 20 | 18 | 0 | 0 |
| r4 | same, `--grace-period=0 --force` | 20/20 | 7 / 8 / 5 | 20 | 13 | 0 | 0 |
| r6 | `docker kill --signal=KILL` on one scia-llm container, fake calls slowed to 3 s | 20/20 | 5 / 9 / 6 | 20 | 15 | 0 | 5 (4 triage, 1 parse), each on attempt 2 |

Model calls in the router log: r2 34, r6 30 (25 on attempt 1, 5 on attempt 2), two per model-route case.

## What the runs showed

- **No case lost, no duplicate write or notify**, in all four runs. In r6, five model calls were cut off mid-call; Temporal retried each after its 60 s timeout, and every case still closed with one result row and one first notice.
- **r3 and r4 retried nothing.** `kubectl delete`, even forced, sends SIGTERM first; the worker's graceful shutdown let in-flight work finish. Only a SIGKILL to the container (r6) made a real crash. Drills in P07 should crash with SIGKILL.
- **A cut-off call leaves no router row.** The router writes its row after the call returns, so the 5 killed attempt-1 calls in r6 are missing from the log. With a real model they may have been billed. For P05: count attempts from Temporal history, not only the router log.
- **History holds no note text.** On `r6-triage-SCM-153`, `temporal workflow show --output json` had 0 hits for the note's first 25 characters, "scheduled for", "PMH:" and "Label:", even with every base64 field decoded. 20 of 26 payloads are `binary/encrypted`; the other 6 are search attribute values (case ID, department, label, review status, escalation level). `scripts/decode_history.py` with the key shows them all.
- **Retries wait for the 60 s start-to-close timeout**, since the model Activities send no heartbeat. A heartbeat would find a dead worker sooner; left for P07.

## Traps

- The Temporal dev server's `--search-attribute` flags did not register the attributes on an existing database file; `temporal operator search-attribute create` did ([k8s/README.md](../../k8s/README.md)).
- Searching history as JSON proves nothing: payload bytes are base64 there. The tests search the raw protobuf bytes, and a control test without the codec finds the text.
- protobuf 6 removed `FieldDescriptor.label`; use `is_repeated`.
- The run script must wait for a child workflow to exist before it queries it.
