# Should a rule screen run before the model in triage, or should the model see every case?
Status: Awaiting Developer decision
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
- **Paid run: not done.** The Developer approved one up to $2.50. Neither the cluster nor this shell holds a real model key, so it is listed under Blockers in PROGRESS.md.
  - The estimate, from the fake run's tokens and LiteLLM's bundled price for Claude Haiku 5.5 ($0.10 in, $0.50 out, per million tokens), with every reply priced at the 1,024-token maximum: all 200 cases, both options, cost at most **$0.3909**. So the paid run needs no sample: all 200 cases fit the $2.50 limit.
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
| Accuracy, sensitivity, specificity, overall and per tag | not measured: needs the paid run | not measured: needs the paid run |

## What the numbers mean (plain words, 5 lines max)

1. The rule screen saves 18% of model calls (164 against 200 per 100 cases) and 33% of input tokens. Option (b) also sends the rules and fields with every call.
2. In money this is small at Haiku prices: about 20 cents for 200 cases either way, at worst.
3. The 36 rule cases are labeled Negative by construction, with the same rules option (a) runs. So option (a) is right on them by definition, and option (b) has to get them right from its prompt.
4. Which option is more accurate is not known until the paid run.

## Recommendation and why

Keep **(a)** as the provisional default, as ADR-020 and the paper have it.
- It makes fewer calls.
- It explains each excluded case by a named rule, not by a model's reading.
- It can't miss a rule because of a long or confusing note.

The cost saving alone is too small to decide on. The decision should wait for the paid run's sensitivity and specificity per tag, above all on `rule_beats_sick` (18 cases), `clean` and the trap tags.

## What would change this decision

- The paid run shows (b) as good as (a) on the rule tags and clearly better elsewhere. That would mean the rules' four fields carry no information the model lacks, and one path is simpler to run.
- A rule turns out wrong for a whole group, for example planned-ICU cases the hospitalists do want to see. A model rule could bend where code can't. (R4 is SCIA's own addition, not the paper's.)
- A much more expensive model is chosen in B2, which makes the saved calls matter in dollars.

## Cost to undo if we pick wrong

Low.
- **From (a) to (b):** remove the short `rule_screen` function in `scia/triage/rules.py` and its one branch in the workflow, and add the rules and fields to the triage prompt. That is a prompt change, so the triage evals must be rerun.
- **From (b) to (a):** the reverse.

Cases already closed keep their route in `triage_cases`, so earlier runs stay readable either way.
