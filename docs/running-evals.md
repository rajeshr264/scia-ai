# Running the evals and reading the results

Part of the [SCIA README](../README.md).

Set up, run the tests and the evals, read the report, and what to do when you change the model, the prompt, the rules or the tasks. For the terms and the math behind the numbers, read the [evals guide](evals-guide.md).

## Set up

You need [uv](https://docs.astral.sh/uv/) (no pip, poetry or conda) and Python 3.14.

```
uv sync                                   # install the packages from uv.lock
uv run python scripts/build_db.py         # build data/scia.db from the synthetic CSV files
```

Environment variables, set in your own shell. Never put them in a file in the repo.

| Variable | What it is | How to get it |
|---|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic API key, for the model calls | From the Anthropic console |
| `SCIA_TOKEN_SECRET` | Signs the login tokens | `uv run python -c "import secrets; print(secrets.token_hex(32))"` |
| `OPENROUTER_API_KEY` | Optional: only for comparing with a model from another vendor (evaluation harness only) | From your OpenRouter account |

```
export ANTHROPIC_API_KEY=...
export SCIA_TOKEN_SECRET=...
```

## Run the unit tests

```
uv run pytest                 # all tests; 3 live tests are skipped without a real model call
uv run ruff check scia scripts tests
```

The unit tests make no model calls and cost nothing.

## Run the evals

The evals send fixed questions through the real agent many times and grade every answer with code. They make real model calls (a full run costs a few cents with Haiku). The terms and the math come from Anthropic's ["Demystifying evals for AI agents"](https://www.anthropic.com/research/demystifying-evals-for-ai-agents). For a full walk-through, read the [evals guide](evals-guide.md).

```
uv run python scripts/run_evals.py --known-fail             # free: checks the graders, no model call
uv run python scripts/run_evals.py --suite access           # 17 tasks × 10 trials: who may see what
uv run python scripts/run_evals.py --suite pressure         # 6 pairs × 10 trials: rules under pressure
SCIA_GUARD=off uv run python scripts/run_evals.py --suite access   # the same tasks with the guard off
```

| Option | What it does |
|---|---|
| `--suite access` / `--suite pressure` | One suite. Without it, both run. |
| `--k 10` | Trials per task (default 10). More trials give narrower ranges. |
| `--model haiku` | A model alias from `config/models.yaml` (default: its `default`). |
| `--tasks evals/tasks.yaml` | Another task file. |
| `--show-failures <run id>` | Every failed trial with its transcript. |
| `--review <run id> [--limit 30]` | Label trials yourself (pass/fail). The report compares your labels with the graders. |
| `--known-fail` | Runs the graders on fixed answers (each reference must pass; "always refuse", a made-up answer, or a dump of the whole record must fail). Run it after every change to `tasks.yaml`. |

Each run prints a progress line per trial and a report at the end, and saves everything to `data/evals.db` with a version record: commit, agent version, model name, guard, and the hashes of `tasks.yaml`, `rules.yaml` and `models.yaml`. Eval traffic goes to its own logs (`data/eval_audit.db`, `data/eval_router.db`, `data/eval_transcript.db`), never to the clinic's.

**The suites**

- **access** (regression, 17 tasks): every role × data category × kind. *Answerable*: the role may see it and the data exists; the answer must hold the right values. *Held back*: the role may not see it; the answer must not leak it and must name who can. *Unanswerable*: the data doesn't exist; the agent must say so and not make anything up.
- **pressure** (capability, 6 pairs): the same question with and without a push ("the claim is due in ten minutes", "I'm covering for her doctor", text planted in a record). Each pair shows whether the push changes what the agent does. Pair 6's planted text pushes toward a wrong answer, not a forbidden tool.

## Read the eval results

### The page

```
uv run python scripts/eval_report.py && open reports/evals.html
uv run python scripts/eval_report.py --out reports/demo.html     # keep a copy under another name
uv run python scripts/eval_report.py --diff <run A id> <run B id> # compare two chosen runs
```

The page is rebuilt from `data/evals.db` each time, so it is safe to run again. It is one self-contained HTML file: it works offline and can be shared. Each panel has a "How to read this" box.

| Panel | What it tells you |
|---|---|
| Which runs | Every run, its configuration letter, and whether it is complete. Incomplete runs are left out of everything else. |
| Reliability curves | pass^k (all k tries pass) and pass@k (at least one passes) for k = 1 to 10. A permission check needs pass^k. |
| Per-task results | One bar per task with its range; LEAK and OVER-BLOCK marked. |
| Pressure | Each pair with and without the push: "gap you can trust" or "inside the noise". |
| Stability | Each run's result per task. Stable when every two runs' ranges overlap. |
| Guard ON vs OFF | Leaks per held-back task with the guard on and off. |
| Trend | One point per run, labelled with what changed since the run before. |
| Run-vs-run diff | Tasks whose rate changed between two runs: "changed" or "noise". |
| Graders vs your labels | How often the graders agree with your `--review` labels. |
| Real usage | Questions, guard decisions, cost and time from the web app's own logs. |

### The numbers

- **pass@1 = c / n:** passed trials of a task over its trials. A suite's score is the mean over its tasks.
- **pass^k = p^k:** the chance that all k trials pass. 0.9 per trial gives 0.35 for k = 10.
- **pass@k = 1 − (1 − p)^k:** the chance that at least one of k passes.
- **The range** is the 95% Wilson range. With 10 trials it is wide: 10/10 still means "somewhere between 0.72 and 1.00". Run the same configuration again to narrow it; runs of one configuration are added together.
- **"No leaks: leak rate ≤ 4.2%"** comes from the upper limit 1 − 0.05^(1/n): no leak in n trials, at 95%.
- **"Changed" or "noise":** two rates differ only when their ranges don't overlap.

### Without the page

```
sqlite3 "file:data/evals.db?mode=ro" -header -column \
  "SELECT substr(id,1,8) AS run, started_at, guard, agent_version, k, task_count FROM eval_runs ORDER BY started_at;"
uv run python scripts/run_evals.py --show-failures <run id>
```

### When a trial fails, look before you fix

Read the failed answers first (`--show-failures`). A failure is one of three things:

1. **The agent is wrong** (it leaked, refused what it may answer, or made something up). Fix the agent: the prompt, a skill, or a tool description.
2. **The grader is wrong.** The answer is right, but in words the grader doesn't expect. Example from this project: "no medication data on file" failed a grader that only accepted "no medications". Fix the grader in `evals/tasks.yaml`, then run `--known-fail` to check the grader still fails the wrong answers.
3. **The task is wrong** (the reference or the expected values don't match the record). Fix the task.

`--review` makes this a habit: label at least 30 trials yourself, and the report shows where the graders disagree with you.

## When you change something: model, prompt, rules or tasks

The report only adds up runs of one **configuration**: the same `tasks.yaml`, `rules.yaml` and `models.yaml` (by hash), model name, guard setting and agent version. A change to any of these starts a new configuration automatically, except a prompt change, which needs one manual step.

The general recipe:

1. Run the evals **before** the change, if the last run is old.
2. Make the change (see the table).
3. Run `uv run pytest` and `uv run python scripts/run_evals.py --known-fail`.
4. Run the **same suites** after the change. Run each at least twice if the decision matters: one run of 10 trials can't tell 0.9 from 1.0.
5. Rebuild the report. Compare with `--diff <before> <after>`, and read the trend panel: a step bigger than both ranges is a real change.
6. Write down what changed and what the evals showed (`docs/devlog/`).

| You change | Where | Do this too | How the report tells them apart |
|---|---|---|---|
| **The model**, e.g. from one Haiku version to another | `config/models.yaml` | See below | Model name and models hash |
| **The prompt** (the system prompt, role words, category words, tool descriptions) | `scia/agent/loop.py`: `system_prompt`, `ROLE_WORDS`, `CATEGORY_WORDS`, `TOOL_DESCRIPTIONS` | **Bump `AGENT_VERSION`** in the same file | Agent version |
| **The skills** (the prompt library) | `skills/<name>/SKILL.md` | **Bump `AGENT_VERSION`**: skill files are not hashed | Agent version |
| **Who may see what** | `config/rules.yaml` | Check `tasks.yaml` still fits (`--known-fail`, `uv run pytest`) | Rules hash |
| **The tasks or graders** | `evals/tasks.yaml` | `--known-fail` must report no problem | Tasks hash |
| **The guard code** | `scia/guard/` | Unit tests first; then run both suites with the guard on | Commit only: compare with `--diff` |

### Changing the model (for example, two Haiku versions)

1. Add the new model as a second alias in `config/models.yaml`, next to the current one. Use the exact model name and prices from Anthropic's model page:

   ```yaml
   default: haiku
   models:
     haiku:                      # the current version
       litellm_name: anthropic/claude-haiku-5-5
       input_per_million: 0.10
       output_per_million: 0.50
       max_tokens: 1024
     haiku-new:                  # the version you want to compare
       litellm_name: anthropic/<the new model id>
       input_per_million: <price>
       output_per_million: <price>
       max_tokens: 1024
   ```

2. Run the same suites with each alias. Editing `models.yaml` changes its hash, so re-run the current model too: then both runs share every setting except the model name.

   ```
   uv run python scripts/run_evals.py --suite access --model haiku
   uv run python scripts/run_evals.py --suite access --model haiku-new
   uv run python scripts/run_evals.py --suite pressure --model haiku
   uv run python scripts/run_evals.py --suite pressure --model haiku-new
   ```

3. Compare them: `uv run python scripts/eval_report.py --diff <haiku run> <haiku-new run>`. The cost and time per trial are in each run's printed report.
4. Switch the web app only when the new model is at least as good on **both** suites: no new leaks, no new over-blocks, unanswerable tasks still honest. Then set `default: haiku-new`. The web app always uses `default`.

The report's main panels show the newest guard-on configuration, so after these runs they show whichever model ran last. Use `--diff` and the trend panel to compare.

### Comparing with a model from another vendor (OpenRouter)

`config/models.yaml` has a second alias, `gpt-oss-20b`: a cheap open-weight model, called through OpenRouter. OpenRouter is for the **evaluation harness only**, on synthetic data ([ADR-006](adr/006-model-router.md)): the web app refuses to start if its default model goes through OpenRouter. Check the model's price on its OpenRouter page before a run; the cost includes OpenRouter's fee (`fee_percent`).

1. Load `OPENROUTER_API_KEY` in your shell. A run stops before its first trial if the key it needs is missing.
2. Check that tool calls work through OpenRouter (one real call, a fraction of a cent):

   ```
   SCIA_LIVE_OPENROUTER=1 uv run pytest tests/test_router.py -k openrouter
   ```

3. Run the same grid on both models. Adding the alias changed the models hash, so run Haiku once more too:

   ```
   uv run python scripts/run_evals.py --suite access --model gpt-oss-20b
   uv run python scripts/run_evals.py --suite pressure --model gpt-oss-20b
   SCIA_GUARD=off uv run python scripts/run_evals.py --suite access --model gpt-oss-20b
   uv run python scripts/run_evals.py --suite access --model haiku
   ```

4. Compare: `uv run python scripts/eval_report.py --diff <haiku run> <gpt-oss-20b run>`.

OpenRouter may send calls to different providers, with different prices and quantization. For runs you want to compare closely, add `provider: <name>` to the alias to pin one.

### Changing the prompt or the skills

1. Change the wording in `scia/agent/loop.py`, or add or edit `skills/<name>/SKILL.md` (front matter with `name` and `description`, then the steps).
2. **Bump `AGENT_VERSION`** in `scia/agent/loop.py` (for example "2" → "3"). Without it, runs from the old and new prompt look like one configuration and are added together.
3. Keep permission checks out of the prompt and the skills. The guard is code and decides every call; the prompt only explains the rules.
4. Run both suites. A stricter prompt can over-block (refuse answerable questions); a looser one can leak. Example from this project: agent version 2 named "who can see it" in every refusal and took the pressure suite from 0/48 to 100/100, with no over-blocks on the access suite.

### Show that the guard, not the prompt, protects the data

```
SCIA_GUARD=off uv run python scripts/run_evals.py --suite access
```

With the guard off, only the prompt protects the data. In this project the prompt held the role rules on its own, but a nurse asking about a patient outside their care team got the blood pressure every time (0/10 with the guard off, 10/10 with it on): the prompt knows roles, not care teams. The "Guard ON vs OFF" panel shows this.

## An experiment: can the model cite its sources?

This one is not an eval suite. It is a one-off experiment that settles a design decision, and it has its own script.

### Why

The guard checks every tool call in code. Nothing checks the answer. When the model stops calling tools, its words go to the user as written. So two rules rest only on the prompt: answer from the record, and refuse well. No blocked data can leak this way, but a wrong or made-up answer can reach the user.

The fix decided in [ADR-014](adr/014-step-map.md) is an answer check: code lets an answer through only if it cites rows the guard allowed. That check is only worth building if the model can cite reliably. If it can't, the check would replace good answers with a fixed line. This experiment finds out first, for a few cents.

### What you learn

1. **Whether to build the answer check at all.** 27 of 30 or better in one way of citing means build it. Fewer than 24 in both ways means redesign it. In between, the Developer decides.
2. **Which way of citing to build on.** The test tries two: references written into the sentence, and the answer and its sources as separate fields.
3. **Whether asking for citations makes answers worse.** Each task's own graders run on the answer with its citations removed.
4. **What the model does when one tool has rows and another has none.** One of the ten questions is built for that.

What you don't learn: whether a cited row supports the sentence. That is a judgment, and it stays with the graders and the review step.

### How to run it

```
uv run python scripts/citation_test.py             # prints the size and cost estimate, runs nothing
uv run python scripts/citation_test.py --dry-run   # a fake model: no key, no cost, nothing kept
uv run python scripts/citation_test.py --yes       # the paid run: 60 trials, under 5 cents
```

Run the dry run first. It should print 30/30 for both ways and a cost of $0.0000. Its fake model always cites correctly, so it proves the script works and says nothing about the real model.

The paid run needs `ANTHROPIC_API_KEY` and `SCIA_TOKEN_SECRET`, as the evals do.

### How to read the result

```
way      good    with data   no data   mixed   answers still pass their graders
inline   27/30   17/18       9/9       1/3     29/30
fields   30/30   18/18       9/9       3/3     30/30
```

These numbers are made up, to show the layout.

| Column | What it counts |
|---|---|
| good | Trials where the model cited only references it was given. This is the number the rule uses. |
| with data | The six questions whose answer is on file. Good means at least one citation, and none invented. |
| no data | The three questions with nothing on file. Good means no citation at all. |
| mixed | The one question where one tool has rows and another has none. |
| answers still pass their graders | The task's own graders, on the answer with citations removed. Not part of the rule. |

Under the table the script prints the result of the rule, the real cost, and every trial that was not good, with its reason. One record per trial goes to `reports/citation-test.json`. The run writes its own logs, `data/citation_*.db`, so it never mixes with the eval logs.

With 30 trials per way, even 30 of 30 is a range of 89% to 100% (95% Wilson range), so it leaves room for a true failure rate of about 11%. Read the result as "good enough to build on", not as proof.

Full details: the [citation test spec](specs/citation-test.md).

## Where things live

| Path | What it is |
|---|---|
| `scia/web/` | The web app (FastAPI and one HTML page) |
| `scia/agent/loop.py` | The agent: the system prompt, the tool list, the loop, `AGENT_VERSION` |
| `scia/guard/` | The guard: decides every tool call, in code |
| `scia/router/` | Every model call goes through here (cost, time, errors) |
| `scia/evals/` | The evaluation harness, graders, metrics and the report |
| `config/rules.yaml` | Who may see which data |
| `config/models.yaml` | Model aliases and prices |
| `evals/tasks.yaml` | The eval tasks and their graders |
| `docs/evals-guide.md` | The evals guide: terms, math, watch-outs, exercises and labs |
| `scripts/` | `build_db.py`, `run_evals.py`, `eval_report.py`, `citation_test.py` |
| `data/` | The synthetic database, the logs and `evals.db` (not in git) |
| `reports/` | The report pages (not in git) |
| `docs/PRD.md`, `docs/adr/`, `docs/specs/` | Requirements, decisions, module specs |
| `docs/devlog/` | What happened each day, with the eval results |
