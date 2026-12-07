# P02: SCIA's changing state in Postgres

- **Status:** Approved by the Developer on 2026-12-06. Was a draft, written by Claude under the [durable workflows plan](../plans/durable-workflows.md) (P02), which says to build without waiting. The Developer reviews it in the phase PR.
- **Drafted:** 2026-12-06.
- **Builds on:** [cluster services](cluster-services.md) (Postgres in `scia-infra`), [audit log](audit-log.md), [transcript store](transcript-store.md), [router](router.md), [guard amendment 1](guard.md) (the kill switch). Decisions D9, D14 and D15 in the plan.

## Why

Today the audit log, the transcript and the router log are SQLite files on one volume, so only one pod can write them. The kill switch is a ConfigMap file that takes 42 to 81 s to reach the pod ([E6 devlog](../devlog/2026-12-05-container-e6-timing.md)). Both block a second replica and a fast stop.

## What changes

**One setting picks the store.** When `SCIA_DATABASE_URL` is set (a `postgresql://` URL), the audit log, transcript, router log and kill switch all use that database. When it is not set, nothing changes: SQLite files and the `run_state` file, as today. Tests, evals and a laptop run without Postgres keep working.

**Each store keeps its own functions and table.** Every function that took a `db_path: Path` now takes a target: a `Path` (SQLite) or a URL string (Postgres). Same names, same arguments, same rules. "Keep queries separable" means one table per store, each written only by its own module.

| Store | Table | Postgres form |
|---|---|---|
| Audit log | `audit` | `id` is an identity column. Triggers refuse `UPDATE`, `DELETE` and `TRUNCATE`. |
| Transcript | `steps` | Adds `seq`, an identity column, for "the order written" (SQLite used `rowid`). |
| Router log | `calls` | `id` is an identity column. |
| Readings (R19) | `readings` | **Not built yet**: R19 is decided but has no code. The table is created, append-only, so the write path lands on Postgres when it comes. No code writes it. |
| Kill switch | `run_state` | One row (`id = 1`), `state` is `run` or `stop`, plus `changed_at`. A new database starts at `stop`. |

## Files

| File | New or changed |
|---|---|
| `scia/store/db.py` | New. `is_postgres(target)`, `connect(target)`, `to_postgres_sql(sql)`, `init_postgres(url)`, `probe(target, table)`, `read_run_state(url)`, `set_run_state(url, word)` |
| `scia/audit/log.py`, `scia/transcript/store.py`, `scia/router/router.py` | Take a target; a Postgres branch for schema, `RETURNING id` and ordering |
| `scia/guard/guard.py` | `is_running(target)`: a URL reads the row on every call. Any error is "stopped". |
| `scia/web/app.py` | `settings_from_env` reads `SCIA_DATABASE_URL`; `ready_check` probes the Postgres tables read-only |
| `scripts/kill_switch.py` | New. `run`, `stop` or `show`, against `SCIA_DATABASE_URL` |
| `k8s/deployment.yaml` | Two replicas, rolling update, no state volume, no `run-state` ConfigMap, `SCIA_DATABASE_URL` from Secret `scia-database` |
| `tests/test_postgres_state.py` | New: rules 1 to 9 |

## Rules

1. `to_postgres_sql` turns `?` into `%s` and `:name` into `%(name)s`, and doubles a literal `%`.
2. `is_postgres` is true only for a string starting `postgresql://` or `postgres://`.
3. With `SCIA_DATABASE_URL` set, `settings_from_env` points the audit, router and transcript stores and the kill switch at it. The patient database stays a read-only SQLite file (D9).
4. The audit log keeps every rule it had: checked before writing, append-only (`UPDATE`, `DELETE` and `TRUNCATE` refused), read back oldest first.
5. **Fail closed (D15):** if the audit write fails for any reason, Postgres down included, the tool call is denied with `audit_failed`.
6. **Kill switch:** read from the database on every tool call. A missing row, a bad value or an unreachable database means stopped. A new database starts stopped.
7. `init_postgres` can run from two pods at once: it takes an advisory lock, and every statement is `IF NOT EXISTS` or `OR REPLACE`.
8. `/ready` probes each table with a read-only `SELECT ... LIMIT 0`: it takes no lock that blocks a write, makes no model call and writes no row (D14).
9. The URL holds the Postgres password, so it is never logged and never put in an error message.

## Out of scope

- Moving the evals' result databases (`data/eval_*.db`): the harness stays on SQLite.
- `scripts/timing_run.py report` reads SQLite only; against Postgres it needs a later change.
- Copying old SQLite rows into Postgres. Laptop data is synthetic; a new database starts empty.

## The check

1. `uv run pytest` passes, including `tests/test_postgres_state.py` run against the k3s Postgres.
2. **Two-replica kill test:** with two web pods, log in, ask once, delete the pod that answered, ask again with the same token: 200, and both questions' audit rows are in Postgres.
3. **Kill switch:** `stop` and `run` each take effect within 2 seconds of the change, measured the way E6 measured the ConfigMap.
4. **Fail closed:** with Postgres scaled to zero, a question gets no patient data, and `/ready` says `audit_db`.
5. No SQLite file is written at run time: the web pods have no writable volume except `/tmp`.
