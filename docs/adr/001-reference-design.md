# ADR-001: Which published design does SCIA copy?

- **Status:** Decided.
- **Date drafted:** 2026-11-20

## Question

SCIA is meant to be a small copy of a known production design. Which one, and where does SCIA differ from it?

## Why it matters

The claim "this follows a production design" gets one follow-up: which design, and what did you leave out? Every part of SCIA should trace back to a published source, and every difference should be stated before a reader finds it.

## Options

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. ChatEHR only | Stanford's chat tool for staff. The user opens one patient. The platform loads that patient's record into the model's context. Four parts: chat page, function server, data layer, LLM router. | The closest match to a system running in a hospital today. A simpler loop: no tool calls. | Stanford has not published its role rules, so the guard has no source. |
| B. AWS agent design only | AWS's reference design for agents on health data. The agent calls tools. Each tool checks the user's signed token. Rules apply per tool, per field and per record. Logging sits in its own zone. | The access checks are spelled out. | It is a vendor's reference design, not a hospital's running system. It is built from AWS services SCIA will not use. |
| C. Both | ChatEHR's four parts for the shape. AWS's checks for the guard. | Each part of SCIA has a published source. | Two sources to explain. The differences must be stated: tool calls instead of loading the whole record; SQLite instead of FHIR; not built into a records system. |

## Note: agent design, one agent with skills

None of the three sources above says how to build the agent loop. This note covers that part, from a fourth source.

**The source.** Anthropic, "Building agents: When to fold subagents into your main agent loop" (October 22, 2026). In Anthropic's comparisons across several enterprise deployments, a single agent with skills often beat both a one-prompt design and a subagent design on quality, usually at lower cost and latency per task. A YouTube video on building skills makes the same point (see Sources); the article is the source to cite, because it reports results.

**Skills and tools hold different things.**

- **Skills** hold how the work is done: steps, rules and judgment calls. A skill is a folder with a `SKILL.md` file: a name, a description that tells the agent when to use it, and the steps. The agent sees only the names and descriptions until a question needs a skill; then it loads that skill's steps.
- **Tools** hold actions, live data reads and per-user permissions.

**What this means for SCIA.**

- One agent, one loop, with a skill loader from the start.
- No skills are named yet. "Find the patient" was the first, and was dropped when the chat became patient-first ([ADR-002](002-chat-shape.md)): the page finds the patient, not the model.
- The guard stays code, on the tool side. A skill is text the model reads; it cannot stop the model. A guard written as a skill would make every run a guard-off run ([PRD](../PRD.md) R12), and the demo could not show the guard blocking.
- SCIA loads only skill files kept in this repo. No third-party skills, because the agent reads patient data.

**Where this differs from ChatEHR.** ChatEHR's published design says nothing about skills. ChatEHR splits a large record into parallel model calls, one per kind of data; the article lists parallel work in fresh contexts as a reason to keep separate agents. SCIA reads small records through tool calls, so it does not need that.

## What the Developer has said so far

- Wants a limited clone of a well-defined production chatbot design.
- Accepted [PRD](../PRD.md) draft 3, whose section 2 describes option C.
- ChatEHR is the base, improved with ideas from the other two sources. ChatEHR is built into Epic; SCIA is not, so it can try something new for learning.
- Wants a skill loader, and a skill for each core task, in the [PRD](../PRD.md) from the start: "building skills is seen by Anthropic as a core part of any agent design."
- Tools carry the hard permissions; skills carry the steps and judgment calls. The guard stays code: "I can't show negative scenarios if the guard is a skill."
- First said "find the patient" becomes a skill. After choosing patient-first ([ADR-002](002-chat-shape.md)): it stops being a skill; "we will find skills later."

## Recommendation

Option C. The guard is the centre of this demo, and only the AWS design documents one. ChatEHR gives the overall shape and the name people in healthcare may know.

## Decision

**Decided:** 2026-11-20

**1. The base.** SCIA follows option C: ChatEHR for the shape, the AWS agent design for the access checks. ChatEHR is the only chart chat tool we found whose design is published. Epic and Oracle ship similar tools but don't publish how they are built. The Sources section below lists every source.

