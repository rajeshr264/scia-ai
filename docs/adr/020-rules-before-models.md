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
