# How decisions were made

## The method: a bake-off

Some choices are too big to make on opinion. For those, SCIA ran a **bake-off**: build the smallest working version of each option, run them through the same tests, measure, and write a **decision memo** with the numbers, a recommendation, and what would change it. The Developer decides; the memo only recommends. An **ADR** (Architecture Decision Record, one short file per decision, kept as its history changes) records the outcome.

Rules that keep a bake-off honest:

- Same data, same seed, same faults for every option. A **seed** is a starting number for the random choices, so a run can be repeated exactly.
- No **straw man**: the losing option must be built carefully, not set up to fail.
- Say what wasn't measured, and what one run on one laptop can't show.
- Each memo ends with "what would change this decision" and "cost to undo if we pick wrong".

## B1. Durable engine or plain code?

[Memo](../decisions/memos/b1-durable-engine.md). (a) Temporal, as SCIA runs it; (b) a careful plain worker with a Postgres job table, retries and a deadline sweeper.

- **Measured.** The 13 failure drills. Both options lost 0 cases and wrote or notified nothing twice. (a) passed 13 of 13 in two runs; (b) passed 11 of 12 (one drill doesn't apply: it has no Temporal server). (b) failed "deploy while cases wait": 5 of 5 old cases moved to new code mid-case, because it was built without version pinning. (b) needed 475 lines of its own code against 317.
- **Decision.** The Developer accepted (a), Temporal, on 2026-12-08.
- **What would change it.** Running the Temporal server proves costly or fragile; triage loses its long human wait; a multi-node test shows a loss in (a) that (b) avoids; or a small team that already runs Postgres can't staff on-call for one more service, at this small volume (about 10 to 20 open cases), and gets the same safety from (b) with one fewer service.

## B3. Rules before models?

[Memo](../decisions/memos/b3-rules-before-models.md). (a) a fixed rule screen first, then the model; (b) the model for every case.

- **Measured** on all 200 synthetic cases with the fake model: the rule screen ended 36 cases with no model call, so (a) made 164 model calls per 100 cases against 200 for (b). Worst-case cost per case at list price: $0.000876 against $0.001078 ([report](../devlog/b3-runs/b3-fake-2/report.md)).
- **Paid runs** (3 runs of all 200 cases, real model, $0.2979 in all; [memo](../decisions/memos/b3-rules-before-models.md)): both options flagged every case that needed a hospitalist (sensitivity 1.000). With the rule screen, specificity was 0.967 against 0.833: the model alone flagged about a third of the cases the rules end, even with the rules in its prompt. No group did measurably worse with the rule screen. The real parse step failed 2 to 11 times a run in (a) and 21 to 26 in (b); each failure became Maybe.
- **Decision.** The Developer accepted (a) provisionally on 2026-12-08: rules first, pending the accuracy numbers. [ADR-020](../adr/020-rules-before-models.md) stays Proposed.
- **What would change it.** The paid run shows (b) as good on the rule cases and clearly better elsewhere; a rule proves wrong for a whole group; or a much more expensive model makes the saved calls matter.

## B4. An agent framework, or SCIA's own model steps?

[Memo](../decisions/memos/b4-agent-framework.md). (a) SCIA's own model Activities through its router; (b) the OpenAI Agents SDK with Temporal's integration, which is Generally Available, using LiteLLM through an adapter its own docs call "best-effort, beta".

- **Measured.** Both were durable: after a SIGKILL (an instant, unblockable kill of a process), 10 of 10 cases closed with 0 duplicate effects. But (b)'s model calls bypass SCIA's router, so the spend cap isn't checked before each call, and cost shows only through a callback added for the test.
- **Decision.** The Developer accepted (a) on 2026-12-08: SCIA's own LiteLLM Activities.
- **What would change it.** Triage grows into a real multi-step agent with tools and many turns; the integration lets SCIA's router serve its model calls; or the LiteLLM adapter leaves beta.

## B2. Model choice: not run

Choosing a model for triage (bake-off B2) was **deferred with the routing backlog**: SCIA uses one model until model evals are done (decision D5). So there is no B2 memo. The plan lists what B2 must measure: accuracy, sensitivity and specificity per group, parse failures, cost per case, and speed ([plan, Part D](../plans/durable-workflows.md#part-d-later-phases-not-part-of-the-unattended-run)).
