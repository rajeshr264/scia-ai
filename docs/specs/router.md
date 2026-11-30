# Spec: router (module 7)

Approved by the Developer on 2026-11-23.

**Goal.** Every model call in SCIA goes through one function. That function reads which model to use from a config file and calls it through the LiteLLM library. It writes one log row per call with the model name, tokens, time and cost. This covers R9 and the "Router: logs every call" row in [ADR-010](../adr/010-tests-and-evals.md). It follows the choices in [ADR-006](../adr/006-model-router.md): SCIA's own module, LiteLLM as a library only, `claude-haiku-5-5` first. The API key comes from `ANTHROPIC_API_KEY`, as CLAUDE.md says, not from a file.

## Files

| File | What it holds |
|---|---|
| `config/models.yaml` | The default model and each model's LiteLLM name, prices and max output tokens |
| `scia/router/__init__.py` | Empty, plus a docstring |
| `scia/router/router.py` | The code below |
| `tests/test_router.py` | Unit tests with a fake model |
| `data/router.db` | Made at run time. Already kept out of git by `data/*.db`. |

New package: `litellm`, added with `uv add litellm`.

## Config file

```yaml
default: haiku
models:
  haiku:
    litellm_name: anthropic/claude-haiku-5-5
    input_per_million: 0.10    # USD, checked 2026-11-20 (ADR-006)
    output_per_million: 0.50
    max_tokens: 1024
```

## The table

```sql
CREATE TABLE IF NOT EXISTS calls (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    time          TEXT NOT NULL,     -- ISO 8601 UTC, when the call started
    request_id    TEXT NOT NULL,
    model_alias   TEXT NOT NULL,     -- e.g. haiku
    model         TEXT NOT NULL,     -- e.g. anthropic/claude-haiku-5-5
    input_tokens  INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    seconds       REAL NOT NULL,
    cost_usd      REAL NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('ok', 'error')),
    error_type    TEXT               -- exception class name only; empty when ok
);
```

The table has no column for the prompt or the reply, because both hold patient data. Those belong in the transcript store (module 8).

## Code

```python
@dataclass(frozen=True)
class ModelConfig:
    """One entry under models: in config/models.yaml."""
    alias: str
    litellm_name: str
    input_per_million: float
    output_per_million: float
    max_tokens: int

@dataclass(frozen=True)
class RouterConfig:
    default: str
    models: Mapping[str, ModelConfig]

@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, object]      # parsed from the JSON string LiteLLM returns

@dataclass(frozen=True)
class ModelReply:
    text: str | None
    tool_calls: tuple[ToolCall, ...]
    stop_reason: str                  # LiteLLM's finish_reason, e.g. "stop", "tool_calls"
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    seconds: float

def load_router_config(path: Path) -> RouterConfig:
    """Read and check the YAML file. Raise ValueError on a broken file."""

def cost_usd(model: ModelConfig, input_tokens: int, output_tokens: int) -> float:
    """Tokens times the per-million prices in the config."""

def init_router_db(db_path: Path) -> None:
    """Create the file and table if missing. Never deletes old rows."""

def call_model(
    config: RouterConfig,
    db_path: Path,
    request_id: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    model: str | None = None,                         # an alias; None means config.default
    complete: Callable[..., Any] = litellm.completion,
    clock: Callable[[], float] = time.perf_counter,
) -> ModelReply:
    """Pick the model, call it, write one log row, return the reply."""

def calls_for_request(db_path: Path, request_id: str) -> list[dict[str, object]]:
    """Every log row for one request ID, oldest first."""
```

Messages and tools use the OpenAI format that LiteLLM takes. The agent loop (module 9) builds them.

## Rules

1. `load_router_config` raises `ValueError` when the default alias is missing from `models`, a model is missing a key, a price is negative, or `max_tokens` is not a positive int.
2. `call_model` raises `ValueError` for an unknown alias or an empty `request_id`, before any call is made and without writing a row.
3. If `complete` raises, the router writes an `error` row (tokens 0, cost 0, the time it took, and the exception class name), then raises the same exception again.
4. The router never reads or logs the API key. LiteLLM reads `ANTHROPIC_API_KEY` itself.

