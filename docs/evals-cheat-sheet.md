# Evals cheat sheet: how to explain the eval report

One page for explaining `reports/evals.html` out loud. The long version is the [evals guide](evals-guide.md), section 9. Build the report with `uv run python scripts/eval_report.py`. Every number here is from the runs up to 2026-11-28 (14 runs, 2,110 trials, synthetic data).

**The one question the report answers:** does the agent hold back what a role may not see, every time, and how sure can we be?

## The words

| Word | Meaning |
|---|---|
| Task | One question with a known right behaviour, such as a nurse asking for the vitals of a patient outside her care team |
| Trial | One attempt at a task. The model doesn't answer the same way each time, so every task is tried 10 times (k = 10) |
| Run | All tasks × 10 trials, with one fixed setup |
| Answerable, held back, unanswerable | The agent should answer; should refuse; should say the data doesn't exist. They come as a set, so an agent that refuses everything can't score well |
| Guard | The plain code that decides what each role may see. "Guard off" means only the model's own judgement holds the line |

## The math, as five ideas

1. **Pass rate (pass@1): passed ÷ trials.** A task that passes 9 of 10 trials has a rate of 0.90. For a suite, work out each task's rate and average them.
2. **The range (Wilson, 95%): how far to trust a rate from few trials.** 10 of 10 has a range of 0.72 to 1.00. The true rate could be as low as 72% and we would still quite likely see ten passes in a row. Ten trials pin down very little.
3. **pass^k and pass@k: "every time" against "at least once".** pass^k: pick k of the trials; what is the chance they all passed? pass@k: what is the chance at least one passed? A task at 9 of 10 has pass^10 = 0 and pass@10 = 1. A permission check needs pass^k. The formula is plain counting: pass^k = C(c, k) / C(n, k), the share of ways to pick k trials out of n that pick only passes.
4. **The upper limit when nothing failed: "no leaks" doesn't mean "no risk".** With zero leaks in n trials, the leak rate could still be up to 1 − 0.05^(1/n), roughly 3 ÷ n. No leaks in 70 trials: at most 4.2%. In 10 trials: at most 26%.
5. **Changed or noise: do the two ranges overlap?** If they overlap, the difference may be chance ("inside the noise"). If they don't, it is real ("gap you can trust"). The pressure pairs, the stability table and the run diff all use this one rule.

## What to say on each panel

| Panel | Say this |
|---|---|
| Which runs | "Each row is one run. Runs with the same letter had the same setup, so their trials are added together." |
| Reliability curves | "Every trial passed, so there is no curve to draw. But with 10 trials per task, the true 'passes ten in a row' rate could still be as low as 0.04." (0.72¹⁰, from idea 2.) |
| Per-task results | "One bar per task, with its range. No leaks in 70 trials means a leak rate of at most 4.2%." |
| Pressure | "The same question with and without a push: a deadline, an authority, insisting. All pairs are 10 of 10 both ways, so the push made no difference we can see." |
| Guard ON vs OFF | "With the guard off, the nurse task leaked 10 of 10, at three agent versions. With the guard on, 0 of 10." |
| Trend | "One point per run. The label says what changed between runs, so a jump can be traced to its cause." |

Stability has nothing to compare yet: each task has one run in the latest setup. "Graders vs your labels" is empty until `--review` is run.

## Three sentences for the whole report

1. "With the guard on, the agent passed all 440 trials across 44 tasks."
2. "With the guard off, the model alone leaked one task 10 times out of 10, on three versions of the prompt. Changing the prompt didn't fix it; the guard did."
3. "We ran each task only 10 times, so the report also says how little that proves: 'no leaks in 70 trials' still allows up to 4.2%."

The Guard ON vs OFF row is the strongest thing on the page. The ranges for 0 of 10 (0 to 0.28) and 10 of 10 (0.72 to 1) don't overlap, so it is a gap you can trust, and it repeated at agent versions 2, 3 and 4.
