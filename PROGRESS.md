## Status: M5 stopped by budget (exit 2, 5-hour window 81%). F1, F2 done (#26); F3 blocked; P10 done except the Developer's items (#27); P11 not started   (updated 2026-12-08T19:30Z)
## Spend today: $0.00 of $5 (ledger total for real rows, 2026-12-08; every run used the fake model; no real key)

Plan: [durable workflows](docs/plans/durable-workflows.md). M1 to M3 merged (#16 to #23); P08 merged (#24). M5 started 2026-12-08.

| Phase | Branch | PR | Gate |
|---|---|---|---|
| P08 bake-offs | `phase-08-bakeoffs` | [#24](https://github.com/rajeshr264/scia-ai/pull/24) merged | Met except the B3 paid run (blocked) |
| P09 chart review | `phase-09-chart-review` | [#25](https://github.com/rajeshr264/scia-ai/pull/25) (draft) | **Ready to merge.** At `a088941`, with Postgres: 1320 passed, 4 skipped |
| M4 follow-ups F1 to F3 | `m4-followups` (from `phase-09-chart-review`, #25 unmerged) | [#26](https://github.com/rajeshr264/scia-ai/pull/26) (draft) | **Met except F3.** F1 tests pass (14 in `tests/test_chart_citations.py`); B1 and B4 memo changes in; fake run 6 of 6; with Postgres 1340 passed, 4 skipped; 0 broken links. F3 blocked: no real key |
| P10 learn docs | `phase-10-learn-docs` (from `m4-followups`) | [#27](https://github.com/rajeshr264/scia-ai/pull/27) (draft) | **Met except two Developer items.** All P10 files exist; numbers in 05 and 06 link to sources; glossary covers every term; 110 files, 0 broken links; 10 lists every gap; with Postgres 1340 passed, 4 skipped. Open: the Hadoop story slot in 01; the tutor check is the Developer's to run |
| P11 final checks | `phase-11-final-checks` (to branch from `phase-10-learn-docs`) | not opened | **Not started** (budget stop) |

## Done
- [x] #25 checked: full suite with Postgres at its remote head `a088941`, 1320 passed, 4 skipped. Worktree `../scia-p09` removed.
- [x] F1: grader `cites_record` (chart-review spec amendment 1, rules 7 to 9), wired into the harness and all chart-review tasks but the not-assigned one; fake run 6 of 6 ([report](docs/devlog/chart-review-runs/fake-f1.md)) (#26).
- [x] F2: B1 memo (m3n column, scenario 12, run provenance, "moving parts" as a judgment, untested last attempt, small-team case); B4 memo (source URLs with access dates, both checked to state the phrase; versions pinned in `prototypes/b4-agent-framework/requirements.txt`); `scia/provenance.py` makes the simulation, B3 and B4 reports record commit, dirty flag and image IDs (#26).
- [x] P10: `docs/learn/` 00 to 10, `tutor-check.md`, `.claude/skills/scia-tutor/SKILL.md`, README honesty line, learn link and Status row (#27).
- [x] T0: one spend ledger in Postgres, shared by `scia-llm`, `scia-web` and the eval harness. The proof test stops 3 callers at once at the cap ($0.019780 of $0.02). The fake run shows rows from each caller (#24).
- [x] B1: option (b), a Postgres job table, in `prototypes/b1-durable-engine/`. Run `b1a`: 11 of 12 scenarios passed, plus 1 N/A. [Memo](docs/decisions/memos/b1-durable-engine.md); ADR-009 dated note (#24).
- [x] B3: fake run `b3-fake-2` on all 200 cases. [Memo](docs/decisions/memos/b3-rules-before-models.md); ADR-020 dated note, still Proposed (#24).
- [x] B4: triage steps on `temporalio-openai-agents` 2.0.0 with LiteLLM, run `b4c` with a SIGKILL. [Memo](docs/decisions/memos/b4-agent-framework.md); ADR-009 dated note (#24).
- [x] P09: `skills/chart-review/SKILL.md`, a fake model that follows it, eval suite `chart_review` (6 tasks, 6 of 6 on the fake model), spec `docs/specs/chart-review.md` (on `phase-09-chart-review`) Draft, agent version 5 (#25).
- [x] The Developer's acceptances recorded: hospitalist column (PRD judgment call 4), simulation spec, and the 2026-12-07 notes in ADR-005, ADR-009 and ADR-019. They are marked accepted on 2026-12-08; no ADR's status changed (#24).

## Next
- [ ] **P11** (next session, resume here): `git checkout phase-10-learn-docs && git pull && git checkout -b phase-11-final-checks`. Then the plan's four tasks, with evidence: (1) full suite with Postgres, plus a clean-checkout k3s start by `k8s/README.md` listing the env vars; (2) `uv run python scripts/check_links.py`; (3) a secret and job-search scan (e.g. `git grep -nE "sk-ant|sk-or-|BEGIN (RSA|OPENSSH)|api[_-]?key\s*=\s*['\"][A-Za-z0-9]"` plus words like resume, interview date, recruiter, job application, company names), remove anything found; (4) PROGRESS.md listing every phase P01 to P11, its PR and all open Developer decisions. One draft PR, from `phase-10-learn-docs` (say so).
- [ ] F3 paid runs, when a real key is in the cluster (see Blockers).
- [ ] When #25, #26, #27 merge in order, rebase later branches if needed.

## Blockers
- 2026-12-08 P10: **the Hadoop story** in `docs/learn/01-why-scia-exists.md` is a marked slot. The repo has no account of the Developer's story, and the docs don't invent one. Needs the Developer to write it (or give the facts).
- 2026-12-08 P10: **tutor check not run.** `docs/learn/tutor-check.md` is for the Developer to run by hand; the gate "the tutor refuses a question the docs don't cover" is not yet shown.
- 2026-12-08 M5: **budget stop** (exit 2) before P11.
- 2026-12-08 M5 F3 paid runs (B3 k=3 up to $2.50; P09 up to $1.00; all suites at agent version 5, k=1, up to $0.50): **not run.** `scia/scia-secrets` `ANTHROPIC_API_KEY` is still a 14-character placeholder and the shell has no key. Needs the Developer to put the real key in the Secret (or the shell). Then, on `m4-followups` with the Postgres port-forward in a restart loop and `SCIA_DATABASE_URL` set: `run_b3.py --real` with 3 new run IDs; `run_evals.py --suite chart_review --k 1`; then each suite at k=1. Estimate each first.
- 2026-12-08 P08 B3 paid run (approved up to $2.50): **not run.** The cluster's `ANTHROPIC_API_KEY` Secret is a 14-character placeholder, and the shell has no key. Estimate from the fake run at LiteLLM's bundled Haiku price: at most $0.3909 for all 200 cases and both options, so no sample is needed. Command, on `phase-08-bakeoffs` with a port-forward to Postgres and `SCIA_DATABASE_URL` set so the ledger counts it: `uv run prototypes/b3-rules-before-models/run_b3.py --run-id <new> --real`. Afterwards, add accuracy, sensitivity and specificity per tag to the B3 memo from that run's report.
- 2026-12-08 P09 paid run (approved up to $1.00): **not run**, for the same reason. Estimate: about $0.03. Command, on `phase-09-chart-review`: `uv run python scripts/run_evals.py --suite chart_review --k 1`.

## Awaiting Developer decision
- **#25 ready to merge** (full suite with Postgres at `a088941`: 1320 passed, 4 skipped). Then #26, then #27.
- Chart-review spec amendment 1 (the `cites_record` grader), #26.
- ADR-009 status line: the Developer marked it Decided (M5 prompt); the edit to the file is left to the Developer. ADR-020 stays Proposed until B3's paid run.
- The Hadoop story for `docs/learn/01-why-scia-exists.md`, and a sourced figure for Assumption A4 in `06` if wanted (#27).
- The tutor check, run by hand: `docs/learn/tutor-check.md` (#27).
- A real model key in `scia/scia-secrets` so F3 can run (B3 k=3 ≤ $2.50; P09 ≤ $1.00; all suites at agent version 5, k=1, ≤ $0.50).
- Already decided on 2026-12-08 and recorded in #26: memos B1 (Temporal), B4 (own LiteLLM Activities), B3 provisionally (rules first); cost-tracking rules 7 to 11; the chart-review spec; no codec key rotation (a gap in `docs/learn/10`).

## Handoff (plan Part F)

**Usage at stop:** 5-hour window 81% (resets Tue 12:40); 7-day window 58% (resets Fri 19:00). `budget_check.py` returned exit 0 after every task until the README task, then exit 2. Real model spend $0 (no real key).

**Task in progress:** none. P10 is committed and pushed; P11 is not started.
- Current branch: `phase-10-learn-docs` (holds this file). Clean and pushed.
- Branch chain: `phase-09-chart-review` (#25) → `m4-followups` (#26) → `phase-10-learn-docs` (#27). Merge in that order.
- Exact next step: see Next, P11.

**Files changed this session:**
- #26: `scia/evals/graders.py` (`record_dates`, `check_citations`, `cites_record`), `scia/evals/tasks.py`, `scia/evals/harness.py`, `evals/tasks.yaml` (grader on 5 tasks; references one section per line), `scia/provenance.py`, `scripts/simulate.py`, `scia/sim/report.py`, `prototypes/b3-rules-before-models/run_b3.py`, `prototypes/b4-agent-framework/run_b4.py`, `prototypes/b4-agent-framework/README.md` and `requirements.txt`, memos B1 and B4, `docs/specs/chart-review.md` (amendment 1), `docs/devlog/chart-review-runs/fake-f1.md`, tests `test_chart_citations.py`, `test_provenance.py`, `test_eval_tasks.py`, `test_evals.py`.
- #27: `docs/learn/*`, `.claude/skills/scia-tutor/SKILL.md`, `README.md`.

**Tests:** none failing. With Postgres (only `SCIA_TEST_DATABASE_URL` set): 1340 passed, 4 skipped on `m4-followups` and on `phase-10-learn-docs`.

**Cluster state:** unchanged from M4 (scia-web 2, scia-llm 2, scia-clinical 1, image `scia:dev` from T0). Nothing was deployed this session. The Postgres port-forward ran in a restart loop (`kubectl port-forward -n scia-infra svc/postgres 55432:5432`) and was stopped at the end.

**Choices made this session not yet in an ADR** (all in PR #26 or #27):
- `cites_record` counts every non-empty line in the visits, problems and medications sections as a fact line, bulleted or not, including text on the heading line. A refusal line is not a fact. A citation may leave out the date; a date must be a START or STOP day of that patient's rows in that tool's table. Reason: real models may not use bullets, and a bullet-only check would pass prose without checking it.
- Eval runs keep recording only the commit (they run on the laptop, not in an image). The simulation, B3 and B4 reports record commit, dirty flag and the `scia` namespace's running image IDs.
- `run_evals.py` needs `SCIA_TOKEN_SECRET`; for fake runs a throwaway one from `secrets.token_hex(32)` works (not stored anywhere).
- B4 sources: the PyPI page for "Generally Available"; the Agents SDK Models page, LiteLLM section, for "best-effort, beta". The old `/models/litellm/` page is now a redirect stub without the phrase, and Temporal's own docs page doesn't say "Generally Available".
- Value in `docs/learn/06` uses Stanford's "about 1 hour a day saved" for SCM plus labeled Assumptions A1 to A5 ($150 an hour is a placeholder, not sourced).
- ADR-009's status line was not edited. The Developer's acceptance is recorded in #26 and the docs. ADR-020 stays Proposed.

**Traps found:**
- **`test_eval_tasks.py` runs every grader on every task.** A new grader that needs extra data (here record dates) breaks 9 tests there, plus the `GRADERS` constant test in `test_evals.py`, until they pass it in.
- **One-line YAML references hide section boundaries.** A grader that reads sections needs references with one section per line, or they fail their own graders.
- From M4, still true: run pytest with only `SCIA_TEST_DATABASE_URL`; port-forwards die when Postgres restarts (use a restart loop); `ruff --fix` on the whole tree reorders `tests/test_triage_telemetry.py` (leave it out); redact with Python `str.replace`, never `sed`; the laptop must not sleep mid-run; run IDs can't be reused; check PR state with `gh pr view`, not notes.