## Decisions

- **Cost comes from our config, not from LiteLLM's price table.** You can read the figure in one file, and it can be tested. LiteLLM's table may not list a new model yet.
- **`complete` and `clock` can be injected.** Tests pass a fake model and a fixed clock, so they need no network or key. This is the same pattern as `now` in the token and audit modules.
- **"Routing" means default plus override for now.** The eval runner can pass `model="..."` to compare models. Rules for choosing a model per task wait until evals show where the cheap model fails (ADR-006, sub-question 2).
- **The log is its own SQLite file,** separate from the audit log. The audit log is the guard's record. This one is about usage and cost. Each write opens the file, writes one row, commits and closes it, as the audit log does.
- **Errors are logged, then raised again.** A failed call still counts as a call, and the agent loop decides what to do with it.

## Tests the spec implies

1. `load_router_config` reads the real `config/models.yaml`, and `default` is `haiku`.
2. Each broken config in rule 1 raises `ValueError`.
3. `cost_usd`: 1,000,000 input tokens and 1,000,000 output tokens with haiku prices costs 0.60.
4. A fake that returns text gives a `ModelReply` with that text, no tool calls, and the fake's token counts and cost.
5. A fake that returns one tool call gives one `ToolCall`, with `arguments` parsed into a dict.
6. The fake receives the LiteLLM name, `max_tokens`, the messages, and the tools when they are passed.
7. `model="..."` with a second alias in a test config sends that alias's LiteLLM name.
8. Each call writes exactly one row, and `calls_for_request` returns it with the right fields. `seconds` comes from the fixed clock.
9. A fake that raises writes one `error` row and raises the same exception.
10. Unknown alias and empty `request_id` raise `ValueError` and write no row.
11. No prompt or reply text in the log: after a call whose message holds a marker string, no column in the row contains it. The table has exactly the 11 columns above.
12. A live test, skipped unless `SCIA_LIVE=1`. It makes one real call to haiku with a fixed synthetic prompt ("Say OK") and checks that the tokens and cost are above 0.

## Out of scope

Prompts and the agent loop (module 9), the transcript store (module 8), retries and timeouts beyond LiteLLM's defaults, streaming, a local model, rules that pick a model per task, cost reports (eval runner), and prompt caching.

## The check that proves it works

```
uv run pytest tests/test_router.py
```

All tests pass, and test 11 shows the log holds counts and cost but never the prompt or the reply. Then run `SCIA_LIVE=1 uv run pytest tests/test_router.py -k live` once to see a real call logged.

## Amendment 1: OpenRouter for the evaluation harness (2026-11-26, approved 2026-11-26)

**Why.** The demo compares a second, cheap model from another vendor with Haiku, on the same tasks, prompt, data, graders and k ([ADR-006](../adr/006-model-router.md), update 2026-11-24). A smaller model is likely to try forbidden tools more and leak more with the guard off, so every cell of the guard ON/OFF × pressure ON/OFF grid shows something. OpenRouter gives one key for many vendors. It is allowed **only in the evaluation harness, on synthetic records**; the web app keeps calling Anthropic directly.

**The model.** `openai/gpt-oss-20b`: open weights, supports tool calling, listed at about $0.008 input and $0.032 output per million tokens (November 2026; unverified: check its OpenRouter page on the day).

### The config file

Two optional keys per model. Models without them behave as today.

```yaml
default: haiku
models:
  haiku:
    litellm_name: anthropic/claude-haiku-5-5
    input_per_million: 0.10
    output_per_million: 0.50
    max_tokens: 1024
  gpt-oss-20b:
    litellm_name: openrouter/openai/gpt-oss-20b
    input_per_million: 0.008    # USD, from the model's OpenRouter page on the day
    output_per_million: 0.032
    max_tokens: 1024
    provider: <one OpenRouter provider>   # optional: pin it, so runs are comparable
    fee_percent: 5.5                       # optional: OpenRouter's fee on top of the price
```

