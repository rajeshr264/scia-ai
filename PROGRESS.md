## Status: M4 (P08, P09) done; gate met except the two paid runs (blocked: no real model key)   (updated 2026-12-08T16:40Z)
## Spend today: $0.00 of $5 (ledger total for real rows, 2026-12-08; every run used the fake model)

Plan: [durable workflows](docs/plans/durable-workflows.md). M1 to M3 are merged into `main` (#16 to #23). M4 = P08 and P09: both built, both PRs open as drafts. **M5 not started**: it waits for the Developer's prompt.

| Phase | Branch | PR | Gate |
|---|---|---|---|
| P08 bake-offs (T0, B1, B3, B4) | `phase-08-bakeoffs` (from `main`) | [#24](https://github.com/rajeshr264/scia-ai/pull/24) (draft) | **Met, except the B3 paid run (blocked).** Three memos in the Part E format; numbers from committed reports; full suite with Postgres 1315 passed, 4 skipped; 0 broken links |
| P09 chart review | `phase-09-chart-review` (from `main`; worktree `../scia-p09`) | [#25](https://github.com/rajeshr264/scia-ai/pull/25) (draft) | **Met on the fake model (6 of 6); paid run blocked.** Full suite 1302 passed, 15 skipped (no Postgres); `--known-fail` all good |

## Done
- [x] T0: one spend ledger in Postgres, shared by `scia-llm`, `scia-web` and the eval harness. The proof test stops 3 callers at once at the cap ($0.019780 of $0.02). The fake run shows rows from each caller (#24).
- [x] B1: option (b), a Postgres job table, in `prototypes/b1-durable-engine/`. Run `b1a`: 11 of 12 scenarios passed, plus 1 N/A. [Memo](docs/decisions/memos/b1-durable-engine.md); ADR-009 dated note (#24).
- [x] B3: fake run `b3-fake-2` on all 200 cases. [Memo](docs/decisions/memos/b3-rules-before-models.md); ADR-020 dated note, still Proposed (#24).
- [x] B4: triage steps on `temporalio-openai-agents` 2.0.0 with LiteLLM, run `b4c` with a SIGKILL. [Memo](docs/decisions/memos/b4-agent-framework.md); ADR-009 dated note (#24).
- [x] P09: `skills/chart-review/SKILL.md`, a fake model that follows it, eval suite `chart_review` (6 tasks, 6 of 6 on the fake model), spec `docs/specs/chart-review.md` (on `phase-09-chart-review`) Draft, agent version 5 (#25).
- [x] The Developer's acceptances recorded: hospitalist column (PRD judgment call 4), simulation spec, and the 2026-12-07 notes in ADR-005, ADR-009 and ADR-019. They are marked accepted on 2026-12-08; no ADR's status changed (#24).

## Next
- [ ] When a real model key is in the environment: the B3 paid run, then the P09 paid run (commands under Blockers).
- [ ] M5: not started; waits for the Developer's prompt.

## Blockers
- 2026-12-08 P08 B3 paid run (approved up to $2.50): **not run.** The cluster's `ANTHROPIC_API_KEY` Secret is a 14-character placeholder, and the shell has no key. Estimate from the fake run at LiteLLM's bundled Haiku price: at most $0.3909 for all 200 cases and both options, so no sample is needed. Command, on `phase-08-bakeoffs` with a port-forward to Postgres and `SCIA_DATABASE_URL` set so the ledger counts it: `uv run prototypes/b3-rules-before-models/run_b3.py --run-id <new> --real`. Afterwards, add accuracy, sensitivity and specificity per tag to the B3 memo from that run's report.
- 2026-12-08 P09 paid run (approved up to $1.00): **not run**, for the same reason. Estimate: about $0.03. Command, on `phase-09-chart-review`: `uv run python scripts/run_evals.py --suite chart_review --k 1`.

## Awaiting Developer decision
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
