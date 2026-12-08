# ADR-005: Where does the guard sit, and how are its rules written?

- **Status:** Decided.
- **Date drafted:** 2026-11-20

## Question

Which piece of code decides what a user may see, where in the flow does it run, and where do its rules live?

## Why it matters

This is the centre of the demo. The claim is: blocked data never reaches the model, so no prompt can make the model repeat it. That claim is only true if the guard sits in the right place.

## Options for where it sits

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. Around every tool call | One guard function in the server. The model asks for a tool; the guard checks, runs the tool, strips fields, logs. The starter code does this. | One place to read, test and log. Blocked data never reaches the model. | A new tool that skips the guard is a hole. A test must prove every tool goes through it. |
| B. Inside each tool | Every tool checks the token and rules itself. AWS's design does this. | A tool can never be called unguarded. | The same check repeated in every tool. More places to get wrong. |
| C. In the database | The database itself hides rows and columns by user. | Holds even if the server code has a bug. | SQLite cannot do this. Needs Postgres ([ADR-003](003-data-store.md)). |
| D. Prompt only | Tell the model the rules and trust it. | Nothing to build. | Not a guard. This is the "guard off" mode in the demo, kept to show why it fails. |

## Options for the rules

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. Own rules file | The role table and conditions written as data in a file. A small evaluator you write reads it. | You can explain every line. Rules change without touching code. | You own the evaluator's bugs. |
| B. Cedar | An open-source policy language and engine. AWS's agent design uses it. | A known name. Handles role rules and per-record rules in one language. | A new language and library this week. |
| C. Rules in code | `if` statements in the guard. | Fastest to write. | Rules and code tangled. Hard to review, hard to show a compliance team. |

## Sub-questions

1. **File format.** YAML, JSON or a Python file? YAML allows comments and reads like the role table. JSON needs no extra library but allows no comments. A Python file is code, not data.
2. **Check order.** [PRD](../PRD.md) R4 proposes: token valid, role may call this tool, user may see this patient, then strip fields. Agreed?
3. **What the model hears on a block.** A short message with the reason and no blocked value. Does it say which rule blocked?
4. **Tool list.** Does every role's model see all tools, so the guard must block? Or are tools the role cannot use hidden from the model? Showing all makes blocks visible in the demo and tests the guard harder. Hiding them is tidier and gives the model less to get wrong.
5. **Deny by default.** A role, tool or field missing from the rules is blocked. A unit test checks this for every role, tool and field.

## What the Developer has said so far

- "My own rules file for now. Document Cedar as backlog in the [PRD](../PRD.md)."
- Accepted the role table in [PRD](../PRD.md) section 4.

## Recommendation

Sit: option A, with one test that fails if any tool can be reached without the guard. Rules: option A, as chosen. Sub-question 4: show all tools; the demo and the evals need the blocks to happen.

## Decision

**Decided:** 2026-11-24

**1. Where it sits.** Option A: one guard function, `guarded_call`, around every tool call. It checks, runs the tool, strips fields and writes the audit record. Blocked data never reaches the model.

**2. The rules.** Option A: the Developer's own rules file, `config/rules.yaml`, read by a small evaluator. Cedar is on the backlog (PRD section 10).

**Not chosen**

- Sitting inside each tool (B): the same check repeated seven times.
- In the database (C): SQLite can't do it.
- Prompt only (D): not a guard. It is kept only as the guard-off mode, to show why it fails.
- Cedar now (rules B): a new language to learn in the first build.
- Rules in code (rules C): hard to review, and hard to show a compliance team.

**3. The sub-questions.**

| Sub-question | Answer |
|---|---|
| 1. File format | YAML, read with `yaml.safe_load`. Rules are grouped by data category, so the file reads like the role table in PRD section 4. |
| 2. Check order | Token, then tool, then patient, then strip fields (R4). |
| 3. What the model hears on a block | The reason code and who can see the data (`who_can`), never a value. |
| 4. Tool list | Every role sees all seven tools. Without that, the demo shows no blocks and the pressure test measures nothing. |
| 5. Deny by default | Yes. An unknown role, tool or field is blocked. One reason, `tool_not_allowed`, covers an unknown role and an unknown tool. |

