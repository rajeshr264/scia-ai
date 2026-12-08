## Status: M5 / M4 follow-ups F1, F2 done (#26); F3 blocked; P10 next   (updated 2026-12-08T18:30Z)
## Spend today: $0.00 of $5 (ledger total for real rows, 2026-12-08; every run used the fake model)

Plan: [durable workflows](docs/plans/durable-workflows.md). M1 to M3 merged (#16 to #23); P08 merged (#24). M5 started 2026-12-08.

| Phase | Branch | PR | Gate |
|---|---|---|---|
| P08 bake-offs | `phase-08-bakeoffs` | [#24](https://github.com/rajeshr264/scia-ai/pull/24) merged | Met except the B3 paid run (blocked) |
| P09 chart review | `phase-09-chart-review` | [#25](https://github.com/rajeshr264/scia-ai/pull/25) (draft) | **#25 ready to merge.** At `a088941`, with Postgres: 1320 passed, 4 skipped |
| M4 follow-ups F1 to F3 | `m4-followups` (from `phase-09-chart-review`, #25 unmerged) | [#26](https://github.com/rajeshr264/scia-ai/pull/26) (draft) | F1 tests pass, B1 and B4 memo changes in; with Postgres 1340 passed, 4 skipped; 0 broken links. F3 blocked (no key) |
| P10 learn docs | `phase-10-learn-docs` (from `m4-followups`) | not opened | not started |
| P11 final checks | `phase-11-final-checks` | not opened | not started |

## Done
- [x] T0: one spend ledger in Postgres, shared by `scia-llm`, `scia-web` and the eval harness. The proof test stops 3 callers at once at the cap ($0.019780 of $0.02). The fake run shows rows from each caller (#24).
- [x] B1: option (b), a Postgres job table, in `prototypes/b1-durable-engine/`. Run `b1a`: 11 of 12 scenarios passed, plus 1 N/A. [Memo](docs/decisions/memos/b1-durable-engine.md); ADR-009 dated note (#24).
- [x] B3: fake run `b3-fake-2` on all 200 cases. [Memo](docs/decisions/memos/b3-rules-before-models.md); ADR-020 dated note, still Proposed (#24).
- [x] B4: triage steps on `temporalio-openai-agents` 2.0.0 with LiteLLM, run `b4c` with a SIGKILL. [Memo](docs/decisions/memos/b4-agent-framework.md); ADR-009 dated note (#24).
- [x] P09: `skills/chart-review/SKILL.md`, a fake model that follows it, eval suite `chart_review` (6 tasks, 6 of 6 on the fake model), spec `docs/specs/chart-review.md` (on `phase-09-chart-review`) Draft, agent version 5 (#25).
- [x] The Developer's acceptances recorded: hospitalist column (PRD judgment call 4), simulation spec, and the 2026-12-07 notes in ADR-005, ADR-009 and ADR-019. They are marked accepted on 2026-12-08; no ADR's status changed (#24).

## Next
- [ ] P10: docs/learn files in the order 00, 01, 03, 04, 07, 10, 05, 06, 08, 09, 02; tutor skill; tutor-check.md; README.
- [ ] P11: the four final checks.
- [ ] When a real model key is in the environment: the B3 paid run, then the P09 paid run (commands under Blockers).
- [ ] M5: not started; waits for the Developer's prompt.

## Blockers
- 2026-12-08 M5 F3 paid runs (B3 k=3 up to $2.50; P09 up to $1.00; all suites at agent version 5, k=1, up to $0.50): **not run.** `scia/scia-secrets` `ANTHROPIC_API_KEY` is still a 14-character placeholder and the shell has no key. Needs the Developer to put the real key in the Secret (or the shell). Then, on `m4-followups` with the Postgres port-forward in a restart loop and `SCIA_DATABASE_URL` set: `run_b3.py --real` with 3 new run IDs; `run_evals.py --suite chart_review --k 1`; then each suite at k=1. Estimate each first.
- 2026-12-08 P08 B3 paid run (approved up to $2.50): **not run.** The cluster's `ANTHROPIC_API_KEY` Secret is a 14-character placeholder, and the shell has no key. Estimate from the fake run at LiteLLM's bundled Haiku price: at most $0.3909 for all 200 cases and both options, so no sample is needed. Command, on `phase-08-bakeoffs` with a port-forward to Postgres and `SCIA_DATABASE_URL` set so the ledger counts it: `uv run prototypes/b3-rules-before-models/run_b3.py --run-id <new> --real`. Afterwards, add accuracy, sensitivity and specificity per tag to the B3 memo from that run's report.
- 2026-12-08 P09 paid run (approved up to $1.00): **not run**, for the same reason. Estimate: about $0.03. Command, on `phase-09-chart-review`: `uv run python scripts/run_evals.py --suite chart_review --k 1`.

## Awaiting Developer decision
- **#25 ready to merge** (full suite with Postgres at `a088941`: 1320 passed, 4 skipped).
- Recorded in #26 as decided on 2026-12-08: memos B1, B4, B3 (provisionally), cost-tracking rules 7 to 11, the chart-review spec; ADR-009 Decided by the Developer (status line edit left to the Developer); ADR-020 stays Proposed; no codec key rotation (a gap).
- Chart-review spec amendment 1 (the `cites_record` grader), #26.
- Memo [B1](docs/decisions/memos/b1-durable-engine.md) (provisional default: Temporal).
- Memo [B3](docs/decisions/memos/b3-rules-before-models.md) (provisional default: rule screen, then the model; accuracy waits for the paid run).
- Memo [B4](docs/decisions/memos/b4-agent-framework.md) (provisional default: SCIA's own LiteLLM Activities, D7 as written).
- Dated notes of 2026-12-08 in ADR-009 (B1, B4) and ADR-020 (B3), all Proposed.
- Spec amendment M4 T0 in [cost tracking](docs/specs/cost-tracking.md) (Draft), rules 7 to 11.
- Spec `docs/specs/chart-review.md` (Draft, on `phase-09-chart-review`, #25) and its 6 eval tasks.
- P09 changes the prompt for every question: the skills list and the `load_skill` tool now appear, so agent version 4 becomes 5. [docs/upkeep.md](docs/upkeep.md) asks for a paid rerun of the suites when the prompt changes. That rerun is the Developer's call.
- Whether to rotate the dev cluster's codec key (see Traps).

## Handoff (plan Part F)

**Usage at stop:** 5-hour window 45% (resets Tue 12:40); 7-day window 52% (resets Fri 19:00). `budget_check.py` exit 0 after every task. Real model spend $0.

**Task in progress:** none. Both branches are clean and pushed.
- `phase-08-bakeoffs` holds this file.
- `phase-09-chart-review` is checked out in the worktree `/Users/rajeshr/GitHub/scia-p09`. Remove it with `git worktree remove ../scia-p09` when it is no longer needed. Its `data/scia.db` is a copy and is gitignored.
- **Merge note:** both branches change `scripts/run_evals.py` (fake mode). P08 also adds the ledger lines. Merge P08 first, then P09's change to that file is a no-op except `.gitignore`.

**Cluster state (laptop k3s in Colima):**
- `scia`: scia-web 2, scia-llm 2, scia-clinical 1, image `scia:dev` built from `phase-08-bakeoffs` (T0). Env matches git: `SCIA_FAULTS=0`, `SCIA_BUILD_ID=v1`, `SCIA_FAKE_MODEL=on`.
- The B1 deployments (`b1-llm`, `b1-clinical`) are deleted. The image `scia-b1:dev` and the tables `b1_cases`, `b1_jobs`, `b1_attempts` and `b1_workers` remain in Postgres. They are harmless; drop them if wanted.
- The `spend` table holds today's fake rows. Seven are `reserved`, left by pods killed in the B1 drills. They are fake, so they never count toward the cap.
- Temporal: task queue `b4-agents` has no worker. The `b4-*` workflows are closed.
- Port-forwards for Postgres (55432) and Temporal (7233) ran in self-restarting shell loops during the session. They were stopped at the end.

**Choices made this session not yet in an ADR** (all are in the PRs, memos or devlog):
- Fake ledger rows are priced at list price with `real=false`.
- A SIGKILLed call's ledger row stays `reserved` until the day ends (safe but conservative). An expiry for open reservations is not built.
- Fake eval runs write to `data/fake/`.
- B3 option (b) gets the rules and fields in its prompt, to be fair.
- B1 option (b) reuses SCIA's step code through `ActivityEnvironment`, so only the engine differs.
- B4 logs cost through a LiteLLM callback with request ID `<workflow>/<activity type>-<activity id>/<attempt>`.
- The chart review is a skill, not a new tool, so no grant changed. It says results can't be checked, because the record has no results.

**Traps found:**
- **Codec key printed in part.** A `sed` redaction broke on a base64 key that contains `/`. The error printed part of the dev cluster's codec key into this session's tool output; it is in no file or commit. Redact with Python `str.replace`, never `sed`. The Developer may want to rotate the dev codec key.
- **Postgres restarts kill port-forwards.** The postgres-down drill restarts the pod, and a `kubectl port-forward` dies with it. Later runs then fail with `StoreUnavailable`. Run the port-forward in a restart loop.
- **Stray workers.** A B4 worker from an earlier run kept polling the same queue and served part of a later run's calls (runs `b4a` and `b4b` were thrown away). Start test workers in their own process group, kill the group, and check `pgrep -f "m b4.worker"` is empty before a run. `run_b4.py` now does all three.
- **Agents SDK model names.** With `LitellmProvider`, pass LiteLLM's name (`anthropic/claude-haiku-5-5`). The `litellm/` prefix is only for the default provider, and with it every call fails as a non-retryable 400.
- **LiteLLM's mock usage is fixed at 10 in and 20 out.** Token counts from a fake run need `litellm.token_counter` (B3 does this).
- **`SCIA_DATABASE_URL` in pytest's environment** breaks two settings tests. Run pytest with only `SCIA_TEST_DATABASE_URL` set.
- **Ruff `--fix` on the whole tree** reorders imports in `tests/test_triage_telemetry.py`, which is already like that on `main`. Leave it out of phase diffs.
- From M3, still true: the laptop must not sleep mid-run; run IDs can't be reused; check PR state with `gh pr view`, not notes.
