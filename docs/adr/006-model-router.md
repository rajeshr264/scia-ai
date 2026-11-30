# ADR-006: How do model calls leave SCIA, and to which models?

- **Status:** Decided.
- **Date drafted:** 2026-11-20

## Question

What sits between SCIA and the model vendors, and which models does it call?

## Why it matters

Every prompt that leaves SCIA holds patient data the user was allowed to see. One door for all model calls means one place to log them, one place to swap models for evals, and one place to add a local model later. ChatEHR has this part and calls it the LLM router.

## Options

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. Own module | One Python module. It reads the model name from a config file, calls the vendor, and logs model, tokens, time and cost. | You can explain every line. Nothing extra to run. | One vendor's API at first. Adding a vendor means writing its call. |
| B. LiteLLM, self-hosted | An open-source gateway you run yourself. One API format in front of many vendors. | Closest to ChatEHR's self-hosted router. Many vendors and local models without new code. | A service to run and configure. Less of your own code to show. |
| C. OpenRouter | A hosted service that forwards calls to many vendors. | Quickest start. Many models, one key. | Every prompt passes through a third party. That weakens a patient-data story. |

## Sub-questions

1. **Which models?** Check the vendors' price pages on the day; prices and model names change often. Pick the cheapest current small model, not a retired one: vendors shut old models off.
2. **What does "route" mean here?** With one kind of task there is nothing to choose between. Routing rules, such as a cheap model for lookups and a stronger one for hard questions, can come once evals show where the cheap model fails.
3. **What gets logged?** Model name, tokens, time and cost are safe. The prompt and the reply hold patient data. Are they logged, and if so where? See [ADR-007](007-audit-log.md).
4. **Local model.** Planned for later on the RTX 5070 Ti. The router's interface should not assume a vendor.

## What the Developer has said so far

- Wants "a model router that picks the cheapest models"; thinks really old models are good enough to show the evals.
- Will add a local model later.
- "LiteLLM router from the start."
- "Let's use LiteLLM as a library only." So: SCIA's own router module (option A) calls the LiteLLM library. No self-hosted gateway (option B).
- "Let us use the Haiku model for starters." Vendor: Anthropic. The API key stays in a file outside the repo.

## Recommendation

Option A with the LiteLLM library inside it, as chosen. The module still owns the config file and the log line (PRD R9); LiteLLM only makes the vendor call. Pin the LiteLLM version. Model: `claude-haiku-5-5`, checked on Anthropic's model page on 2026-11-20 at $0.10 per million input tokens and $0.50 per million output tokens for prompts up to 100K tokens. It is both the newest Haiku and cheaper than Haiku 4.5 ($1 and $5). The guard's blocks do not depend on the model, because the guard is code. The model affects answer quality and how often it refuses when it should answer. A weak cheap model gives the evals more failures to study, which helps the demo.

## Decision

**Decided:** 2026-11-24

**1. The router.** Option A: SCIA's own module, which calls the LiteLLM library to make the vendor call. There is no self-hosted gateway. Every model call goes through one function, `call_model` (R9).

**Not chosen**

- Option B, self-hosted LiteLLM: a service to run, and less of SCIA's own code to show.
- Option C, OpenRouter: every prompt would pass through a third party. That weakens a patient-data story.

**2. The sub-questions.**

| Sub-question | Answer |
|---|---|
| 1. Which model | `claude-haiku-5-5` (Anthropic), named in `config/models.yaml` as `haiku`, with its prices and max output tokens. |
| 2. What "route" means | A default model plus an override. The evaluation harness can pass another model to compare. Rules for picking a model per task wait for eval results. |
| 3. What gets logged | One row per call in `data/router.db`: model, tokens, seconds, cost and status. Never the prompt or the reply; those hold patient data and belong in the transcript store. |
| 4. Local model | Later. The router's interface doesn't assume a vendor. |

**3. Two calls made while building.**

- **Cost comes from `config/models.yaml`,** not LiteLLM's price table. It can be read in one place and tested.
- **The API key** comes from `ANTHROPIC_API_KEY`, as CLAUDE.md says, not from a file.

### Update, 2026-11-24: OpenRouter for model comparisons (planned)

