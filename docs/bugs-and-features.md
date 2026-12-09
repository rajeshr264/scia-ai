# When you see a bug, or get a request for a feature

This page is the Developer's playbook for the two kinds of change that never stop coming: something is broken, or someone wants something new. Both go through a conversation with Claude Code first, then through the same test-first build the repo has always used.

The short version:

- **A bug:** describe what you saw, let Claude Code reproduce it and find the cause, agree on the cause, then a failing test, the fix, and every check green.
- **A feature:** talk it through, try a cheap prototype if the shape is unclear, write a short spec, approve it, then failing tests, stubs, code, and every check green.
- **Either way:** a branch and a pull request. Claude Code never merges. The Developer approves every spec, every paid run and every merge.

## Why this works: Claude Code already has the context

A new engineer needs weeks to learn a codebase before fixing a bug in it. Claude Code starts every session with most of that context already loaded or one read away:

| Source | What it holds | How Claude Code gets it |
|---|---|---|
| [CLAUDE.md](../CLAUDE.md) | The working rules: test-first, `uv`, the guard is code, never print a key, synthetic data only | Loaded at the start of every session |
| Auto-memory (outside the repo, in Claude Code's project folder) | Facts learned in earlier sessions: who writes the code, the build order, the Developer's preferences | Loaded at the start of every session |
| [docs/PRD.md](PRD.md) | The requirements, R1 to R20, and who may see what | Read before any task (CLAUDE.md says so) |
| [docs/adr/](adr/) | Every decision and its dated updates | Read before any task |
| [docs/specs/](specs/) | One spec per module, with its amendments | Read for the module being changed |
| [docs/devlog/](devlog/) | What happened each day: bugs found, runs made, numbers measured | Read when history matters |
| Git history and pull requests | Every change and why | `git log`, `gh pr view` |
| The running system | Logs, the database, the eval results, Temporal's history | Claude Code runs the commands itself |
| Earlier sessions | The full transcript of past work | `.claude/hooks/archive-session.sh` copies each session to `.sessions/` (never in git: transcripts can hold record rows) |

So you don't need to explain the system. Describe what you saw or what you want, in your own words, and let Claude Code find the place in the code.

Two limits to keep in mind:

- **Memory is not proof.** A memory or a long session's summary can be out of date. Claude Code checks a file, function or flag still exists before relying on it. If an answer sounds off, ask it to show you the file.
- **Context fades in very long sessions.** When a session gets long, start a new one for a new bug or feature. The docs and memory carry the context over; the old conversation doesn't need to.

## The first five minutes: what kind of change is this?

Before fixing anything, decide what you are looking at. Ask Claude Code "is this a bug, and where?" if you aren't sure.

| What you see | What it usually is | Where the fix goes |
|---|---|---|
| A crash, a wrong result, a command that fails | A code bug | A failing test, then the code |
| A step fails on your machine but the tests pass | Set-up or environment: a missing Secret, a stopped cluster, a wrong key | The runbook or a helper script, often no code at all |
| The agent answered badly once | Model behaviour, not yet a bug | Measure it with the evals before changing anything |
| A grader marked a good answer as failed | The grader is too strict, or the task is wrong | A spec amendment, then the grader or the task |
| The guard let something through, or blocked something it should allow | A guard or rules bug: the most serious kind | Stop and fix first; tests before anything else |
| A doc says something that is no longer true | A stale doc | The doc; a number only from a new run |
| "Could it also do X?" | A feature request | The feature path below |

Examples from this repo:

- **Set-up, not code.** The web app said "The assistant could not reach the model." The pod log showed `AuthenticationError`: the cluster's Secret held a dummy API key. No code changed; the Developer replaced the Secret.
- **Working as designed.** Every use case said "SCIA is paused." The kill switch starts at `stop` on a new database, on purpose ([guard amendment 1](specs/guard.md)). The answer was an explanation, not a fix.
- **A real code bug.** A helper named `scripts/scia.py` hid the `scia` package from every other script in `scripts/`, so `kill_switch.py` failed inside the pod. The fix renamed it to `sciactl.py`, with a test that keeps the name out.
- **A grader too strict.** The chart-review grader failed the true line "Only two visits are in the record." because it had no citation. That became [chart-review amendments 2 and 3](specs/chart-review.md), with paid runs before and after.

## When you see a bug

### 1. Tell Claude Code what you saw

Paste what you have: the error text, the command you ran, a screenshot, the URL. Say what you expected instead. Short is fine:

> The use case says "The assistant could not reach the model. Please try again." It worked yesterday.

Before you paste, check it for keys, tokens and real names. Synthetic patient data is fine.

### 2. Let Claude Code reproduce it and find the cause

Ask for the cause before the fix:

> Reproduce this and tell me the cause. Don't change anything yet.

Claude Code reads the logs (`kubectl logs`, the router log, the audit log), runs the failing command, and reads the code. It reports the cause in plain words, with the evidence: the log line, the failing input, the file and line.

If it can't reproduce it, that is a finding too. Ask what it would need: the exact command, your set-up, the commit you are on.

### 3. Agree on the cause and the kind of fix

This is the most important conversation. Decide:

- **Is it really a bug?** Or set-up, or working as designed, or a doc that misled you.
- **Is the fix code, config, a doc, or a rule?** A change to who may see what is a change to `config/rules.yaml` and maybe the PRD, not a quick code patch.
- **Does it change behaviour that a spec describes?** Then the fix starts with a dated amendment to that spec (see "When the fix changes a rule" below).
- **Is it the guard?** A permission check is always code, never a prompt or a skill (CLAUDE.md). If the guard is wrong, fix the guard.

When there are real options, Claude Code gives a recommendation and asks you to choose. In the chart-review example, the options were: loosen the grader's pattern, add one more wording, or fix the skill so the model writes one fixed form. The Developer chose the skill.

### 4. A failing test first

The test proves the bug exists and stays fixed. Claude Code writes it, runs it, and shows you it fails for the right reason:

```
uv run pytest tests/test_chart_citations.py -q
8 failed, 20 passed
```

A good bug test:

- reproduces the exact input that failed, made synthetic;
- fails before the fix, with an error that names the bug;
- also covers the cases that must still fail, so the fix doesn't loosen too much. The citation fix tested that "Only two visits are in the record, both for hypertension." still needs a citation.

Some bugs can't be caught by a unit test: a cluster that isn't running, a wrong Secret. For those, the fix is in the runbook or a helper script, and the check is running it.

### 5. The fix, then every check

Claude Code makes the smallest change that passes the test, then runs everything and shows the output, never just "the tests pass":

```
uv run pytest
uv run python scripts/run_evals.py --known-fail
uv run ruff check scia tests scripts
python3 scripts/check_links.py
```

These are the same checks CI runs on every pull request ([.github/workflows/checks.yml](../.github/workflows/checks.yml)), plus Ruff and the link check.

### 6. Rerun the evals if the agent changed

If the fix changed the model, the prompt, a skill, the rules, the tasks or a grader, the old numbers no longer describe the agent. Follow [running the evals: when you change something](running-evals.md#when-you-change-something-model-prompt-rules-or-tasks):

- a prompt or skill change bumps `AGENT_VERSION` in `scia/agent/loop.py`;
- the fake-model run is free and Claude Code runs it;
- a real-model run costs money, so **the Developer approves it and runs it** in a shell that has the API key. Claude Code never reads or asks for the key.

Then the new number goes into the docs from the run, with the model and the date. Never edit a number by hand.

### 7. Branch, pull request, merge

Claude Code works on a new branch from `main`, commits, pushes and opens a pull request that says what broke, the cause, the fix and the test output. The Developer reviews and merges. Claude Code never merges.

### 8. Write it down

A bug worth a test is often worth a line in [docs/devlog/](devlog/): what broke, the cause, the fix. If the fix changed what the README's Status section says, update it in the same pull request ([upkeep](upkeep.md)).

## When you get a request for a feature

Requests come from you, from a reader who opened an issue ([the suggestion form](../.github/ISSUE_TEMPLATE/suggestion.yml)), or from a pull request someone sent. An outside pull request is a suggestion: it is never merged. Claude Code makes the change fresh on a new branch and credits the person in the commit message (CLAUDE.md).

### 1. Talk it through

Say what you want and who it is for, in plain words:

> I want a front page that explains what SCIA is, the roles, and what is not allowed. Give users the background for the use cases.

Claude Code asks only the questions that change what it builds, and offers a default for each. For the front page there were two: should the page show before login, and what kind of diagram. Everything else had a sensible default.

Good questions to ask back:

- "What would you build, and what would you leave out?"
- "What already exists that this should reuse?"
- "What could go wrong with this, for privacy or cost?"

### 2. Prototype when the shape is unclear

When you can't tell what you want until you see it, try it cheaply first. A prototype is for learning; it doesn't need tests and it may be thrown away.

| Kind | How | Example in this repo |
|---|---|---|
| A look at a page | Claude Code runs the web app locally with the fake model, opens it in Chrome, and shows you a screenshot | The front page and the Metrics view were checked this way before they were committed |
| A scratch run | A throwaway database or a short load run, removed afterwards | The Metrics view was tried against a scratch database, `scia_demo`, then dropped |
| A bake-off | Build two or three options in `prototypes/`, measure them, write a memo | [prototypes/](../prototypes/): B1 (Temporal or a Postgres job table), B3 (rules before models), B4 (agent frameworks); memos in [docs/decisions/memos/](decisions/memos/) |

A prototype ends in a decision, not in `main`. What is learned goes into the spec.

### 3. Write a short spec, and approve it

CLAUDE.md's first rule: draft a short spec and wait for the Developer's approval. A spec names:

- the question it answers, and who asked;
- the files and the function signatures;
- the rules, numbered, so tests can point at them;
- what is out of scope;
- open questions for the Developer;
- one check that proves the module works.

Decide where the spec goes:

| The change | Where it goes |
|---|---|
| A new module or feature | A new `docs/specs/<module>.md` |
| A change to how a module behaves | A dated amendment in that module's spec. Keep the earlier text, so the history shows |
| A change to a decision | A dated update under Decision in the same ADR. A new ADR only for a brand-new topic, and only when the Developer decides so |
| A change to who may see what | `config/rules.yaml`, the PRD's table, and the guard's tests |

Claude Code writes long drafts to a file, not to the terminal, so the formatting survives. You read it, answer the open questions, and say "approved". The answers go into the spec, dated, before it is committed.

### 4. Failing tests, then stubs, then code

This is the build from CLAUDE.md, step by step:

1. **Tests.** Claude Code writes unit tests from the approved spec, one or more per numbered rule. It runs them and shows they fail, before any code exists.
2. **Stubs.** The module files, with the function names, inputs, outputs and a one-line hint in each body. No working code yet.
3. **Code.** Claude Code writes the code that passes the tests. It shows code only when you ask.
4. **Done.** All tests pass, with the output shown, then a commit.

Good habits that keep this honest:

- **The fake model for every build and test.** `SCIA_FAKE_MODEL=on` gives canned answers with no spend. Real-model runs are separate, approved, paid runs.
- **Tests read the same files the code reads.** The front page's roles table is built from `config/rules.yaml`, and its test checks it against that same file, so the page can't drift from the rules.
- **Synthetic data in every test.** A test that needs a record uses the synthetic patients.
- **Look at anything visual.** Tests can't see a layout. For a page or a chart, Claude Code renders it and looks before calling it done. The front page's flow diagram wrapped badly on the first try; a screenshot caught it.

### 5. Ship it

The same as a bug: a branch, a pull request with the test output, the Developer's review and merge. Then:

- update the README's Status section if the feature is something a reader can see or run;
- add screenshots to the [gallery](use-cases-gallery.md) if the feature is visual, taken from the real app with synthetic data only;
- add a row to [helper-scripts.md](helper-scripts.md) if it is a new script;
- rerun the evals if the agent changed (step 6 of the bug path).

## When the fix changes a rule

Some bugs are really a rule that was wrong. The chart-review grader is the example:

1. **The first paid run** failed physician B on one uncited line that counted the visits. The spec recorded the failure and left the question open for the Developer.
2. **The Developer decided** "the citation line is fine". That became amendment 2: lines that only state an absence or a count need no citation. Tests first, then the grader.
3. **The next paid run** still failed, with the count written in a new wording. Rather than chase wordings, the Developer chose to fix the skill: amendment 3 asked the model for one fixed form, and the agent version went from 5 to 6.
4. **The run after that** passed physician B 2 of 2, and a full run passed 50 of 50. Each number went into the spec and the README from its run, with the model and the date.

The pattern: record what was seen, let the Developer decide, change one thing, measure again.

## What Claude Code won't do, by design

These are rules, not gaps. Each one keeps the Developer in charge:

- **Merge a pull request.** The Developer merges.
- **Read, ask for or print an API key.** Paid runs happen in the Developer's own shell.
- **Start a paid run without approval.** The Developer approves each one and its budget.
- **Flip the kill switch on the shared cluster.** It is the Developer's safety control. Claude Code explains it and gives the command.
- **Edit a number in the docs by hand.** Numbers come from runs.
- **Put a permission check in a prompt or a skill.** The guard is code.
- **Commit real data, keys or session transcripts.**

## Ready-to-use prompts

For a bug:

> Here's what I saw: <paste>. Reproduce it and tell me the cause, with the evidence. Don't change anything yet.

> Agreed. Write a failing test for it, show me it fails, then fix it and show me the full test output.

For a feature:

> I want <the feature>, for <who>. Ask me only what you need, with a default for each, then draft the spec to docs/specs/<name>.md.

> I'm not sure what I want. Build a quick prototype I can look at, with the fake model, and show me a screenshot.

> Approved, with these answers: <answers>. Write the failing tests, then the code.

After either:

> Run every check and show me the output. Then open a pull request.

> Does this change need an eval rerun? If so, give me the command to run myself.

## Checklist

For every bug or feature:

- [ ] The cause (bug) or the spec (feature) is agreed with the Developer
- [ ] Any change of rule is a dated amendment, with the earlier text kept
- [ ] A test failed first, and the output was shown
- [ ] `uv run pytest`, `--known-fail`, Ruff and the link check all pass, with the output shown
- [ ] The fake model for every build and test; real-model runs approved by the Developer
- [ ] If the agent changed: `AGENT_VERSION` bumped and the evals rerun
- [ ] No number edited by hand; each new number names its run, model and date
- [ ] Screenshots and logs checked for keys and real data
- [ ] A branch and a pull request; the Developer merges
- [ ] README Status, the gallery and helper-scripts.md updated where they apply
- [ ] A devlog line if the bug or the decision is worth remembering
