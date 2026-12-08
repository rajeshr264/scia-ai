# Should triage's model calls run through a GA agent framework on Temporal, or stay as SCIA's own LiteLLM Activities?
Status: Awaiting Developer decision
Provisional default: (a) SCIA's own LiteLLM Activities through the router, used by later phases until decided

Bake-off B4 of the [durable workflows plan](../../plans/durable-workflows.md) (P08), decision D7. Decision record: [ADR-009](../../adr/009-temporal.md). Written by Claude on 2026-12-08.

## Options

- **(a) SCIA's own Activities.** What runs today. Each model call is a Temporal Activity that calls SCIA's router. The router checks the spend cap before the call, picks the model, logs the call and its cost, and settles the spend ledger.
- **(b) The OpenAI Agents SDK with Temporal's integration**, `temporalio-openai-agents` 2.0.0. Its PyPI page says "Release stage: Generally Available" ([pypi.org/project/temporalio-openai-agents](https://pypi.org/project/temporalio-openai-agents/), version 2.0.0, accessed 2026-12-08).
  - The plugin runs each agent's model call as a Temporal Activity.
  - **Gate question: can its model calls go through LiteLLM?** Yes, per the Agents SDK's docs, through `LitellmProvider` / `LitellmModel` (extra `openai-agents[litellm]`). The same docs call that adapter "best-effort, beta": "LiteLLM support is included on a best-effort, beta basis" ([Agents SDK Models page, LiteLLM section](https://openai.github.io/openai-agents-python/models/#litellm), accessed 2026-12-08).
  - So B4 went past the gate and built the triage steps on it ([prototype](../../../prototypes/b4-agent-framework/README.md)).

## How we measured (setup, sample size, seed, cost spent)

- **Setup:** laptop k3s, the same Temporal server, Postgres and payload codec as SCIA. One B4 worker on the laptop, fake model with a 2 s delay per call.
- **Run:** `b4c`, 2026-12-08, 10 model cases picked with seed 7 ([report](../../devlog/b4-runs/b4c/report.json)). The worker's process group got SIGKILL 0.8 s into the run, while model calls were running, then the worker restarted. After the kill, no worker process was left.
- **Versions:** temporalio-openai-agents 2.0.0, openai-agents 0.24.0, litellm 1.110.2, now pinned in the prototype's [`requirements.txt`](../../../prototypes/b4-agent-framework/requirements.txt). No commit or image ID was recorded for run b4c; run reports record both from now on.
- **Lines of code:** one rule for both options ([`prototypes/loc.py`](../../../prototypes/loc.py)).
- **Cost spent:** $0.

## Results (table of metrics per option)

| Metric | (a) SCIA's own Activities | (b) Agents SDK on Temporal |
|---|---|---|
| Model calls go through LiteLLM | yes, through SCIA's router | yes, through `LitellmModel` (beta adapter) |
| Cost visible per call | yes: the router log, every call, with its request ID | **only through code we add**: a LiteLLM callback writes a row per call that returned. The SDK's own usage has tokens, not cost |
| Spend cap checked before each call (shared ledger, T0) | yes | no: the calls bypass SCIA's router |
| Calls cut off by a kill | the ledger row stays reserved at its worst-case cost, so the cap still counts it; the try shows in Temporal history | not in any SCIA log: the callback fires only on success; the try shows in Temporal history |
| Cases closed, duplicate effects, after the SIGKILL | P07 scenario 01 (run m3m): 10 of 10, 0 duplicates | 10 of 10, 0 duplicates |
| Model calls repeated after the SIGKILL | 5 (scenario 01: one of two pods killed) | 10 (one worker, all 10 triage calls were running) |
| Completed calls repeated | 0 | 0 |
| Lines of code | not compared like for like (see below) | 142 (worker 94, workflow 48) |

**About lines of code.** B4 covers only the steps up to the first notice. It reuses SCIA's activities for everything except the two model calls, and has no human wait. So 142 lines can't be set against the 317 of SCIA's full workflow and worker. B4 saves very little: the two model calls are a few lines in either option. In exchange it adds a plugin, a model provider and a cost callback.

## What the numbers mean (plain words, 5 lines max)

1. The framework is durable in the same way: a kill repeats only the calls that were cut off, and nothing is written twice.
2. Its model calls skip SCIA's router. So the spend cap, the router log and the model choice are not applied to them, and R9 ("all model calls go through the router") breaks unless we add hooks.
3. Cost per call shows only with a callback we write. Even then, calls cut off by a crash go unrecorded.
4. The LiteLLM path is labeled beta by the SDK. In our first try, a wrong model prefix failed as a non-retryable 400.

## Recommendation and why

Keep **(a)**, SCIA's own LiteLLM Activities (D7 as written).
- B4 shows the framework could run SCIA's two triage calls durably.
- But it saves almost no code.
- And it takes away what SCIA counts on: one router, the spend cap checked before each call, and cost logged for every call.

## What would change this decision

- Triage grows into a real multi-step agent, with tools, handoffs and many turns, where the SDK's loop saves real code.
- The integration routes model calls through a caller-supplied client or hook that SCIA's router can serve, so the cap and the log stay in one place.
- The SDK's LiteLLM adapter leaves beta.

## Cost to undo if we pick wrong

Low. The two model calls are isolated steps in either option. Moving between them changes the two calls, the worker's plugin setup and the logging. The other steps, the guard and the human wait stay the same.
