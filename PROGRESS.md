## Status: M1 / P01 T3 done, P01 PR open   (updated 2026-12-06)
## Spend today: $0.00 of $5

Plan: [durable workflows](docs/plans/durable-workflows.md). Milestone M1 = P01, P02, P03.

## Done
- [x] P01 T1 E6 timing run: merged as PR #13 (2026-12-05). Timings and kill switch delay in [the devlog](docs/devlog/2026-12-05-container-e6-timing.md).
- [x] P01 T2 Colima resized to 4 CPUs, 8 GiB (2026-12-06). Nothing the Developer started was running: only SCIA's own pod on the dummy key.
- [x] P01 T3 Postgres 18.7, Temporal dev server (CLI 1.10.1, server 1.32.2), OTel collector 0.166.0 and Jaeger 2.23.0 Ready in namespace `scia-infra`.
- [x] P01 T4 LiteLLM bundled price for Haiku 5.5 matches the published price ([containerize spec, section G](docs/specs/containerize-phase1.md)).

## Next
- [ ] P01 gate: full test suite, then mark the P01 PR ready.
- [ ] P02 T1 audit, transcript, router state to Postgres (readings: R19 is not built; create its table only).
- [ ] P02 T2 audit still fails closed.
- [ ] P02 T2b kill switch as a Postgres row, timed.
- [ ] P02 T3 two web replicas; pod kill mid-session.
- [ ] P03 T1-T4 PRD, ADRs, decision log D1-D16, at-a-glance diagram.

## Blockers
- (none)

## Awaiting Developer decision
- `timeout_seconds: 30` for `haiku` (rule J4, from the E6 run): proposed in [the E6 devlog](docs/devlog/2026-12-05-container-e6-timing.md), not yet in `config/models.yaml`.
- [Cluster services spec](docs/specs/cluster-services.md): written as Draft under plan rule A1; the Developer reviews it in the P01 PR.
