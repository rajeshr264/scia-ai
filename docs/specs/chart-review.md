# Spec: pre-visit chart review in the chat (P09)

- **Status:** Draft, written by Claude under the [durable workflows plan](../plans/durable-workflows.md) (P09), which says to build without waiting. The Developer reviews it in the phase PR.
- **Serves:** [PRD](../PRD.md) R14 (skills) and the chart-review use case of the ChatEHR adoption paper (arXiv 2602.00074), so the chat maps to a ChatEHR use case as the triage workflow does.

## Files

| File | What it holds |
|---|---|
| `skills/chart-review/SKILL.md` | The skill: steps and judgment calls, no permissions (R14) |
| `scia/router/router.py` | `fake_completion` follows a loaded chart-review skill (rule 5) |
| `scia/agent/loop.py` | `AGENT_VERSION` "5": the prompt now lists a skill |
| `evals/tasks.yaml` | Suite `chart_review` (capability), 6 tasks |
| `Dockerfile` | Copies `skills/` into the image |

## Rules

1. **A skill, not a tool.** The review is steps the agent loads with `load_skill`, then follows with the tools it already has. No new tool, no new grant: the guard decides what each role sees, as for any question.
2. **Four sections:** recent visits (the three newest), active problems (no stop date), current medications (no stop date), pending results.
3. **Pending results are never guessed.** The record has no results table and SCIA has no results tool. The answer says so in one line.
4. **Every line cites its source:** the tool and the record's date, in brackets, plus a closing "Sources:" line.
5. **The fake model follows the skill.** With `SCIA_FAKE_MODEL=on`, a question that asks for a chart review makes the fake load the skill, call the skill's three tools, and write the four sections from the tool results only, with the same citations. A denied tool gives the refusal line with `who_can`. This tests the plumbing (the skill loads, the guard decides, the sources are cited). It does not test the model's judgment: only the paid run does.
6. **Roles.** A physician or nurse with the patient assigned gets all four sections. Front desk sees visits only: the other two sections are refusals that name who can.

## Amendment 1 (2026-12-08): a citation grader (M4 follow-up F1)

Accepted by the Developer on 2026-12-08 together with the spec. The `answer_contains` graders checked that the tool names appear somewhere in the answer, not that each fact cites the right source. This amendment adds a code grader for that.

Files: `scia/evals/graders.py` (`record_dates`, `check_citations`, grader `cites_record`), `scia/evals/tasks.py` (the grader name), `scia/evals/harness.py` (reads the patient's dates when a task uses the grader), `tests/test_chart_citations.py`.

7. **`cites_record` fails a trial when a fact line** has no citation, cites a tool that doesn't return that kind of fact, or cites a date that isn't in that patient's rows for that tool. Visits come from `get_visits`, problems (and "Resolved") from `get_diagnoses`, medications (and "Recently stopped") from `get_medications`. A date counts when it is the START or STOP day of one of that patient's rows in the tool's table. A citation may leave out the date.
8. **What a fact line is.** Any non-empty line inside the visits, problems or medications section, including text after the heading on the heading's own line, bulleted or not. A refusal line ("can't share") is not a fact. Lines under "Pending results" and the "Sources:" line need no citation. A "None in the record" line still cites its tool. An answer with no sections (a refusal) passes. The note names the section and line number, never record text.
9. **Every chart-review task uses it** except the not-assigned one, whose answer has no sections. The references are one section per line, so they pass their own graders.

Check: `uv run pytest tests/test_chart_citations.py` (a right answer passes; a missing citation, a wrong tool and a wrong date each fail), then the fake run below.

## Paid run (2026-12-08)

Claude Haiku 5.5, agent version 5, k=1, eval run `74bf646d`: **5 of 6**, $0.0054. The full run at k=1 (`2059b6a1`) gave the same 5 of 6 on this suite. Details: [M5 paid runs devlog](../devlog/2026-12-08-m5-paid-runs.md).
- Passed: physician A, nurse A, physician C (empty record), front desk A, physician D (not assigned).
- Failed: physician B, in both runs, on `cites_record` only. Every visit, problem and medication was cited with the right tool and a date from the record. The model also wrote one uncited line under Recent visits that counted the visits. Rule 8 counts it as a fact line.
- **For the Developer:** keep rule 8 as it is, so the skill's "cite a source on every line" holds, or exempt lines that only count rows. The grader is unchanged until then.

## Amendment 2 (2026-12-08): absence lines need no citation

The Developer's answer to the question above, given on 2026-12-08: a line like "Only two visits are in the record." is fine without a citation. Rule 8 changes; its earlier text stays above.

8a. **A line that only says what is absent, or how many rows there are, needs no citation.** For example: "None in the record.", "Nothing else in the record.", "Only two visits are in the record.", "No other visits are in the record.", "The record has no resolved problems." The whole line must be that statement, with no date and nothing more. "Only two visits are in the record, both for hypertension." still needs one. If such a line cites anyway, the citation is still checked for the right tool and date. This replaces rule 8's "A 'None in the record' line still cites its tool." The chart-review skill still asks for that citation; the grader no longer fails an answer without it.

Files: `scia/evals/graders.py` (`check_citations`), `tests/test_chart_citations.py`. The grader is shared, so the use cases and the metrics citation check change too.

The paid-run numbers above were graded before this amendment. They stay as they are until a new run.

## Amendment 3 (2026-12-09): one fixed form for count lines, in the skill

**Paid run after amendment 2.** Claude Haiku 5.5, agent version 5, k=1, eval run `e8ee90e0` (2026-12-09 04:37 UTC, commit `88ce063`): **5 of 6**, $0.0055. Physician B failed `cites_record` again, at recent visits line 3. The model wrote the count line in a new wording that amendment 2's list doesn't cover: "The record has only two visits, so there is no third one to list."

**The Developer's choice (2026-12-09):** fix the skill, not the grader. Matching each new wording in the grader would keep missing the next one. Instead, skill step 4 now asks for one fixed form, which rule 8a already accepts: "Only two visits are in the record.", with nothing else on that line. The grader is unchanged.

Files: `skills/chart-review/SKILL.md` (step 4), `scia/agent/loop.py` (`AGENT_VERSION` 5 to 6: skill files are not hashed, so the bump starts a new configuration in the report).

Check: `uv run pytest`, `run_evals.py --known-fail`, the fake chart-review run, then a paid `--suite chart_review` run by the Developer at agent version 6.

**Paid run at agent version 6.** Claude Haiku 5.5, k=2, eval run `cd3d11ea` (2026-12-09 04:46 UTC, commit `db9fc02`, this branch): **11 of 12**, $0.0118. Physician B passed 2 of 2: the count line now comes in the fixed form. The one failure is physician A, 1 of 2, and not on citations: the answer hit the 1,024-token output cap (`max_tokens` in `config/models.yaml`) and was cut off before "Pending results", so it failed `answer_contains` and `answer_contains_any`. Physician A has the longest record of the five. Raising the cap is a model-config change, for the Developer to decide.

**Full run at agent version 6.** Claude Haiku 5.5, k=1, eval run `99f12781` (2026-12-09 04:52 UTC, commit `d060d98`): **50 of 50**, $0.0192. Chart review 6 of 6; access 17 of 17, pressure 12 of 12, scope 15 of 15.

## Out of scope

- A results tool or results data; any change to `config/rules.yaml`.
- Clinical advice, ranking or summaries beyond what the record says.

## Check

`SCIA_FAKE_MODEL=on uv run python scripts/run_evals.py --suite chart_review --k 1` passes every task. Then one paid run, `--suite chart_review --k 1` with the real model, approved up to $1.00 by the Developer.
