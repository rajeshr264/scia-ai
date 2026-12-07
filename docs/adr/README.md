# Architecture decision records (ADRs)

One file per topic. The requirements are in the [PRD](../PRD.md). Each says what the question was, the options, what each option costs, what was decided, and why.

## How we write them

1. Claude drafts the question, the options and the costs.
2. The Developer and Claude talk the decision through.
3. Claude drafts the Decision section. The Developer always reviews it. Then the status changes from Draft to Decided.
4. ADRs change over time. When a decision changes, the change goes into the same ADR as a dated update under Decision. The earlier text stays, so the history is visible. A changed decision never gets a new ADR.
5. A new ADR is only for a brand-new topic, and only when the Developer decides so. A new topic can also go into one or more existing ADRs.

## Index

| ADR | Question | Status | Needed |
|---|---|---|---|
| [001](001-reference-design.md) | Which published design does SCIA copy? | Decided | Before building |
| [002](002-chat-shape.md) | How does a chat start: search-first or patient-first? | Decided | Before building |
| [003](003-data-store.md) | Where does the patient data live? | Decided | Before building |
| [004](004-identity.md) | How does SCIA know who is asking? | Decided | Before building |
| [005](005-guard.md) | Where does the guard sit, and how are its rules written? | Decided | Before building |
| [006](006-model-router.md) | How do model calls leave SCIA, and to which models? | Decided | Before building |
| [007](007-audit-log.md) | What does the audit log record, and where? | Decided | Before building |
| [008](008-web-stack.md) | What serves the chat page? | Decided | Before building |
| [009](009-temporal.md) | When does Temporal come in, and for what? | Decided | Later |
| [010](010-tests-and-evals.md) | What do unit tests check, and what do evals check? | Decided | Before building |
| [011](011-pii-masking.md) | Which PII masking job comes first, and with which tool? | Draft | Later |
| [012](012-observability.md) | Which tool shows the assistant's chain of actions? | Draft | Later |
| [013](013-pressure-test.md) | How does SCIA test whether the agent follows stated rules under pressure? | Decided | Before evals |
| [014](014-step-map.md) | Which step does what, and where does each check run? | Decided | Later |
| [015](015-writes.md) | How does SCIA change a patient record? | Decided | Later |
| [016](016-cost-per-case.md) | How is the cost of each case tracked, and which model does each step use? | Decided; routing Proposed | P05 |
| [017](017-idempotency-and-payload-codec.md) | How do side effects happen once, and how is patient text kept out of workflow history? | Decided | P04 |
| [018](018-containers-health-and-state.md) | How does SCIA run in containers: health checks, state, and failing closed? | Decided | Built (E1 to E6, P02) |
| [019](019-simulation-and-faults.md) | How does SCIA show it survives failures? | Decided | P07 |
| [020](020-rules-before-models.md) | Does a rule screen run before the model in triage? | Proposed (bake-off B3) | P04, P08 |

**2026-12-06, the [durable workflows plan](../plans/durable-workflows.md):** ADRs 016 to 020 are new topics the plan names. Two of the plan's topics already had an ADR, so they are dated updates there instead, as rule 4 asks: durable workflows in [ADR-009](009-temporal.md), and observability in [ADR-012](012-observability.md). [ADR-005](005-guard.md) and [ADR-007](007-audit-log.md) carry P02 updates (the kill switch and the stores in Postgres). Claude drafted all of them; each waits for the Developer's review. "Decided" there means the Developer decided it in the plan (D1 to D16); "Proposed" means a bake-off decides it.

ADRs 001, 003 to 010 and 013 each carry an update dated 2026-11-26, from the design review. Claude drafted them from the Developer's picks, and each waits for his review. The picks are in the [decision log](../devlog/2026-11-26-design-review-decisions.md).

"Draft" means the Decision section is not written or not yet reviewed by the Developer, even where he has already stated a choice in chat. Each file lists what he has said so far.