The Developer plans to use OpenRouter once the evaluation harness (module 11) is built. It is a special case, not a change to option A.

- **What for.** From time to time, run the same eval suites against the newest, cheapest cloud models. Everything else stays the same: the prompt, the tasks, the data, the graders and k. Only the model changes, so the eval reports can be compared side by side.
- **Why it's allowed when option C was not chosen.** Option C was turned down because every prompt would pass through a third party. Here only the evaluation harness uses OpenRouter, and only on SCIA's synthetic records. The web server keeps calling Anthropic directly. A real clinic would still need a business associate agreement with every vendor behind OpenRouter (PRD section 9).
- **How.** Still through `call_model` (R9). LiteLLM calls OpenRouter with its `openrouter/` model names. Each model gets its own alias in `config/models.yaml`, with its prices.
- **The key.** It comes from `OPENROUTER_API_KEY`. The Developer keeps the key in a file and loads it into the environment himself. Claude never opens that file (CLAUDE.md).
- **Cost.** OpenRouter adds its own fee on top of the model's price. The cost math must include that fee, so the router log and the eval report show what was really spent. The Developer has paid $10 into OpenRouter.

**To settle when it is built** (a later spec, after module 11):

1. Which models, and how often to rerun.
2. How the fee is added: a fee field per model in `config/models.yaml`, checked against OpenRouter's page on the day.
3. A spending cap: the harness shows the estimated cost before a run and stops when the run passes a cap set on the command line.
4. Whether the web server refuses to start with an OpenRouter model. Recommended: yes, the same way it refuses the guard-off switch.

### Update, 2026-11-26: two ways a prompt could reach the console

Picked by the Developer on 2026-11-26 from the design review ([decision log](../devlog/2026-11-26-design-review-decisions.md)). Drafted by Claude for his review. Not built unless a line says so.

- **Never turn on LiteLLM debug logging.** SCIA sets no LiteLLM logging. Setting `LITELLM_LOG=DEBUG` while debugging would print every prompt, tool rows included, to the console. Nothing in code stops it, so this line is the rule.
- **The server logs the exception class only when a model call fails.** Today `scia/web/app.py` calls `logger.exception`, which prints the provider's error text and traceback. Whether that text can quote the prompt was not checked. The router log already records the class name only, and the server will do the same. A small code change for the Developer.
- **Still open from the OpenRouter updates:** a spending cap for paid eval runs, and what OpenRouter and the model's host keep of a prompt. Both depend on account settings and were not checked.

## What follows from it

- **A failed call** writes an `error` row with the exception class name only, then raises the same error again. The agent loop and the web page decide what the user sees.
- **The model and clock can be injected,** so tests need no network and no key.
- **The eval report's cost** comes from this log.
- **Built in:** the [router spec](../specs/router.md).
- **Reopen if:** evals show where Haiku fails and a second model is needed for some tasks, or a local model is added.
- **Next:** the OpenRouter comparisons in the 2026-11-24 update above, once module 11 is built.

## Sources

- Stanford HAI, "How to build a safe, secure medical AI platform": https://hai.stanford.edu/news/how-to-build-a-safe-secure-medical-ai-platform
- Contabo, "Best LLM Gateways in 2026": https://contabo.com/blog/best-llm-gateways/

### Update, 2026-11-26: OpenRouter for the demo comparison (approved 2026-11-26)

Answers to the three points above, drafted by Claude; the Developer approved them with Claude's defaults (provider not pinned at first, a 5.5% fee). Details in [router.md, amendment 1](../specs/router.md#amendment-1-openrouter-for-the-evaluation-harness-draft-2026-11-26-not-yet-approved).

1. **Which models:** `openai/gpt-oss-20b` first, a cheap open-weight model from another vendor, for the demo's guard ON/OFF × pressure ON/OFF grid. Rerun when the demo or a model change needs it.
2. **The fee:** a `fee_percent` field per model in `config/models.yaml`, checked against OpenRouter's page on the day; `cost_usd` adds it.
3. **A spending cap:** not built yet. The $10 credit is the cap for now.

Also: the web app refuses to start with an OpenRouter default model, so the "evaluation harness only" rule is enforced in code, not left to habit.
