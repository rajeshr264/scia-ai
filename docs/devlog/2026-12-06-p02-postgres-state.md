# P02: changing state in Postgres, two replicas and the kill switch, 2026-12-06

Phase P02 of the [durable workflows plan](../plans/durable-workflows.md). Spec: [postgres state](../specs/postgres-state.md). Run by Claude on the laptop k3s (Colima, 4 CPUs, 8 GiB). The drills ran early on 2026-12-07 UTC, which is the evening of 2026-12-06 in Pacific time.

- **Model:** none. The web pods ran with `SCIA_FAKE_MODEL=on`: LiteLLM mock replies, no vendor call, no key used (plan rule A4). Cost: $0.
- **Image:** `scia:dev` from branch `phase-02-postgres-state`. Postgres 18.7 in namespace `scia-infra`.

## Tests

`uv run pytest`: 1178 passed, 15 skipped. The 11 skipped Postgres tests ran against the k3s Postgres through a port-forward, with `SCIA_TEST_DATABASE_URL` set: 25 passed, each in its own schema.

## The two-replica kill test

**Setup:** two web pods behind Service `scia-web`. A client pod in the cluster logged in once as nurse `s03`, then asked "What was her last blood pressure?" 40 times through the Service, one every half second, with the same token. After the sixth answer, one web pod was deleted (`kubectl delete pod`, at 01:23:26 UTC).

| Measure | Result |
|---|---|
| Answers | 40 of 40 with HTTP 200 |
| Slowest answer | 0.19 s (median 0.09 s) |
| Requests with an audit row in Postgres | 40 of 40 (40 allows, field names only) |
| Requests with an answer step in the transcript | 40 of 40 |
| Router log rows | 80 (two model calls per question), 0 errors |
| Served by | The surviving pod 26; its replacement 12; the deleted pod the other 2 (its log went with it) |

The token one pod issued worked on the others: tokens are signed with the shared secret, and nothing about a session is held in a pod.

## The kill switch, timed

Same method as the [E6 devlog](2026-12-05-container-e6-timing.md), but with a watcher in **each** web pod calling `is_running` every 0.05 s. Times run from just before the `kubectl exec` that runs `scripts/kill_switch.py`.

| Change | Changed (UTC, 2026-12-07) | The command returned | The last of 2 pods saw it |
|---|---|---|---|
| to `run` | 01:23:07.925 | 0.40 s | 0.44 s |
| to `stop` | 01:24:08.859 | 0.41 s | 0.44 s |
| to `run` | 01:24:09.703 | 0.39 s | 0.43 s |
| to `stop` | 01:24:10.520 | 0.39 s | 0.43 s |

**Before:** 70.9 to 80.7 s with the ConfigMap (E6). **After:** under half a second, and most of that is `kubectl exec` starting a process in the pod; the pods saw the row within about 0.05 s of the command returning. Under the 2-second target. A question asked while stopped got "SCIA is paused." and no guard decision.

## Postgres down: fail closed

The switch was set to `run`, then Postgres was scaled to zero.

- `/ready`: 503, `{"failed": "audit_db"}`. Both web pods went 0/1, so the Service had no pod to send a question to.
- A question asked inside a pod: no patient data. It got a 502 saying the model could not be reached, which was wrong: the database was. Fixed in this phase: a `StoreUnavailable` error now gives a 503, "SCIA could not reach its records, so nothing was looked up." (test `test_store_down_is_503_and_says_so`).
- Postgres back up: 40 audit rows, 202 transcript steps and 80 router rows, the same as before it went down, and the switch still `run`. Both web pods were Ready again within about 12 s, without a restart.

## What was found

- **No fake model existed.** Added `SCIA_FAKE_MODEL=on` (`fake_completion` in the router): the first call asks for the first patient tool offered, the second answers with a fixed line. It is set on the live deployment for drills; the manifest in git leaves it off.
- **The wrong error message** when Postgres is down, above.
- **`scripts/timing_run.py report` reads SQLite only.** Against Postgres it needs a change; left for later (spec, out of scope).
- **Not shown live:** an `audit_failed` deny from a pod. With Postgres down, the kill switch read fails first, so the agent stops before any tool call. The `audit_failed` path is shown by a unit test against an unreachable database.
