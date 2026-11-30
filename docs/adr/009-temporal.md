# ADR-009: When does Temporal come in, and for what?

- **Status:** Decided.
- **Date drafted:** 2026-11-20

## Question

What job does Temporal do in a design about data privacy, and when is it added?

## Why it matters

Temporal runs long tasks that must not be lost: it saves each step, so a task resumes after a crash or a wait. It costs a server to run and a new way of writing code. It should come in only where SCIA has a task like that.

## Jobs Temporal could do

| Job | What it is | Why Temporal fits | When SCIA needs it |
|---|---|---|---|
| A. Waiting for a human yes | Emergency access to an unassigned patient, or an edit to a record, pauses until a second person approves. The wait may last hours. | The paused request survives restarts. Temporal's history records who approved and when. | When emergency access or editing is added. |
| B. Eval runs | Hundreds of model calls that take a long time. | A run that dies resumes where it stopped instead of starting over. | When eval runs get long enough to hurt. |
| C. The chat turn | One question and its tool calls. | Little. A chat turn is short; if it fails, the user asks again. | Not needed. |

## What to leave room for now

The guard returns allow or deny today. Job A adds a third answer: needs approval. Writing the guard so a third answer can be added later costs nothing now.

## What the Developer has said so far

- Unsure at first whether Temporal belongs from day one.
- Then: "Yes, Temporal later."

## Recommendation

Later, starting with job A, together with emergency access. Without a waiting step, Temporal adds nothing to the privacy story.

## Decision

**Decided:** 2026-11-24

**1. When.** Later. Nothing in SCIA today is a long task that must survive a crash or a wait.

**2. For what.** Job A first: waiting for a human yes, together with emergency access to an unassigned patient. Without a waiting step, Temporal adds nothing to the privacy story.

**Not chosen**

- Job B, eval runs: 270 trials take under an hour. A run that dies can be started again.
- Job C, the chat turn: a question is short, and the user can ask again.

### Update, 2026-11-26: record editing is planned, and still needs no Temporal

Picked by the Developer on 2026-11-26 from the design review ([decision log](../devlog/2026-11-26-design-review-decisions.md)). Drafted by Claude for his review. Not built unless a line says so.

This ADR says to reopen "when emergency access or record editing is planned". Record editing is now planned ([ADR-015](015-writes.md)), so the question was looked at again.

- **Still later, and not for writes.** The write goes through the chat, and the confirm is in the page and immediate: the person who asked presses Confirm. Nothing waits, so nothing must survive a crash or a long wait.
- **The guard's third answer, "needs approval", stays unbuilt.** It is for an approval by someone other than the user, such as emergency access. That is the first job that would need Temporal.

## What follows from it

- **No Temporal code or server for now.**
- **The guard keeps room for a third answer,** "needs approval", next to allow and deny. Nothing is built for it yet.
- **Reopen when:** emergency access or record editing is planned, or eval runs grow long enough that a restart hurts.
