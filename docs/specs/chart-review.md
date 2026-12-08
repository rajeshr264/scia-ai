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

## Out of scope

- A results tool or results data; any change to `config/rules.yaml`.
- Clinical advice, ranking or summaries beyond what the record says.

## Check

`SCIA_FAKE_MODEL=on uv run python scripts/run_evals.py --suite chart_review --k 1` passes every task. Then one paid run, `--suite chart_review --k 1` with the real model, approved up to $1.00 by the Developer.
