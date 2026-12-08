# Should a rule screen run before the model in triage, or should the model see every case?
Status: Accepted provisionally by the Developer on 2026-12-08 (rules first), pending the paid run; the paid run is now done (below). ADR-020 stays Proposed.
Provisional default: (a) rule screen, then the model, used by later phases until decided

Bake-off B3 of the [durable workflows plan](../../plans/durable-workflows.md) (P08). Decision record: [ADR-020](../../adr/020-rules-before-models.md) (Proposed). Written by Claude on 2026-12-08.

## Options

- **(a) Rule screen, then the model.** P04's code. Rules R1 to R4 run on four structured fields: admission, location, managing group, planned post-op level. A case a rule catches ends as Negative with no model call. Every other case gets the triage call and the parse call, and the model sees only the note and the medications.
- **(b) The model for every case.** No rules in code. To make this the strongest fair version, the model gets the four structured fields and the text of rules R1 to R4 in its prompt. Without them it could never get the 18 cases that are sick but excluded by a rule (tag `rule_beats_sick`).

## How we measured (setup, sample size, seed, cost spent)

- **Runner:** [`prototypes/b3-rules-before-models/run_b3.py`](../../../prototypes/b3-rules-before-models/run_b3.py). Both options call the model through SCIA's router and the shared spend ledger.
- **Fake-model run:** `b3-fake-2`, 2026-12-08, all 200 cases in `data/eval/scm_cases.jsonl`, seed 7 (a seed matters only for a sample). Report: [b3-fake-2](../../devlog/b3-runs/b3-fake-2/report.md).
  - The fake model's own token counts are fixed (10 in, 20 out). So the run takes each call's input tokens from LiteLLM's local token counter, and its output tokens from the fake's short replies.
  - The fake's labels come from a keyword table, so its accuracy is not a measurement and is not reported.
- **Cost spent:** $0.
- **Paid runs: done, 2026-12-08.** Three runs, `b3-paid-1` to `b3-paid-3`, all 200 cases, Claude Haiku 5.5 (`anthropic/claude-haiku-5-5`), each about 202 s. Real spend **$0.2979** for the three, from the shared ledger (approved up to $2.50). Each report records git commit `6a254ec` and the cluster's image IDs. Runs 2 and 3 say "dirty tree" only because the earlier runs' report folders were not yet committed; no code changed between runs.
  - The estimate made before them, from the fake run's tokens and LiteLLM's bundled price for Claude Haiku 5.5 ($0.10 in, $0.50 out, per million tokens), with every reply priced at the 1,024-token maximum: all 200 cases, both options, cost at most **$0.3909**. So the paid run needs no sample: all 200 cases fit the $2.50 limit.
  - Command: `uv run prototypes/b3-rules-before-models/run_b3.py --run-id <new> --real`.

## Results (table of metrics per option)

From [b3-fake-2](../../devlog/b3-runs/b3-fake-2/report.md), 200 cases:

| Metric | (a) rule screen, then model | (b) model for every case |
|---|---|---|
| Cases ended by a rule, no model call | 36 | 0 |
| Model calls | 328 | 400 |
| Model calls per 100 cases | 164.0 | 200.0 |
| Input tokens (local token counter) | 72,994 | 108,901 |
| Cost per case at the 1,024-token maximum reply (worst case) | $0.000876 | $0.001078 |
| Cost for 200 cases, worst case | $0.175235 | $0.21569 |
| Cost for 200 cases with the fake's short replies (a floor) | $0.009896 | $0.014064 |
| Accuracy, sensitivity, specificity | see the paid-run tables below | see below |

### Paid runs (real model), 3 runs of all 200 cases

From the three reports, summed by [`analyze_b3.py`](../../../prototypes/b3-rules-before-models/analyze_b3.py) into [paid-summary.md](../../devlog/b3-runs/paid-summary.md). Each cell: mean of the 3 runs (min–max across runs), then the widest 95% Wilson interval of the three. "Flagged" means Affirmative or Maybe, as the paper counts it. "Traps" pools every tag other than the four named.

