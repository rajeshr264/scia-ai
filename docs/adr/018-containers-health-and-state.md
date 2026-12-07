# ADR-018: How does SCIA run in containers: health checks, state, and failing closed?

- **Status:** Decided (D9, D14, D15), 2026-12-05, from the Developer's [durable workflows plan](../plans/durable-workflows.md). Drafted by Claude on 2026-12-06; the Developer reviews it. **Built:** E1 to E6 and P02.
- **Date drafted:** 2026-12-06
- **Serves:** [PRD](../PRD.md) R5 (audit), R18 (kill switch), R22 (operational goal: survive crashes), R23 (changing state in Postgres).

## Question

SCIA started as one process with SQLite files. In Kubernetes, with two web pods and workers, where does state live, what does a health check check, and what happens when a dependency is down?

## Options for state

| Option | Gain | Cost |
|---|---|---|
| A. SQLite on a volume | Built; simple | One writer: one pod; a kill switch file takes a minute to arrive |
| B. **Postgres for state that changes; read-only SQLite for reference data** | Many pods; a kill switch read per request; Temporal can use the same server | A database to run |
| C. Postgres for everything | One store | Rebuilding the patient data load for no gain: it never changes at run time |

## Decision

1. **State (D9), option B.** The audit log, transcript, router log, kill switch and the future readings table live in one Postgres database, one table each, each written only by its own module. The patient database `scia.db` stays read-only reference data, mounted read-only. Built in P02 ([spec](../specs/postgres-state.md)); the SQLite path stays for tests and evals.
2. **Health checks (D14).** `/healthz` says only that the process answers. `/ready` checks the patient database and each store with read-only reads, takes no lock that blocks a write, makes no model call and writes no audit row. LiteLLM's version is pinned and its bundled price list checked ([containerize spec, section G](../specs/containerize-phase1.md)).
3. **Fail closed (D15).** A tool call that cannot be audited is denied (`audit_failed`). A kill switch that can't be read means stopped. With Postgres down, `/ready` fails and the pods leave the Service.
4. **Containers:** non-root, read-only root filesystem, no writable volume in the web pods but `/tmp`, images pinned by digest, no secret in git ([containers spec](../specs/containerize-phase1.md), [E3](../specs/containerize-e3-kubernetes.md), [cluster services](../specs/cluster-services.md)).

## Measured

From the [P02 devlog](../devlog/2026-12-06-p02-postgres-state.md), fake model, laptop k3s, 2026-12-07 UTC:

- One of two web pods deleted during 40 questions: 40 answered, 40 audited.
- Kill switch change seen by both pods in 0.43 to 0.44 s; 70.9 to 80.7 s as a ConfigMap ([ADR-005](005-guard.md)).
- Postgres down: `/ready` 503 `audit_db`; records intact after.

## What follows from it

- Temporal and the workers (P04) use the same Postgres server, in their own database.
- **Reopen if:** the audit log needs tamper evidence beyond triggers (the hash chain, [ADR-007](007-audit-log.md)), or Postgres moves to its own machine with Temporal (D10).
