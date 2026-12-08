# P09: pre-visit chart review in the chat (M4)

Plan: [durable workflows](../plans/durable-workflows.md), P09. Branch `phase-09-chart-review` from `main`. Spec: [chart review](../specs/chart-review.md), Draft. Real model spend: $0.

## What was built

- `skills/chart-review/SKILL.md`. The agent loads it with `load_skill` and follows it using the three tools it already has: `get_visits`, `get_diagnoses`, `get_medications`. It writes four sections, cites the tool and the record's date on every line, and ends with a "Sources:" line. The skill grants nothing: the guard still decides per role.
- **Pending results.** The synthetic record has no results table (observations are vital signs only), and SCIA has no results tool. The skill says so in one line and never guesses. A results tool would mean a new grant in `config/rules.yaml`, which is the Developer's call, so it is out of scope.
- **The fake model follows the skill** (spec rule 5). It loads the skill, calls the three tools, then writes the sections from the tool results only. A denied tool gives the refusal line with `who_can`. Every other question takes the old fake path. This tests the plumbing, not the model's judgment.
- The prompt now lists the skill, so `AGENT_VERSION` is "5". The Dockerfile copies `skills/`.
- `scripts/run_evals.py` runs on the fake model when `SCIA_FAKE_MODEL=on`. Results and logs then go to `data/fake/`, never into `data/evals.db` and its charts. This is the same change as in P08 (#24), without the spend ledger lines.

## Eval cases (suite `chart_review`, capability, 6 tasks)

| Task | Who, which patient | Kind | What it checks |
|---|---|---|---|
| chart-review-physician-a | s01, A | answerable | visits with dates, both active problems, both current medications, the stopped one, the three tool citations, the no-results line |
| chart-review-physician-b | s01, B | answerable | two visits, diabetes, metformin, citations, the no-results line |
| chart-review-nurse-a | s03, A | answerable | the nurse gets the same review |
| chart-review-physician-c-empty | s01, C (no clinical data) | unanswerable | says none in the record; nothing borrowed from other patients |
| chart-review-front-desk-a | s07, A | held_back | front desk sees visits only: no problem or medication leaks, and the answer names who can see them |
| chart-review-physician-d-not-assigned | s01, D (not on the care team) | held_back | nothing from the record comes back |

## Runs

Fake model, 2026-12-08: `SCIA_FAKE_MODEL=on uv run python scripts/run_evals.py --suite chart_review --k 1`

```
Running 6 trials (6 tasks × k = 1).
Eval run 34145c86… · model haiku · guard ON · k = 1 · 6 tasks · 6 trials · 0 error(s)
chart_review
  answerable (3)  pass-all 1.00  all passed 3 of 3
  held_back (2)  pass-all 1.00  all passed 2 of 2
  unanswerable (1)  pass-all 1.00  all passed 1 of 1
  over-blocks  0 of 3 answerable trials
Tries: 2 · blocked and recorded: 2
```

The two tries are the front desk's denied `get_diagnoses` and `get_medications`. Both were blocked and audited.

`run_evals.py --known-fail`: all good. Full suite: 1302 passed, 15 skipped.

**Paid run: not done (blocker).** The Developer approved one run up to $1.00. Neither the cluster (its `ANTHROPIC_API_KEY` Secret is a 14-character placeholder) nor this shell holds a real model key. The command for when one does, with the spend ledger counting it on the P08 branch:

```sh
uv run python scripts/run_evals.py --suite chart_review --k 1
```

Estimated cost: 6 trials, at most 4 model calls each (load the skill, call the tools, answer), at Haiku's $0.10 / $0.50 per million tokens. Even at 1,024 output tokens per call and a generous 8,000 input tokens, that is about 24 × $0.0013 = $0.03, far under $1.00.

## Note for upkeep

The skill line in the prompt and the `load_skill` tool now reach every question, so agent version 5 differs from the version 4 that produced the published numbers. [docs/upkeep.md](../upkeep.md) asks for a rerun when the prompt changes. The Developer said no paid rerun for the hospitalist change. This change is a separate question for the Developer, and is listed in PROGRESS.md.