| Group (cases) | Metric | (a) rule screen, then model | (b) model for every case |
|---|---|---|---|
| Overall (200) | accuracy | 0.885 (0.865–0.905), CI 0.81–0.94 | 0.823 (0.805–0.845), CI 0.74–0.89 |
| | sensitivity (100 positive) | 1.000 (1.000–1.000), CI 0.96–1.00 | 1.000 (1.000–1.000), CI 0.96–1.00 |
| | specificity (100 negative) | 0.967 (0.940–0.990), CI 0.88–1.00 | 0.833 (0.820–0.850), CI 0.73–0.91 |
| rule_beats_sick (18, all Negative) | accuracy = specificity | 1.000, CI 0.82–1.00 | 0.648 (0.611–0.667), CI 0.39–0.84 |
| rule_clean (18, all Negative) | accuracy = specificity | 1.000, CI 0.82–1.00 | 0.630 (0.500–0.722), CI 0.29–0.88 |
| clean (24, all Negative) | accuracy = specificity | 0.958 (0.958–0.958), CI 0.80–0.99 | 0.931 (0.875–0.958), CI 0.69–0.99 |
| single (78, all positive) | accuracy | 0.752 (0.744–0.769), CI 0.64–0.85 | 0.761 (0.731–0.795), CI 0.62–0.87 |
| | sensitivity | 1.000, CI 0.95–1.00 | 1.000, CI 0.95–1.00 |
| traps (62: 22 positive, 40 negative) | accuracy | 0.957 (0.903–1.000), CI 0.80–1.00 | 0.968 (0.968–0.968), CI 0.89–0.99 |
| | sensitivity | 1.000, CI 0.85–1.00 | 1.000, CI 0.85–1.00 |
| | specificity | 0.942 (0.875–1.000), CI 0.74–1.00 | 0.950 (0.950–0.950), CI 0.83–0.99 |

| Paid-run metric, per run (runs 1 / 2 / 3) | (a) | (b) |
|---|---|---|
| Real cost per case | $0.000193 / $0.000194 / $0.000190 | $0.000299 / $0.000308 / $0.000306 |
| Parse failures (defaulted to Maybe) | 7 / 2 / 11 | 26 / 21 / 23 |

**Groups where the rule screen did worse:** `single` accuracy (0.752 against 0.761), trap accuracy (0.957 against 0.968) and trap specificity (0.942 against 0.950). Each gap is smaller than the spread across runs and well inside the intervals, and these cases go to the model in both options. So the rule screen made no group measurably worse. It was clearly better only on the cases the rules decide.

## What the numbers mean (plain words, 5 lines max)

1. Both options flagged every case that needed a hospitalist (sensitivity 1.000 in all 3 runs).
2. The rule screen's gain is specificity: 0.967 against 0.833 overall. Asked with the rules in its prompt, the model still flagged about a third of the cases a rule should end (rule_beats_sick 0.648, rule_clean 0.630).
3. The model's real parse step failed 2 to 26 times per run, and each failure became Maybe. Option (b) failed more often (21 to 26 against 2 to 11). The fake run could not show this.
4. Real cost is about $0.0002 a case for (a) and $0.0003 for (b): too small to decide on.
5. Most remaining errors are Affirmative and Maybe swapped on `single` cases (accuracy about 0.75 in both options). That swap never changes whether a case is flagged.

## Recommendation and why

Keep **(a)** as the provisional default, as ADR-020 and the paper have it.
- It makes fewer calls.
- It explains each excluded case by a named rule, not by a model's reading.
- It can't miss a rule because of a long or confusing note.

The cost saving alone is too small to decide on. The paid runs back this: the same sensitivity, and higher specificity on the cases the rules decide, with no group measurably worse.

## What would change this decision

- The paid run shows (b) as good as (a) on the rule tags and clearly better elsewhere. That would mean the rules' four fields carry no information the model lacks, and one path is simpler to run.
- A rule turns out wrong for a whole group, for example planned-ICU cases the hospitalists do want to see. A model rule could bend where code can't. (R4 is SCIA's own addition, not the paper's.)
- A much more expensive model is chosen in B2, which makes the saved calls matter in dollars.

## Cost to undo if we pick wrong

Low.
- **From (a) to (b):** remove the short `rule_screen` function in `scia/triage/rules.py` and its one branch in the workflow, and add the rules and fields to the triage prompt. That is a prompt change, so the triage evals must be rerun.
- **From (b) to (a):** the reverse.

Cases already closed keep their route in `triage_cases`, so earlier runs stay readable either way.
