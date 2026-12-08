# ADR-020: Does a rule screen run before the model in triage?

- **Status:** **Proposed.** Bake-off B3 decides it (plan P08); the provisional default below is used until the Developer decides. Drafted by Claude on 2026-12-06.
- **Date drafted:** 2026-12-06
- **Serves:** [PRD](../PRD.md) R20 (triage workflow), R22 (operational goal: cost per case known).

## Question

Stanford's triage automation screens out some cases with fixed rules before any model call (arXiv 2603.17234). Should SCIA do the same, or send every case to the model?

## Options

| Option | Gain | Cost |
|---|---|---|
| A. **Rule screen, then the model** | Fewer model calls; excluded cases are explained by a rule, not a model | Rules to keep; a rule can be wrong for a whole group |
| B. The model for every case | One path | Every case paid for; the model may miss what a rule never misses |

## How it will be measured (bake-off B3)

On the 200 synthetic cases in `data/eval/scm_cases.jsonl` (labels by construction, [spec](../specs/scm-eval-labels.md)): model calls per 100 cases, cost per case, and the change in accuracy, reported per group (`tag`), not only overall. The rule screen uses only the structured fields (`admission`, `location`, `managing_group`, `planned_post_op_level`); the model sees only `pre_op_note` and `medications`.

## Provisional default

**Option A**, as in the paper. P04 builds the screen as fixed code; an excluded case ends as Negative with no model call.

## What would change it

The B3 memo (`docs/decisions/memos/`) shows the screen costs accuracy in a group that matters, or saves too little to be worth its rules.

## Update 2026-12-08: bake-off B3 measured (fake model only)

Claude ran B3 on all 200 cases with the fake model ([memo](../decisions/memos/b3-rules-before-models.md), report `docs/devlog/b3-runs/b3-fake-2/`).
- **Calls:** option A makes 164 model calls per 100 cases, option B 200.
- **Worst-case cost per case:** $0.000876 for A, $0.001078 for B.
- **Fairness:** option B was given the rules and the four structured fields in its prompt.
- **Not yet measured:** accuracy, sensitivity and specificity. They need the paid run the Developer approved (up to $2.50, estimated at most $0.39). No real model key was available, so it waits under Blockers.

The provisional default stays **Option A**. The status stays **Proposed**.

## Update 2026-12-08: B3 paid runs

The Developer accepted option A provisionally on 2026-12-08. Then three paid runs of all 200 cases (`b3-paid-1` to `b3-paid-3`, Claude Haiku 5.5, $0.2979 in all) measured accuracy ([memo](../decisions/memos/b3-rules-before-models.md), [summary](../devlog/b3-runs/paid-summary.md)):
- **Sensitivity:** 1.000 for both options in every run.
- **Specificity:** A 0.967, B 0.833 (means of 3 runs). B flagged about a third of the 36 cases the rules end.
- **No group was measurably worse with the rule screen.**
- **Parse failures** (defaulted to Maybe): A 2 to 11 per run, B 21 to 26.

The status stays **Proposed** until the Developer decides.