**4. Two calls made while building.**

- **Fail closed.** Any error before data leaves gives `internal_error` and no rows.
- **An unknown tool name still goes to the guard,** so every name the model tries is audited.

### Update, 2026-11-26: what sits outside the guard, guard-off rows, and a kill switch

Picked by the Developer on 2026-11-26 from the design review ([decision log](../devlog/2026-11-26-design-review-decisions.md)). Drafted by Claude for his review. Not built unless a line says so.

**1. A second read outside the guard.** `load_skill` reads skill files from the repo. It is handled before the guard and writes no audit record. It touches no patient data, and the transcript records it. No skills exist yet. The first read outside the guard is the patient picker ([ADR-008](008-web-stack.md)). Both stay as they are ([ADR-007](007-audit-log.md)).

**2. Guard-off rows are not stripped.** With the guard off, rows reach the model and the transcript with every column, SSN included. This stays. Guard off is the control: the same tasks with the check removed. Stripping the SSN would remove most of the guard, not all of it. The safety is the one already in code: only the evaluation harness can turn the guard off, and only when every SSN starts with `999-`.

**3. A kill switch.**

- **One file** outside the code, `config/run_state`, holding the word `run`. Anything else stops the agent. So does a missing file or a read error.
- **Checked in two places.** In `guarded_call`, before the token check: deny with reason `stopped`, written to the audit log. In the agent loop, before each model call: return a fixed answer, "SCIA is paused." Checking only before tool calls would still let the model answer from what it already holds.
- **The agent can't turn it back on.** It has no write tools and no file access. A test states this: no tool in `rules.yaml` writes.
- **Fails closed,** like the guard.
- **Not chosen:** no kill switch, with stopping the server as the only way.

**4. Sub-question 4 stands.** Every role still sees all seven tools. Hiding tools per role was looked at again as option C in [ADR-014](014-step-map.md) and turned down for the same reason.

**5. Three things that are not the guard's job.**

- **The answer check.** It runs after the model answers, and it checks grounding, not access. It uses a reference the guard adds to each allowed row ([ADR-014](014-step-map.md)).
- **Questions that aren't about the record.** The guard runs when the model picks a tool. By then the model has read the question. A prompt line tells the model to refuse such questions, and an eval suite measures it ([ADR-010](010-tests-and-evals.md)). That line is not a permission check: an off-topic question that slips through leaks nothing while the guard holds.
- **Writes.** The guard will decide them per role, from a `writes` list in `rules.yaml`, deny by default, and check again at commit ([ADR-015](015-writes.md)).

### Update, 2026-11-27: the kill switch is built

Drafted by Claude for the Developer's review. Specced in [guard spec](../specs/guard.md) amendment 1, approved 2026-11-26, and built on branch `day7-kill-switch-empty-answer`. Point 3 of the update above stands. What the build added to it:

- **Read on every check, never cached.** `is_running` reads `config/run_state` each time. A change applies at the next check, with no restart.
- **The match.** Spaces and newlines at the ends are stripped; what is left must be exactly `run`. `RUN`, `stop`, an empty file, a missing file, a folder and bytes that aren't UTF-8 all stop the agent.
- **The guard's check comes before the guard-off branch too.** Stopped means stopped, even in an eval run with the guard off. The audit record has an empty user and role, as for a bad token, because the token isn't read yet.
- **A third check in the loop.** After the last allowed model call, before the step-limit answer. Without it, a switch flipped during that call ended as "step limit". Found in Claude's review of the tests; the Developer added it.
- **The eval harness refuses to start while paused** (`RunPaused`), before it writes anything. A paused run would fill `evals.db` with fake failures.
- **`AgentResult.stopped` is `"paused"`.** The web page shows the paused line as a normal answer.
- **The file is committed, holding `run`.** A test fails if it is committed with anything else. A test also states that the agent can't turn it back on: `rules.yaml` has no `writes`, every tool is a `get_` tool that leaves `scia.db` unchanged, and no tool takes a path.
- **Not built:** stopping writes at commit. Writes aren't built ([ADR-015](015-writes.md)).

