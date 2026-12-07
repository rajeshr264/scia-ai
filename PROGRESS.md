## Status: M3 (P07) built; gate not met (one case differs between two runs)   (updated 2026-12-07T18:15Z)
## Spend today: $0.00 of $5 (every run used the fake model)

Plan: [durable workflows](docs/plans/durable-workflows.md). M1 (P01 to P03) and M2 (P04 to P06) are **merged into `main`** (#16 to #22, merged by the Developer 2026-12-07 03:38 to 03:46 UTC). M3 = P07: built, PR open as a draft, gate **not met** (see Blockers). M4 not started.

| Phase | Branch | PR | Gate |
|---|---|---|---|
| P01 to P06, PRD 13 | merged | #16 to #22 | Passed (see M2 notes in git history of this file) |
| P07 | `phase-07-simulation` (from `phase-06-otel`, now in `main`) | [#23](https://github.com/rajeshr264/scia-ai/pull/23) (draft) | **Not met.** One command runs one or all 13 scenarios; run report under `docs/devlog/`; full suite 1297 passed, 15 skipped; `--all --seed 7` twice (m3k, m3l): 13/13 passed in both, but `sim_compare.py` shows one difference (SCM-046 reminder count) |

## Done
- [x] T0a: hospitalist inbox panel (`/api/inbox`, `/api/inbox/review`, page section), five synthetic hospitalist logins, `hospitalist` role in `config/rules.yaml`, role guard on triage output (#23).
- [x] T0b: worker versioning live in k3s (`SCIA_BUILD_ID=v1`, deployment `scia-triage`, pinned); steps in `k8s/README.md` (#23).
- [x] T0c: heartbeats on model Activities (every 2 s, timeout 10 s); `SCIA_FAKE_MODEL_DELAY_S` (#23).
- [x] T0d: failure messages encoded; history search with a control (#23).
- [x] T1 to T4: load generator (batch, stream, burst), seeded clinicians (confirm, override, late, never; `--human`), fault injector with 13 named scenario files, run report with checks, time to recover, extra calls, extra and estimated cost, trace links and saved trace JSON (#23).
- [x] Spec [simulation](docs/specs/simulation.md) (Draft); runbook sections in [k8s/README.md](k8s/README.md); dated notes in ADR-005, ADR-009, ADR-019; [P07 devlog](docs/devlog/2026-12-07-p07-simulation.md); README Status row.

## Next
- [ ] Clear the gate (see Blockers): apply the proposed fix or another the Developer picks, then `uv run scripts/simulate.py --all --seed 7 --run-id m3m` and `... --run-id m3n`, then `uv run scripts/sim_compare.py docs/devlog/sim-runs/m3m/report.json docs/devlog/sim-runs/m3n/report.json` must print nothing. About 45 min; keep the laptop awake and the lid open.
- [ ] Then replace the m3k/m3l links in the devlog, README and PR #23 with the new pair.
- [ ] M4: not started; waits for the Developer's prompt.

## Blockers
- 2026-12-07 P07 gate: `sim_compare.py` on m3k and m3l is not empty after 5 honest attempts (each found and fixed a real cause; table in the [devlog](docs/devlog/2026-12-07-p07-simulation.md)). The last difference: in `network-partition-worker`, SCM-046 (profile confirm) got a reminder before the confirm in m3l but not in m3k. Which pod is cut is chosen by Temporal (whichever pod takes the target call), not by the seed, so the number of attempts the cut pod swallows varies (1 or 2, about 11 s each). With 2, the case reaches the inbox after the 20 s drill reminder. **Proposed fix (not built):** in `sim/scenarios/13-network-partition-worker.yaml`, set `clinicians: {never: 1.0}`, as already done for scenarios 3 and 5. Every case then gets new, reminder and escalation whatever the delay. Alternative: leave notice counts out of the comparison for cases delayed by a fault. Needs the Developer's pick, since it narrows what "same result" proves.
- 2026-12-07: the earlier blocker (PRs #16 to #18 unmerged) is **closed**: all of #16 to #22 are merged.

## Awaiting Developer decision
- The gate fix above.
- Hospitalist role: the PRD section 4 column and `config/rules.yaml` (assigned patients; demographics, vitals, medications and allergies, diagnoses, visits; no address, billing or SSN). PRD judgment call 4.
- The chat's "who can see" lists now include hospitalist. Graders accept any listed role, so no grade got harder; a paid eval rerun (`docs/upkeep.md`) is the Developer's call. The free `run_evals.py --known-fail` check passed.
- Spec [simulation](docs/specs/simulation.md) (Draft), and the dated notes in ADR-005, ADR-009, ADR-019 (Proposed, not decided).
- Carried over: whether the spend ledger is wired into the eval harness and web app and moved to Postgres; ADR-016 routing and ADR-020 stay Proposed.

## Handoff (plan Part F)

**Usage at stop:** 5-hour window 21% (resets Mon 12:50); 7-day window 35% (resets Fri 19:00). Real model spend $0.

**Task in progress:** none open in code. Branch `phase-07-simulation`, clean, pushed, at the commit that adds this file. All tests pass (1297 passed, 15 skipped); Ruff clean; 0 broken links. The only open item is the gate (Blockers).

**Cluster state (laptop k3s in Colima):**
- `scia-infra`: postgres-0, temporal, otel-collector, jaeger (in memory; the trace links in the m3k and m3l reports die when the Jaeger pod restarts; the JSON copies in `docs/devlog/sim-runs/*/traces/` stay).
- `scia`: scia-web 2, scia-clinical 1, scia-llm 2, image `scia:dev` from `phase-07-simulation`. No NetworkPolicy; no `scia-clinical-next`.
- **Live env vs git: match.** scia-clinical `SCIA_BUILD_ID=v1`, `SCIA_FAULTS=0`; scia-llm `SCIA_FAULTS=0`; no `SCIA_FAKE_MODEL_DELAY_S`. scia-web has `SCIA_TEMPORAL_ADDRESS` and `SCIA_CODEC_KEY` as in `k8s/deployment.yaml`.
- Temporal: worker deployment `scia-triage`, current build `v1`; ten drained build versions from the deploy drills (`<run>-v2`) remain registered; harmless.
- Postgres: kill switch (`run_state`) is `stop` since M1 (web chat only). Tables `sim_faults` and `sim_events` hold every drill's rows; 1606 `sim-*` triage cases from trial and gate runs. Run IDs are refused if used before, so pick new ones.
- Secrets unchanged: `scia-codec`, `scia-database`, `scia-secrets` (dummy model key), `scia-postgres`.

**Choices made this session that are not in an ADR** (all in PR #23 and the spec): partition = NetworkPolicy plus a DROP in the pod's netns; recovery proven from Temporal's poller list; extra cost = money past one paid call per step, cut-off calls estimated outside the total; the open-workflow alert lives in the simulator, not deployed; a guard-blocked output keeps nothing of the model's reply; scenarios 3 and 5 use clinicians that never answer.

**Traps found:**
- **The laptop sleeping mid-run** freezes the VM; on wake every timer fires at once, and the run looks fine from inside. The Mac's Energy settings now keep it awake when the display is off (set by the Developer); the simulator checks `host_stayed_awake` and fails a scenario the host slept through. A closed lid still sleeps. Check `pmset -g log` when end states differ.
- A NetworkPolicy does not cut an open connection on k3s; the drill also drops packets in the pod's netns. The cut is one-way, so the pod can still receive (and swallow) tasks.
- Workflow review timers count from the case's start: any delay before the inbox eats the 20/40/60 s drill window.
- A one-at-a-time clinician loop that queries each workflow lets one slow query delay every answer.
- Time-skipping test servers skip past heartbeat timeouts; test heartbeats with `ActivityEnvironment`.
- `temporal worker deployment describe -o json`: current build at `routingConfig.currentVersionBuildID`.
- Jaeger v3 returns whole traces; filter spans by `scia.case_id`.
- `run_evals.py --known-fail` needs `SCIA_TOKEN_SECRET`; generate a throwaway one into that command's environment.
- In zsh, a command line held in a variable is not split; a failed run can echo its contents. Use a script file (the session used one in the scratchpad) for queries that carry the Postgres password.
- Do not trust an earlier "merged" or "not merged" note: check `gh pr view`.
