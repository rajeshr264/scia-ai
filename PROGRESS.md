## Status: M2 done (P04, P05, P06); all PRs open as drafts   (updated 2026-12-07 UTC)
## Spend today: $0.00 of $5 (every run used the fake model)

Plan: [durable workflows](docs/plans/durable-workflows.md). M1 = P01 to P03, **done**. M2 = P04 to P06, **done**: every Part G item for M2 is met. Next: M3 (P07), started by the Developer's own prompt.

| Phase | Branch | PR | Gate |
|---|---|---|---|
| P01 | `phase-01-cluster-services` (from `main`) | [#16](https://github.com/rajeshr264/scia-ai/pull/16) | Passed |
| P02 | `phase-02-postgres-state` (from P01) | [#17](https://github.com/rajeshr264/scia-ai/pull/17) | Passed |
| P03 | `phase-03-docs` (from P02) | [#18](https://github.com/rajeshr264/scia-ai/pull/18) | Passed |
| PRD 13 | `prd-draft-13` (from P03) | [#19](https://github.com/rajeshr264/scia-ai/pull/19) | Picks of 2026-12-06; Ruff in scripts/ clean |
| P04 | `phase-04-triage-workflow` (from PRD 13) | [#20](https://github.com/rajeshr264/scia-ai/pull/20) | Passed: 20/20 nightly; SIGKILL mid-call: 5 retries, 0 lost, 0 duplicates; time-skipping and replay tests; no note text in history |
| P05 | `phase-05-cost` (from P04) | [#21](https://github.com/rajeshr264/scia-ai/pull/21) | Passed: cost report checks ok; cost-limit and spend-cap tests |
| P06 | `phase-06-otel` (from P05) | [#22](https://github.com/rajeshr264/scia-ai/pull/22) | Passed: failed case's trace shows step, 3 attempts and cost; JSON logs with IDs |

Merge in order: #16, #17, #18, #19, #20, #21, #22. Each branch starts from the one before.

## Done
- [x] PRD draft 13 with the picks of 2026-12-06; `timeout_seconds: 30` for haiku; `SCIA_FAKE_MODEL` explicit in the manifest; Ruff in `scripts/` (#19).
- [x] Hand check: all 20 rows agree, so no generator fix was needed. `make_scm_cases.py` no longer overwrites the hand-check file (#19).
- [x] P04 T1 (cases), T2 (workflows), T4 (workers, 2x5 model slots), T5 (search attributes), T6 (worker versioning, behind `SCIA_BUILD_ID`), T7 (payload codec + `decode_history.py`), T8 (time-skipping and replay tests) (#20).
- [x] P05 T1 to T5: per-case cost, per-case limit, $5 daily ledger in the router, cost report, ADR-016 note (#21).
- [x] P06 T1 to T4: replay-safe provider and plugin, spans per attempt, traces found by `scia.workflow_id`, JSON logs with IDs (#22).

## Next
- [ ] **P04 T3, the hospitalist inbox panel** in the web page: carried over. `triage_inbox` rows and the `review` Update exist; the panel and a hospitalist role in `config/rules.yaml` do not.
- [ ] Worker versioning in k3s: set `SCIA_BUILD_ID` and run `temporal worker deployment set-current-version` (only unit-tested so far).
- [ ] M3 / P07: scenarios. Use SIGKILL (`docker kill --signal=KILL`) for crashes, add heartbeats to model Activities, and slow the fake with `SCIA_FAKE_MODEL_DELAY_S`.

## Blockers
- 2026-12-07: the M2 prompt said PRs #16 to #18 were merged; on GitHub all three are still **open drafts**, and `main` is at `b48d81a`. Everything since is stacked on them (see the table). Nothing waits on this, but merges must go in order.

## Awaiting Developer decision
- Draft specs written under rule A1: [scm-triage-workflow](docs/specs/scm-triage-workflow.md), [cost-tracking](docs/specs/cost-tracking.md), [triage-telemetry](docs/specs/triage-telemetry.md).
- PRD draft 13 (#19), and the dated notes in ADR-012 and ADR-016.
- ADR-016 routing and ADR-020 rules-before-models stay Proposed (as picked 2026-12-06).
- Whether the spend ledger should be wired into the evaluation harness and the web app, and moved to Postgres for many pods (#21).
- "Guard check on the output" is code (quotes and reason IDs), not the role guard; the hospitalist role comes with the inbox panel (#20).

## Handoff (plan Part F)

**Usage at stop:** 5-hour window: 60% used, resets Sun 20:40;7-day window:  25% used, resets Fri 19:00;

**Cluster state (laptop k3s in Colima):**
- `scia-infra`: postgres-0, temporal (5 search attributes registered on the `temporal-data` volume), otel-collector, jaeger (in-memory: traces go when the pod restarts).
- `scia`: scia-web 2 pods, scia-clinical 1, scia-llm 2, all on `scia:dev` built from `phase-06-otel`. Live env matches git; the drill-only `SCIA_FAKE_MODEL_DELAY_S` was removed after run r6.
- Secrets: `scia-codec` (new, random), `scia-database`, `scia-secrets` (dummy model key), `scia-postgres`. PVC `scia-state` kept until M5, as decided.
- Kill switch row: `stop` (affects the web chat only).
- Postgres holds triage runs r1 to r7 (r1 was started while the script was buggy; its cases closed by their own timers).

**Runs (fake model):** r2 plain 20/20; r3 and r4 pod deletes; r6 SIGKILL mid-call (5 retries); r7 forced parse failure on SCM-004. Details: [P04 devlog](docs/devlog/2026-12-07-p04-triage-workflow.md), PRs #20 to #22.

**Choices not yet in an ADR or PR:** none.

**Traps found:**
- Rerunning `make_scm_cases.py` overwrote the Developer's hand-check labels; restored from git and fixed in #19.
- `kubectl delete pod`, even with `--force --grace-period=0`, lets a worker drain; only SIGKILL to the container makes a crash.
- A call cut off by a crash leaves no router row: count attempts from gaps (`cost_report.py`) or Temporal history.
- The dev server's `--search-attribute` flags did not register attributes on an existing database; use `temporal operator search-attribute create`.
- History as JSON base64-encodes payloads: search raw protobuf bytes, with a control.
- Jaeger v2's query API is `/api/v3/traces`; `/api/traces` returns 404.
- protobuf 6 has no `FieldDescriptor.label`; use `is_repeated`.
- zsh reads `$VAR:l...` as a modifier: write `${VAR}:llm_parse`.
- Port-forwards and keys for local runs: source the commands in [k8s/README.md](k8s/README.md), "Triage workers".