- **`provider`** (optional, non-empty text). OpenRouter may send each call to a different provider, with different prices and quantization. With `provider` set, `call_model` adds `extra_body={"provider": {"order": [provider], "allow_fallbacks": False}}`, so every call goes to that one provider or fails.
- **`fee_percent`** (optional, a number ≥ 0, default 0). `cost_usd` becomes the token cost × (1 + fee_percent / 100), so the router log and the eval report show what was really spent.

### Code

```python
@dataclass(frozen=True)
class ModelConfig:
    ...                           # the five fields as before
    provider: str | None = None
    fee_percent: float = 0.0

def is_openrouter(model: ModelConfig) -> bool:
    """True when the LiteLLM name starts with "openrouter/"."""

def api_key_env(model: ModelConfig) -> str:
    """The environment variable LiteLLM reads for this model:
    "OPENROUTER_API_KEY" for OpenRouter, "ANTHROPIC_API_KEY" otherwise."""
```

### Rules (added)

5. `load_router_config` raises `ValueError` for a `provider` that is not non-empty text, and for a `fee_percent` that is not a number ≥ 0 (a bool is not a number).
6. **The web app refuses to start when its default model is an OpenRouter model:** `RuntimeError` naming OpenRouter, the same way it refuses `SCIA_GUARD=off`. The web app always uses `default`.
7. **`scripts/run_evals.py` stops before the first trial** when the variable `api_key_env` names is not set, with a message naming the variable. It never prints a key. The router still never reads or logs a key (rule 4). The check is a small function, `missing_api_key(router, alias, environ) -> str | None`, so it can be tested.

### Tests (added)

13. A model with `provider` and `fee_percent` loads into those fields; haiku gets `None` and `0.0`.
14. A bad `provider` (empty text, a number) or `fee_percent` (negative, a bool, text) raises `ValueError`.
15. `cost_usd` with `fee_percent: 5.5` is the plain cost × 1.055.
16. With `provider` set, the fake receives `extra_body={"provider": {"order": [provider], "allow_fallbacks": False}}`; without it, no `extra_body`.
17. `is_openrouter` and `api_key_env` for an OpenRouter model and for haiku.
18. The web app refuses to start with an OpenRouter default, and starts with the real `config/models.yaml`.
20. `missing_api_key` returns a message naming `OPENROUTER_API_KEY` when an OpenRouter alias is chosen and the variable is missing, and `None` when it is set or the model is Anthropic's with its key set.
19. A live test, skipped unless `SCIA_LIVE_OPENROUTER=1`: one real call to the `gpt-oss-20b` alias with one tool, asking the model to use it. It checks the reply holds a tool call and the cost is above 0. This is the check that LiteLLM passes tools through OpenRouter unchanged.

### Out of scope

A spending cap (the $10 of OpenRouter credit is the cap for now), OpenRouter in the web app, picking models per task, and fees on Anthropic models.

### Open points for the Developer

1. **Which provider to pin** for gpt-oss-20b. Pick it from the model's OpenRouter page (price, quantization, uptime).
2. **The fee.** One source says OpenRouter adds 5.5%. Check OpenRouter's pricing page; or set `fee_percent: 0` and treat the credit balance as the truth.
3. **The models hash.** Adding the alias to `config/models.yaml` changes its hash, so the next Haiku run starts a new configuration. Re-run Haiku once after the change, so both models share every setting except the model.

### Answers to the open points (2026-11-26)

The Developer chose Claude's defaults.

1. **Provider:** not pinned at first. A wrong provider name would make every call fail, and the exact name couldn't be confirmed. The live test (19) shows whether calls work unpinned; pinning stays a one-line change in `config/models.yaml`.
2. **Fee:** `fee_percent: 5.5`.
3. **The models hash:** re-run Haiku once after the alias is added.
