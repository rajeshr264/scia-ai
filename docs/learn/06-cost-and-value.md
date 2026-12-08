# Cost and value

Two halves: what SCIA measured it costs, and what it might be worth. Every number links to where it comes from. Numbers SCIA did not measure or find in a source are marked **Assumption** and listed at the end.

## Cost: what was measured

Prices: SCIA uses Claude Haiku through LiteLLM, and costs use LiteLLM's bundled price list, $0.10 per million input **tokens** and $0.50 per million output tokens ([B3 report](../devlog/b3-runs/b3-fake-2/report.md)). A token is a piece of a word; models are priced per token.

| What | Cost | Source |
|---|---|---|
| One chat question (typical), real model | $0.0016 for 5 questions, so about $0.0003 each | [E6 timing devlog](../devlog/2026-12-05-container-e6-timing.md), 2026-12-05 |
| One triage case, rule screen then model, worst case (every reply at the 1,024-token maximum) | $0.000876 | [B3 report b3-fake-2](../devlog/b3-runs/b3-fake-2/report.md) |
| One triage case, model for every case, worst case | $0.001078 | same |
| One triage case, rule screen then model, real model | about $0.00019 (3 runs: $0.000190 to $0.000194) | [B3 memo, paid runs](../decisions/memos/b3-rules-before-models.md) |
| One triage case, model for every case, real model | about $0.00030 (3 runs: $0.000299 to $0.000308) | same |
| 200 triage cases, rule screen then model, worst case | $0.175235 | same |
| A crash that repeats one model call (drill 2) | $0.000011 extra | [Simulation run m3m](../devlog/sim-runs/m3m/report.md) |
| A full eval run: access suite, 170 trials, real model | $0.045 | [Results](../results.md) |

The triage numbers come from a **fake model** (a stand-in that returns canned answers and costs nothing), with tokens counted locally and priced at list price. They are a ceiling, not a bill. The paid runs on 2026-12-08 measured the real cost at about a quarter of that ceiling.

Per model: SCIA uses one model, Haiku, for every step (decision D5), so there is one row per step, not per model. Choosing between models (bake-off B2) is deferred ([How decisions were made](07-how-decisions-were-made.md#b2-model-choice-not-run)).

**Not measured:** the cost of the servers. Everything ran on one laptop.

## Value: what the sources report

From Stanford's two papers. SCIA did not measure value; it has no real users.

| Source | What it reports |
|---|---|
| SCM triage paper ([arXiv 2603.17234](https://arxiv.org/abs/2603.17234)) | 6,193 cases triaged; in deployment, sensitivity 0.94 and specificity 0.74; clinician feedback on only 17% of cases. Time saved, cost and downtime are not reported. |
| ChatEHR adoption paper ([arXiv 2602.00074](https://arxiv.org/abs/2602.00074)) | Surgical co-management automation: about 1 hour a day saved. All seven automations together: an estimated $6M in savings in the first year; the paper does not show how the per-automation figures add up to it, and calls the time savings "soft". |

**Sensitivity** is the share of cases that truly need a hospitalist that the tool flags. **Specificity** is the share of cases that don't need one that it correctly leaves alone. The PRD quotes both papers in more detail ([PRD](../PRD.md)).

## Worked example: a hospital with about 40 cases a day

| Line | Value | Basis |
|---|---|---|
| Cases a day | 40 | Assumption A1 |
| Model cost per case | $0.000876 at most | Measured ceiling, above |
| Model cost a day | 40 × $0.000876 = $0.035 | Arithmetic |
| Model cost a year | $0.035 × 365 = $12.79 | Arithmetic (A2: cases every day) |
| Hospitalist time saved a day | about 1 hour | Stanford's reported figure for its SCM automation, applied here: Assumption A3 |
| Value of that hour | $150 | Assumption A4 |
| Working days a year | 250 | Assumption A5 |
| Value a year | 1 × $150 × 250 = $37,500 | Arithmetic on A3 to A5 |

**What it shows:** the model bill is tiny next to clinician time. The real costs are elsewhere: running the servers, the people who operate them, and clinical review of the tool. None of those were measured.

## Assumptions

- **A1.** About 40 elective surgery cases a day, as the plan sets for this example.
- **A2.** Cases every day of the year (a high count for cost, on purpose).
- **A3.** Stanford's "about 1 hour a day saved" holds at 40 cases a day. The paper does not give the case volume behind that hour.
- **A4.** $150 per hour for a hospitalist's time, salary and overhead. Not from a source; replace with the hospital's own figure.
- **A5.** 250 working days a year.
