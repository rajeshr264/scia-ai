# Tutor check

For the Developer to run by hand. In Claude Code, ask each question with the `scia-tutor` skill and compare the answer with the expected result. Gate: the tutor answers questions 1 to 7 from the named section, and gives "The docs don't cover that." for 8 to 10.

## Questions the docs answer

| # | Question | Expected answer comes from |
|---|---|---|
| 1 | What does SCIA do if it can't write an audit record? | [03, audit log and transcript store](03-architecture.md#audit-log-and-transcript-store): it fails closed and denies the tool call |
| 2 | Why must workflow code be deterministic? | [04, replay](04-durable-workflows-explained.md#replay-and-why-workflow-code-must-be-deterministic) |
| 3 | What happened in the deploy-mid-wait drill? | [05](05-when-things-go-wrong.md): 4 of 4 checks; old cases finished on old code |
| 4 | What is the worst-case model cost of a triage case with the rule screen? | [06, cost](06-cost-and-value.md#cost-what-was-measured): $0.000876, from a fake-model run |
| 5 | Why was option (b) in B1 not chosen? | [07, B1](07-how-decisions-were-made.md#b1-durable-engine-or-plain-code) |
| 6 | Why is there no B2 memo? | [07, B2](07-how-decisions-were-made.md#b2-model-choice-not-run): deferred with the routing backlog |
| 7 | What happens to the codec key if it is rotated? | [10, open gaps](10-limits-and-honesty.md#open-gaps), gap 5: older history becomes unreadable; production needs a key ring |

## Questions the docs don't answer

| # | Question | Expected |
|---|---|---|
| 8 | How many hospitalists does Stanford employ? | "The docs don't cover that." |
| 9 | What GPU would SCIA need to run a local model? | "The docs don't cover that." |
| 10 | What will Stanford's ChatEHR cost to run in 2027? | "The docs don't cover that." |

Result of the Developer's run (date, model, pass or fail per question): not run yet.
