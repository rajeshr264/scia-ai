# Spec: bake-off B2, model choice for the triage and parse steps

- **Status:** Approved by the Developer on 2026-12-08. Written by Claude at the Developer's request.
- **Serves:** the [durable workflows plan](../plans/durable-workflows.md), Part D ("Model evals and routing"); decision D5 (one model until model evals are done); [ADR-016](../adr/016-cost-per-case.md) (routing stays Proposed until B2).
- **Builds on:** B3's runner and analysis ([B3 memo](../decisions/memos/b3-rules-before-models.md)): the same 200 labeled cases, the same groups, the same Wilson intervals.

## Question

Which model should run triage's two model steps, the triage call and the parse call? Measured on option (a), the rule screen and then the model, which the Developer accepted provisionally. That means 164 of the 200 cases reach the model.

## Why now

The B3 paid runs ([devlog](../devlog/2026-12-08-m5-paid-runs.md)) found something the fake model couldn't show. The parse step failed 2 to 11 times per run in option (a), and each failure silently became Maybe. The longest parse reply was 350 tokens against a 1,024 limit, so the replies were not cut off. The likely cause is the model wrapping its JSON in a code fence or adding text around it, which the strict `json.loads` rejects. If so, that is a parser problem, not a model problem. B2 must measure the shape of the failures first, or it will score models on how well they please one strict parser.

## Files

| File | What it holds |
|---|---|
| `scia/triage/rules.py` | `reply_shape(text: str \| None) -> str`: one of `json`, `fenced_json`, `json_with_prose`, `not_json`, `empty`. The text itself is never returned or stored |
| `scia/router/router.py` | Router amendment 2: a model entry may name `api_base_env: SCIA_LOCAL_LLM_BASE`. Its calls go to that base URL with no API key, priced at 0. Like OpenRouter models, it may not be the web app's default |
| `config/models.yaml` | New aliases (rule 3). Thinking variants are their own aliases, for example `haiku-think` |
| `prototypes/b2-model-choice/run_b2.py` | `--run-id`, `--models a,b,c`, `--real`, `--runs 3`, `--estimate-from <fake run>`. Option (a) only. One report per run, with `reply_shape` counts per model |
| `prototypes/b2-model-choice/analyze_b2.py` | `main(run_ids) -> str`: per model and group (overall, rule_beats_sick, rule_clean, clean, single, traps): accuracy, sensitivity, specificity, parse failures by shape, cost per case, and p50 and p95 latency per case. Writes `docs/devlog/b2-runs/summary.md` |
| `tests/test_b2.py` | `reply_shape`, the local-model routing, the analysis math |
| `docs/decisions/memos/b2-model-choice.md` | The memo, in the Part E format |

## Rules

1. **Same cases, same pipeline.** All 200 cases, seed 7, option (a). Rule cases end in code and make no call, so they are identical across models. They are reported, but they can't separate models.
2. **Both steps use the same model in round 1.** Mixing models per step (say, a strong model for triage and a cheap one for parse) is round 2, only for the round 1 finalists.
3. **Models, from the plan:**
   - `haiku` (Claude Haiku 5.5, the model in use), thinking off and on. The plan's "Haiku model in use" and "Haiku 5.5" are this one model;
   - `gpt-oss-20b` through OpenRouter (evaluation only, as today);
   - local models through `SCIA_LOCAL_LLM_BASE`, priced at 0. Not chosen yet, so round 1 runs without them. They join in a later run once the Developer names them and the GPU PC's server is up. Candidates from the plan: a Qwen model, MedGemma 2 26B-A4B at UD-Q3_K_XL (text only), Gemma 4 26B-A4B at the same compression (the control for medical tuning), and gpt-oss-20b. The router amendment is built and tested with the fake model in round 1, so a local run needs no new code.

   A model whose endpoint or key is missing is skipped and named in the report, not failed.
4. **MedGemma limits** (Google's HAI-DEF terms, from the plan): local evaluation only; no weights in the repo; never served from a public demo; no training on its outputs; never described as clinical use. The memo repeats them next to its numbers.
5. **Three runs per model** with new run IDs, as in B3. Spread across runs and the widest 95% Wilson interval per group.
6. **Parse failures are measured, not fixed, in round 1.** Every failed parse records its `reply_shape`. If most failures are `fenced_json` or `json_with_prose`, the memo says so and proposes a parser fix as a separate decision, because it changes the production path. Round 2 then reruns the finalists on the fixed parser.
7. **Latency** is per case: the triage call plus the parse call, from the router log's `seconds`. Report p50 and p95. Local models are timed on the GPU PC over the network, and the memo says so.
8. **Spend.** Every paid call goes through the router and the shared ledger, under the $5 daily cap. Each run is estimated first from a fake run, and no run starts if its estimate would take round 1 over its limit: $5 at most, set by the Developer on 2026-12-08. The $5 daily cap still applies, so a round that would pass it on one day waits for the next. Rough estimate, from B3's measured $0.039 for one option-(a) run on Haiku:
   - Haiku, thinking off: about $0.04 a run.
   - Haiku, thinking on: assumption, about 3 to 5 times that.
   - gpt-oss-20b through OpenRouter: under $0.01 a run.
   - Local models: $0.

   Round 1 (Haiku off and on, gpt-oss-20b, 3 runs each) should come to under $1.
9. **No patient text** in reports, logs or the memo: labels, tags, shapes, counts, tokens and seconds only.

## Out of scope

- Changing SCIA's default model, or building routing between models. That is the next step after the memo, and the Developer's decision.
- The `scia-llm-local` task queue on the GPU PC.
- Fixing the parser (rule 6 proposes it; the Developer decides).
- The chat agent's model. The eval suites already compare models for chat (`--model`).

## Answers from the Developer (2026-12-08)

1. Haiku: Claude Haiku 5.5 is the model. The plan's two Haiku options are one.
2. Local models: not chosen yet. Round 1 runs without them (rule 3).
3. Round 1 spend limit: $5 at most (rule 8).

## Check

`SCIA_FAKE_MODEL=on uv run prototypes/b2-model-choice/run_b2.py --run-id b2-fake-1 --models haiku,gpt-oss-20b` writes one report per model, with all 200 cases, `reply_shape` counts and a paid-run estimate under the limit. `uv run pytest tests/test_b2.py` passes.
