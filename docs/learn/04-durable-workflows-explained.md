# Durable workflows explained

Told with one triage case, no code. The case: a patient has elective surgery tomorrow. Tonight SCIA must decide whether a hospitalist should co-manage them, and a hospitalist must confirm that before surgery.

## The problem

The case takes many steps and can wait for hours for a human. A normal program keeps its place in memory. If it crashes, or its machine restarts, it forgets where it was. Start again from the top and it might call the model twice (paying twice) or notify the hospitalist twice.

## Durable execution

**Durable execution** means the engine records every step's result as it happens, so the work can pick up exactly where it stopped, even on another machine. SCIA uses **Temporal** for this ([ADR-009](../adr/009-temporal.md)).

For our case, a **workflow** is the plan of steps for one case:

1. Rule screen (fixed code, no model).
2. Model triage: Affirmative, Maybe or Negative, with quotes from the note.
3. Parse: a second model call turns the answer into a fixed form. If that fails, the answer is Maybe.
4. Guard check on the output.
5. Write the result to the record.
6. Notify the hospitalist.
7. Wait for the review: confirm or override.
8. Close: record time to review, model calls, tokens and cost.

A nightly **batch workflow** starts one case workflow per case. The workflow's ID is the case ID, so starting the night twice never makes a second copy.

## Activities: where the real work happens

Steps that touch the outside world (a model call, a database write, a notice) are **Activities**. Temporal records each Activity's result in the workflow's **history**. If a worker dies in the middle of an Activity, Temporal gives the Activity to another worker. If it dies after the Activity finished, the result is already in history and the Activity is not run again.

## Replay, and why workflow code must be deterministic

When a worker picks up a case it has never seen, it rebuilds the workflow's place by **replay**: it runs the workflow code from the top and, at each step, takes the result from history instead of doing the step again. That only works if the workflow code makes the same choices every time given the same history, which is called being **deterministic**. So workflow code may not read the clock, pick random numbers or call the network itself; those go in Activities, or through Temporal's own safe versions.

## Retries

When an Activity fails, Temporal tries it again after a wait that grows each time (**backoff**). SCIA lets Temporal own all retries and turns LiteLLM's own retries off (decision D6), so one failure is never retried by two layers at once. Each retry is an **attempt**; traces show the attempt number.

## Timers and the human wait

Step 7 waits for a person. The workflow uses **timers**, which Temporal keeps even if every worker and the server restart:

- no review after a while: a reminder;
- still nothing: escalate to the lead hospitalist;
- at the surgery-time deadline: record `not_reviewed`.

The review itself arrives as an **Update**, a message to the running workflow ("confirm" or "override, with a reason").

## Idempotency keys

A step can still run twice in one narrow case: the write succeeded, but the worker died before Temporal recorded it. So every write and notice carries an **idempotency key** (here the workflow ID plus the step), and the database refuses a second row with the same key. Running it twice then has the same effect as running it once ([ADR-017](../adr/017-idempotency-and-payload-codec.md)).

## Worker versioning

Cases wait for hours, and new code may be deployed meanwhile. Old cases must finish on the code they started with, because replay of old history with new code could make different choices. **Worker versioning** pins each open case to its build: old cases finish on old workers, new cases start on new ones. Drill 11 tests this ([When things go wrong](05-when-things-go-wrong.md)).
