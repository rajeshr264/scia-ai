# Upkeep: keeping a public demo honest

SCIA is a snapshot of how to build and measure an AI agent on sensitive data, as understood in late 2026. AI practice moves fast, so parts of it will age. This page is the Developer's checklist for keeping the repo true, and for saying so plainly when it is not.

## What ages, and how fast

| Part | How it ages | Sign |
|---|---|---|
| Model names and prices in [config/models.yaml](../config/models.yaml) | Fast. Vendors retire models and change prices. | Step 4 or 5 of the README fails with a "model not found" error. |
| The numbers in [results.md](results.md) | They stay true for the model and date they name. They say little about a newer model. | A rerun gives clearly different counts. |
| Packages in `uv.lock` | Slowly. The lock file keeps the demo running as it ran. | The weekly check fails, or GitHub raises a security alert. |
| Advice in [lessons.md](lessons.md) and the [evals guide](evals-guide.md) | Slowly, then all at once. | A source it cites has been replaced. |
| The design: a guard in code, an audit log, repeated evals | Slowest. This is the part meant to last. | |

## Rules for every change

1. **`main` always runs.** The free checks pass before anything merges: `uv run pytest` and `uv run python scripts/run_evals.py --known-fail`.
2. **A number is never edited by hand.** A changed number comes from a new run, and the doc names the model and the date.
3. **A change of model, prompt, rules or tasks means a rerun.** Follow [When you change something](running-evals.md#when-you-change-something-model-prompt-rules-or-tasks).
4. **Screenshots match the code.** If the page or the answers change, retake them or say they are from an older version.
5. **Update the "Last checked" line** in the README's Status section whenever the full steps have been run again from a clean copy.
6. **Synthetic data only.** No real names, no real records, no keys, no session transcripts.

## Snapshots

Before a change that moves the results, tag the old state: `git tag -a v0.1 -m "..."`, then push the tag. Anyone who learned from the older version can still find it, and a link to a tag never goes stale.

## Twice a year

- Run README steps 1 to 5 from a fresh clone.
- Check that each model in `config/models.yaml` still exists, and its price.
- Read GitHub's security alerts for this repo.
- Reread the Status section. Is it still true?

## When it is no longer worth updating

Say so. Put a line at the top of the README such as "Frozen in <month, year>. Kept for reference. The method still holds; the models and numbers are old." Then archive the repo in GitHub's settings, which makes it read-only. An honest old snapshot is worth more than a demo that claims to be current and is not.
