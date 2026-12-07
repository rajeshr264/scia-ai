## Status: M1 done (P01, P02, P03); all three PRs open as drafts   (updated 2026-12-06)
## Spend today: $0.00 of $5 (every drill used the fake model)

Plan: [durable workflows](docs/plans/durable-workflows.md). Milestone M1 = P01, P02, P03. **M1 is done.** Next milestone: M2 (P04, P05, P06), started by the Developer's own prompt.

| Phase | Branch | PR | Gate |
|---|---|---|---|
| P01 | `phase-01-cluster-services` (from `main`) | [#16](https://github.com/rajeshr264/scia-ai/pull/16) | Passed: E6 merged (#13); Colima 4 CPUs, 8 GiB; Postgres, Temporal, collector, Jaeger Ready; suite passes |
| P02 | `phase-02-postgres-state` (from P01) | [#17](https://github.com/rajeshr264/scia-ai/pull/17) | Passed: 40/40 answered with a pod deleted; kill switch 0.43 to 0.44 s (was 70.9 to 80.7 s); fails closed; records survive |
| P03 | `phase-03-docs` (from P02) | [#18](https://github.com/rajeshr264/scia-ai/pull/18) | Passed: ADRs link the PRD; 76 Markdown files, 0 broken links |

Merge in order: #16, then #17, then #18.

## Done
- [x] P01 T1 E6 timing run: merged as PR #13 (2026-12-05); timings and kill switch delay in [the devlog](docs/devlog/2026-12-05-container-e6-timing.md).
- [x] P01 T2 Colima resized to 4 CPUs, 8 GiB. Only SCIA's own dummy-key pod was running.
- [x] P01 T3 Postgres 18.7, Temporal dev server (CLI 1.10.1, server 1.32.2), OTel collector 0.166.0, Jaeger 2.23.0 Ready in `scia-infra` (#16).
- [x] P01 T4 LiteLLM's bundled Haiku 5.5 price matches the published price ([containerize spec, section G](docs/specs/containerize-phase1.md)).
- [x] P02 T1 audit, transcript, router log in Postgres with `SCIA_DATABASE_URL`; `readings` table made (R19 not built) (#17).
- [x] P02 T2 audit fails closed: unit test (unreachable database) and drill (Postgres down).
- [x] P02 T2b kill switch is a Postgres row: 0.43 to 0.44 s; before and after in [ADR-005](docs/adr/005-guard.md).
- [x] P02 T3 two web replicas; one pod deleted during 40 questions: 40/40 answered and audited ([P02 devlog](docs/devlog/2026-12-06-p02-postgres-state.md)).
- [x] P03 T1 PRD draft 12: use case 2, simulation, R20 to R23 (#18).
- [x] P03 T2 ADRs 016 to 020 new; ADR-009 and ADR-012 dated updates (#18).
- [x] P03 T3 decision log: D1 to D16 mapped to the 2026-12-04 picks (#18).
- [x] P03 T4 at-a-glance diagram with Temporal, workers, task queues, Postgres, collector, Jaeger (#18).

## Next (M2, not started)
- [ ] P04 SCM triage workflow on Temporal. Branch `phase-04-...` from `phase-03-docs` (or from `main` once #16 to #18 are merged).

## Blockers
- (none)

## Awaiting Developer decision
- `timeout_seconds: 30` for `haiku` (rule J4, E6 run): proposed in [the E6 devlog](docs/devlog/2026-12-05-container-e6-timing.md), not in `config/models.yaml`.
- Specs written as Draft under plan rule A1, built without waiting: [cluster services](docs/specs/cluster-services.md), [postgres state](docs/specs/postgres-state.md).
- Claude's drafts under D1 to D16: PRD draft 12; ADRs 016 to 020; dated updates in ADR-005, 007, 009, 012; the decision log update; CLAUDE.md step 4 (D16).
- [ADR-016](docs/adr/016-cost-per-case.md) routing and [ADR-020](docs/adr/020-rules-before-models.md) rules-before-models: Proposed until bake-offs B2 and B3. Provisional default for 020: rule screen first.
- ADR count: the plan lists 7 new ADRs; 2 became dated updates (009, 012) per the ADR README rule 4. Say if you want them as new files instead.

## Handoff (plan Part F)

**Usage at stop:** 5-hour window: 33% used, resets Sun 20:40;7-day window:  22% used, resets Fri 19:00;

**Cluster state left behind (laptop k3s in Colima, 4 CPUs, 8 GiB):**
- Namespace `scia-infra`: postgres-0, temporal, otel-collector, jaeger, all 1/1. Secret `scia-postgres` (random password, made by runbook command).
- Namespace `scia`: `scia-web` with 2 pods on image `scia:dev` built from `phase-02-postgres-state`; Secret `scia-database`; Secret `scia-secrets` holds the **dummy** key.
- **`SCIA_FAKE_MODEL=on` is set on the live deployment** (`kubectl set env`), not in the manifest. A `kubectl apply -f k8s/deployment.yaml` turns it off.
- Kill switch row: `stop`.
- PVC `scia-state` still exists, unused since P02; it holds the E3 to E6 SQLite files.

**Choices not yet in an ADR or PR:** none; every choice is listed in the PR it belongs to.

**Traps found:**
- `kubectl exec` adds about 0.4 s to any timing that runs a command in a pod. Measure from inside the pod when the number matters.
- With Postgres down, the kill switch read fails first, so a live drill can't show an `audit_failed` deny; the unit test covers that path.
- An ask that failed because Postgres was down was reported as "could not reach the model" (502). Fixed in #17: `StoreUnavailable` gives a 503.
- LiteLLM rejects a model name it can't map to a provider, even in mock mode: give the fake model a real name such as `anthropic/claude-haiku-5-5`.
- `scripts/budget_check.py` and `scripts/make_scm_cases.py` (from `main`) have Ruff findings; left alone, noted in #16.
- `scripts/timing_run.py report` still reads SQLite only.
- Run the Postgres tests with `SCIA_TEST_DATABASE_URL` through `kubectl port-forward -n scia-infra svc/postgres 55432:5432`; read the password from Secret `scia-postgres` into a shell variable without printing it.