**Not chosen**

- Option A, ChatEHR alone: Stanford publishes no role rules, so the guard would have no source.
- Option B, the AWS design alone: it is a vendor's reference design, not a system running in a hospital.

**2. What comes from where.**

| SCIA part | Source |
|---|---|
| Model router (R9) | ChatEHR, pillar 1 |
| Tools that read patient data | ChatEHR, pillar 2 (data access) |
| Server that runs the agent loop | ChatEHR, pillar 3 (function server) |
| Patient-first chat | ChatEHR |
| Signed user token, checked on every tool call (R1 to R3) | AWS agent design |
| Guard: checks per tool, per record and per field (R4) | AWS agent design |
| Audit log kept apart from the chat (R5) | AWS agent design |
| One agent, one loop; skill loader planned (R14); permissions stay with tools | Anthropic's article on agent loops |

R numbers refer to the [PRD](../PRD.md).

**3. What SCIA changes or leaves out.**

- **Not built into a records system.** ChatEHR's fourth pillar is its Epic integration, which gives it the user's login and the open patient. SCIA has no Epic, so it builds both itself: a pick-list login with a token, and a patient picker.
- **SQLite, not FHIR.** Synthetic data in a local file keeps the build small.
- **Tool calls, not the whole record in context.** The guard can then check each read.
- **More roles.** ChatEHR serves physicians and advanced practice providers. SCIA adds nurse, billing and front desk, because the demo is about who may see what.
- **Chat only.** None of ChatEHR's batch automations.
- **No AWS services.** SCIA uses its own rules file in place of Cedar, has no multi-factor login, and has no write-once log storage. Cedar and tamper evidence are on the backlog.

**4. What is SCIA's own, with no published source.**

- The role table. It is built from common practice, and neither Stanford source publishes one.
- The guard-off switch (R12), which shows what the guard adds over a prompt alone.
- The assistant recorded as a second actor in the audit log, under an agent naming scheme (R5, [ADR-004](004-identity.md)).
- A transcript store kept apart from the audit log and joined to it by request ID (R5a, [ADR-007](007-audit-log.md)).

### Update, 2026-11-26: a line that was replaced

Picked by the Developer on 2026-11-26 from the design review ([decision log](../devlog/2026-11-26-design-review-decisions.md)). Drafted by Claude for his review.

- **A line under "What follows from it" was replaced.** "SCIA's evals use one pass/fail rule per case" gave way to [ADR-010](010-tests-and-evals.md) point 5, several graders per task scored pass-all, and now to a third grade, Inconclusive. The reason behind the line still holds: SCIA checks a short answer whole and doesn't split it into facts.
- **The sources stay at four.** The step map in [ADR-014](014-step-map.md) took its idea from Visa's VVAH harness, and that ADR gives the credit. VVAH is not added here, because this ADR names the designs SCIA copies, and SCIA doesn't copy VVAH. It finds and fixes security bugs in source code, and the two ideas taken from it are common practice.

## What follows from it

- [ADR-002](002-chat-shape.md) follows ChatEHR: patient-first.
- [ADR-003](003-data-store.md) must record FHIR as a known gap against ChatEHR.
- [ADR-004](004-identity.md) must build what Epic gives ChatEHR: who is asking.
- [ADR-005](005-guard.md) takes its checks from the AWS design and states where SCIA's rules file differs from Cedar.
- [ADR-006](006-model-router.md) follows ChatEHR's router: every model call goes through one module.
- [ADR-007](007-audit-log.md) keeps the audit log apart from the chat, as AWS does, and states that it is not write-once.
- [ADR-010](010-tests-and-evals.md) does not count unsupported claims the way Stanford does. SCIA's evals use one pass/fail rule per case. Stanford’s method splits long summaries of clinical notes into single facts and checks each one. SCIA gives short answers from structured fields and has no free-text notes, so a pass/fail rule per case can check the whole answer.
- Cost accepted: four sources to explain, and each difference from them must be stated.
- Cost accepted: the role table and the second actor have no published source to point to.
- Reopen if: Epic or Oracle publishes its design, or the build needs a part that none of the four sources covers.

  