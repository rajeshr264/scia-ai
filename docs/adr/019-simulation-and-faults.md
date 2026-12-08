# ADR-019: How does SCIA show it survives failures?

- **Status:** Decided (D12, D13), 2026-12-05, from the Developer's [durable workflows plan](../plans/durable-workflows.md). Drafted by Claude on 2026-12-06; the Developer reviews it. Nothing is built.
- **Date drafted:** 2026-12-06
- **Serves:** [PRD](../PRD.md) R21 (simulation), R22 (operational goals: survive crashes, no duplicates, every failure explainable from traces).

## Question

"Survives crashes" is a claim. How does SCIA turn it into numbers a reviewer can rerun?

## Options

| Option | Gain | Cost |
|---|---|---|
| A. Manual drills, written up | Cheap | Not repeatable; easy to cherry-pick |
| B. Random chaos only | Finds surprises | A failure can't be replayed |
| C. **Seeded, named scenarios, plus one random chaos mode** | Each scenario reruns the same way; chaos still finds surprises | A scenario runner and a report |

## Decision

1. **Option C (D12).** Each fault is a named scenario file with a seed: which fault, when, and what must hold. The plan lists twelve, from `llm-worker-dies-mid-call` to `network-partition-worker` (plan P07).
2. **Load:** a generator releases nightly batches or a steady stream, about 10 open workflows, with a burst mode to 20 (D4: alert above 20, never queue a case).
3. **Simulated clinicians** confirm, override, answer late or never, by seeded profile. A person can take over one role in the web page.
4. **A fake model for drills (D13).** `SCIA_FAKE_MODEL=on` (built in P02) uses LiteLLM's mock replies; scenarios that need model errors use a fake that returns them.
5. **A run report** per scenario: pass or fail against what must hold, time to recover, extra model calls, extra cost, and links to the traces.

### Update, 2026-12-07: built in P07

Built by Claude for the Developer's review. Spec: [simulation](../specs/simulation.md).

- **Thirteen scenarios, not twelve:** the M3 prompt added `clinical-worker-dies-after-write`. One command runs one or all: `uv run scripts/simulate.py --all --seed <n>`.
- **The Developer's defaults of 2026-12-07:** faults fire on events (the Nth model call, after a reply, after a committed write), never on the clock; drill timers 20, 40 and 60 s; hooks only with `SCIA_FAULTS=1`; run-scoped workflow IDs; "same result twice" means the same pass or fail per check and the same end state per case.
- **Repeatability came from events.** Clinicians answer on inbox events and faults arm on Activity events, so the same seed gives the same end states even though timings differ.
- **Not built:** the random chaos mode of option C. Every drill so far is a named scenario.

_Accepted by the Developer on 2026-12-08, in the M4 prompt._

## What follows from it

- The gate for P07: every scenario runs from one command with a seed and gives the same result twice.
- The P02 drills (pod kill, kill switch, Postgres down) are the first, manual versions; P07 turns them into scenarios.
- **Reopen if:** a scenario can't be made repeatable on one laptop.