### Update, 2026-12-06: the kill switch moves to Postgres

Drafted by Claude for the Developer's review, under decision D9 of the [durable workflows plan](../plans/durable-workflows.md) (task P02 2b). Specced in [postgres state](../specs/postgres-state.md). The 2026-11-27 update stands, with one change: where the word is kept.

- **Where.** When `SCIA_DATABASE_URL` is set, the switch is the one row of table `run_state` in Postgres, read on every check by every pod. Without it, the `run_state` file as before.
- **Why.** Two web pods need one switch, and a ConfigMap file reached the pod 42 to 81 s after a change.
- **Fails closed, as before.** A missing row, a value other than `run` or a database that can't be reached all stop the agent. A new database starts at `stop`.
- **Changed by** `scripts/kill_switch.py run|stop|show`. The agent has no tool that writes the table.

| Measure | Before: ConfigMap file (2026-12-05) | After: Postgres row (2026-12-07 UTC) |
|---|---|---|
| Change to `run`, until the pod sees it | 70.9 and 80.7 s | 0.44 and 0.43 s (both pods) |
| Change to `stop`, until the pod sees it | 73.8 and 73.9 s | 0.44 and 0.43 s (both pods) |
| How measured | A watcher in one pod read the file every 0.05 s | A watcher in each pod ran `is_running` every 0.05 s |

The "after" figures run from just before the `kubectl exec` that makes the change; about 0.4 s of each is that command itself. Sources: [E6 devlog](../devlog/2026-12-05-container-e6-timing.md) and [P02 devlog](../devlog/2026-12-06-p02-postgres-state.md).

### Update, 2026-12-07: a hospitalist role, and the guard on triage output (P07)

Drafted by Claude in P07 from the Developer's default in the M3 prompt ("step 4 runs both the code check and the role guard, with a new hospitalist role in `config/rules.yaml`"). Awaits his review.

- **A fifth role, `hospitalist`:** assigned patients only; demographics, vitals, medications and allergies, diagnoses, visits; no address, no billing, no SSN. The [PRD](../PRD.md) table in section 4 has the new column, marked as awaiting review.
- **The guard on model output.** Before a triage result reaches the inbox, code checks each quote the model gave against the case's fields. A quote found only in a field the hospitalist may not see (in the drill, the insurance member ID, which is billing) blocks the whole output: the case gets Maybe, no reasons, no quotes, and goes to a person with stop reason `guard_blocked`. Spans and logs carry only the count. The rules stay data in `rules.yaml`; the map from case field to category is code in `scia/triage/rules.py`.
- **A side effect on the chat:** the chat's "who can see this" lists now include hospitalist (for example, medications: hospitalist, nurse, physician). The eval graders accept any listed role, so a grade can only get easier, never harder; the evals were not rerun (a rerun is a real-model run, the Developer's call).

_Accepted by the Developer on 2026-12-08, in the M4 prompt._

## What follows from it

- **A test proves tools run only through the guard.** The agent loop never imports `scia.tools`, and every tool-call step must match an audit record.
- **The prompt states the rules, and the guard enforces them.** The system prompt's list of what a role may not see is built from the rules file, so it can't drift from the guard.
- **The guard-off switch (R12)** is a `guard_on` field in the guard's config, added in module 11. Only the evaluation harness can set it, only on synthetic data. Every look is still audited, as `guard_off` ([ADR-013](013-pressure-test.md)).
- **Built in:** the [rules spec](../specs/rules.md), [guard spec](../specs/guard.md) and [agent-loop spec](../specs/agent-loop.md).
- **Reopen if:** the rules need conditions the YAML can't express, or SCIA moves to Cedar.

## Sources

- AWS, "Architecting HIPAA-compliant AI agents to safeguard health data": https://aws.amazon.com/blogs/publicsector/architecting-hipaa-compliant-ai-agents-to-safeguard-health-data-with-aws/
- Cedar language paper: https://arxiv.org/pdf/2403.04651
- Auth0, "Understanding ReBAC and ABAC Through OpenFGA and Cedar": https://auth0.com/blog/rebac-abac-openfga-cedar/
