# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Call the model named in config/models.yaml and log each call to data/router.db (R9, ADR-006).

Spec: docs/specs/router.md. The log holds counts, time and cost, never the prompt or the reply.
Containers, E1 changes 3 and 5 (docs/specs/containerize-phase1.md): LiteLLM settings at
start-up (hints M1a-M1c; M1d is in scia/web/app.py) and a model call timeout (T1a-T1b).
"""

import json
import logging
import os
import random
import sqlite3
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import litellm
import litellm._logging
import yaml

from scia.router.spend import PostgresSpendLedger, SpendLedger
from scia.store.db import Target, connect, init_postgres, is_postgres

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    time          TEXT NOT NULL,
    request_id    TEXT NOT NULL,
    model_alias   TEXT NOT NULL,
    model         TEXT NOT NULL,
    input_tokens  INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    seconds       REAL NOT NULL,
    cost_usd      REAL NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('ok', 'error')),
    error_type    TEXT
);
"""

MODEL_KEYS = ("litellm_name", "input_per_million", "output_per_million", "max_tokens")

# E1 change 3.
LITELLM_LOG_VAR = "LITELLM_LOG"
LITELLM_FLAGS = ("redact_messages_in_exceptions", "turn_off_message_logging", "suppress_debug_info")
LITELLM_LOGGERS = ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy")


@dataclass(frozen=True)
class ModelConfig:
    """One entry under models: in config/models.yaml."""

    alias: str
    litellm_name: str
    input_per_million: float
    output_per_million: float
    max_tokens: int
    provider: str | None = None  # amendment 1: pin one OpenRouter provider
    fee_percent: float = 0.0     # amendment 1: OpenRouter's fee on top of the price
    timeout_seconds: float | None = None  # E1 change 5: None means LiteLLM's default


@dataclass(frozen=True)
class RouterConfig:
    """The whole config file: the default alias and every model by alias."""

    default: str
    models: Mapping[str, ModelConfig]


@dataclass(frozen=True)
class ToolCall:
    """One tool call the model asked for."""

    id: str
    name: str
    arguments: dict[str, object]


@dataclass(frozen=True)
class ModelReply:
    """What call_model hands back to the agent loop."""

    text: str | None
    tool_calls: tuple[ToolCall, ...]
    stop_reason: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    seconds: float


def is_openrouter(model: ModelConfig) -> bool:
    """Amendment 1: True when the LiteLLM name starts with "openrouter/"."""
    # A1a. Return model.litellm_name.startswith("openrouter/").
    return model.litellm_name.startswith("openrouter/")


def api_key_env(model: ModelConfig) -> str:
    """Amendment 1: the environment variable LiteLLM reads for this model."""
    # A1b. "OPENROUTER_API_KEY" if is_openrouter(model), else "ANTHROPIC_API_KEY".
    return "OPENROUTER_API_KEY" if is_openrouter(model) else "ANTHROPIC_API_KEY"


def configure_litellm(environ: Mapping[str, str]) -> None:
    """Turn on LiteLLM's redaction switches, refuse LITELLM_LOG=DEBUG, and remove LiteLLM's
    own stderr handler (E1 change 3). Called first thing in create_app."""
    # M1a. value = environ.get(LITELLM_LOG_VAR, ""). If value.strip().upper() == "DEBUG",
    #      raise RuntimeError with a message that names LITELLM_LOG and says debug logging
    #      prints every prompt. Do this before changing anything.
    value = environ.get(LITELLM_LOG_VAR, "")
    if value.strip().upper() == "DEBUG":  # strip() drops spaces, so " debug " counts too
        raise RuntimeError(
            f"{LITELLM_LOG_VAR} must not be DEBUG: debug logging prints every prompt."
        )
    # M1b. For each name in LITELLM_FLAGS: setattr(litellm, name, True).
    #      setattr(obj, "name", value) is obj.name = value, with the name as text.
    for name in LITELLM_FLAGS:
        setattr(litellm, name, True)
    # M1c. For each name in LITELLM_LOGGERS: logger = logging.getLogger(name), then
    #      logger.removeHandler(litellm._logging.handler). removeHandler does nothing if
    #      the handler isn't there, and leaves every other handler.
    for name in LITELLM_LOGGERS:
        logging.getLogger(name).removeHandler(litellm._logging.handler)


def load_router_config(path: Path) -> RouterConfig:
    """Read and check the YAML file. Raise ValueError on a broken file."""
    # 1a. Read the file with yaml.safe_load. A missing file or bad YAML is a ValueError.
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as error:
        raise ValueError(f"Cannot read model config {path}: {error}") from error
    models_data = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models_data, dict) or not models_data:
        raise ValueError(f"{path}: needs a default and at least one model under models")

    models: dict[str, ModelConfig] = {}
    for alias, entry in models_data.items():
        # 1b. Every key in MODEL_KEYS is there.
        if not isinstance(entry, dict) or not set(MODEL_KEYS) <= set(entry):
            raise ValueError(f"{path}: model {alias} needs the keys {', '.join(MODEL_KEYS)}")

        # 1c. Prices are numbers >= 0; max_tokens is a whole number > 0. A bool is neither.
        for key in ("input_per_million", "output_per_million"):
            price = entry[key]
            if isinstance(price, bool) or not isinstance(price, int | float) or price < 0:
                raise ValueError(f"{path}: model {alias}: {key} must be a number >= 0")
        max_tokens = entry["max_tokens"]
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise ValueError(f"{path}: model {alias}: max_tokens must be a whole number > 0")

        # Amendment 1: the optional provider (non-empty text) and fee_percent (a number >= 0).
        provider = entry.get("provider")
        if provider is not None and (not isinstance(provider, str) or not provider.strip()):
            raise ValueError(f"{path}: model {alias}: provider must be non-empty text")
        fee = entry.get("fee_percent", 0.0)
        if isinstance(fee, bool) or not isinstance(fee, int | float) or fee < 0:
            raise ValueError(f"{path}: model {alias}: fee_percent must be a number >= 0")

        # T1a (E1 change 5). timeout = entry.get("timeout_seconds"). If it is not None, it
        #      must be a number > 0 and not a bool, the same way as fee above; otherwise
        #      raise ValueError naming timeout_seconds. Pass
        #      timeout_seconds=float(timeout) if timeout is not None else None in 1d.
        timeout = entry.get("timeout_seconds")
        if timeout is not None and (
            isinstance(timeout, bool) or not isinstance(timeout, int | float) or timeout <= 0
        ):
            raise ValueError(f"{path}: model {alias}: timeout_seconds must be a number > 0")
        # 1d. Build a ModelConfig for it.
        models[alias] = ModelConfig(
            alias=alias,
            litellm_name=str(entry["litellm_name"]),
            input_per_million=float(entry["input_per_million"]),
            output_per_million=float(entry["output_per_million"]),
            max_tokens=max_tokens,
            provider=provider,
            fee_percent=float(fee),
            timeout_seconds=float(timeout) if timeout is not None else None,
        )

    # 1e. The default alias is one of the models.
    default = data.get("default")
    if default not in models:
        raise ValueError(f"{path}: default {default!r} is not one of the models")

    # 1f. Return the RouterConfig.
    return RouterConfig(default=default, models=models)


def cost_usd(model: ModelConfig, input_tokens: int, output_tokens: int) -> float:
    """Tokens times the per-million prices in the config, plus the fee (amendment 1)."""
    # 2a. input_tokens * input price / 1,000,000, plus the same for output.
    input_cost = input_tokens * model.input_per_million / 1_000_000
    output_cost = output_tokens * model.output_per_million / 1_000_000
    return (input_cost + output_cost) * (1 + model.fee_percent / 100)

def init_router_db(db_path: Target) -> None:
    """Create the file and table if missing. Never deletes old rows."""
    # P02: a Postgres URL creates every SCIA table there and stops here.
    if is_postgres(db_path):
        init_postgres(str(db_path))
        return
    db_path = Path(db_path)
    # 3a. Make the parent folder if it is missing.
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # 3b. Open, run SCHEMA, commit, close.
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()

def _write_row(db_path: Target, row: dict[str, object]) -> None:
    """Insert one row into calls, commit and close."""
    # 4a. Open, INSERT with ? parameters (named after the columns), commit, close.
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO calls (
                time, request_id, model_alias, model, input_tokens,
                output_tokens, seconds, cost_usd, status, error_type
            ) VALUES (
                :time, :request_id, :model_alias, :model, :input_tokens,
                :output_tokens, :seconds, :cost_usd, :status, :error_type
            )
            """,
            row,
        )
        conn.commit()

def _parse_reply(response: Any) -> tuple[str | None, tuple[ToolCall, ...], str, int, int]:
    """Pull text, tool calls, stop reason and token counts out of a LiteLLM response."""
    # 5a. choice = response.choices[0]; message = choice.message.
    choice = response.choices[0]
    message = choice.message
    # 5b. For each of message.tool_calls (it may be None): a ToolCall, arguments json.loads'd.
    tool_calls = tuple(
        ToolCall(
            id=call.id,
            name=call.function.name,
            arguments=json.loads(call.function.arguments or "{}"),
        )
        for call in message.tool_calls or []
    )
    # 5c. Tokens from response.usage.prompt_tokens and .completion_tokens.
    input_tokens = response.usage.prompt_tokens
    output_tokens = response.usage.completion_tokens
    # 5d. Return text, tool calls, choice.finish_reason, input tokens, output tokens.
    return message.content, tool_calls, choice.finish_reason, input_tokens, output_tokens


CHARS_PER_TOKEN_FLOOR = 2  # no tokenizer packs fewer than 2 characters per token in practice


def estimate_usd(chosen: ModelConfig, messages: list[dict[str, Any]],
                 tools: list[dict[str, Any]] | None = None) -> float:
    """The most one call can cost, before it is sent (cost spec rule 8): the input at one
    token per 2 characters of JSON, and the output at max_tokens."""
    chars = len(json.dumps(messages, default=str)) + len(json.dumps(tools or [], default=str))
    return cost_usd(chosen, -(-chars // CHARS_PER_TOKEN_FLOOR), chosen.max_tokens)


def call_model(
    config: RouterConfig,
    db_path: Path,
    request_id: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    model: str | None = None,
    complete: Callable[..., Any] = litellm.completion,
    clock: Callable[[], float] = time.perf_counter,
    spend: SpendLedger | PostgresSpendLedger | None = None,
) -> ModelReply:
    """Pick the model, call it, write one log row, return the reply. With a spend ledger
    (P05, cost-tracking spec rule 3): refuse when today is at the cap, add the cost after."""
    # 6a. Empty request_id: ValueError. Alias = model or config.default; unknown: ValueError.
    if not request_id:
        raise ValueError("request_id must not be empty")
    alias = model or config.default
    if alias not in config.models:
        raise ValueError(f"Unknown model alias {alias!r}")
    chosen = config.models[alias]
    day = SpendLedger.today()
    provider = "openrouter" if is_openrouter(chosen) else chosen.litellm_name.split("/")[0]
    hold = None
    if spend is not None:  # raises SpendCapReached before anything is sent (rules 3 and 8)
        hold = spend.reserve(day, provider, estimate_usd(chosen, messages, tools),
                             request_id=request_id, model=chosen.litellm_name)

    # 6b. Note the start time as ISO UTC text ending in Z, and start = clock().
    started_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    start = clock()

    # 6c. Build the keyword arguments: model, messages, max_tokens; add tools only if given.
    kwargs: dict[str, Any] = {
        "model": chosen.litellm_name,
        "messages": messages,
        "max_tokens": chosen.max_tokens,
    }
    if tools:
        kwargs["tools"] = tools
    # T1b (E1 change 5). If chosen.timeout_seconds is not None:
    #      kwargs["timeout"] = chosen.timeout_seconds. Unset: send no timeout key at all.
    if chosen.timeout_seconds is not None:
        kwargs["timeout"] = chosen.timeout_seconds
    # Amendment 1: a pinned OpenRouter provider, with no fallback to another one.
    if chosen.provider:
        kwargs["extra_body"] = {"provider": {"order": [chosen.provider], "allow_fallbacks": False}}

    # The four columns every row shares, ok or error.
    row: dict[str, object] = {
        "time": started_at,
        "request_id": request_id,
        "model_alias": alias,
        "model": chosen.litellm_name,
    }

    # 6d. try: response = complete(**kwargs).
    try:
        response = complete(**kwargs)
    # 6e. except: seconds = clock() - start; write an error row (0 tokens, 0 cost,
    #     type(exc).__name__); then raise again with a bare `raise`.
    except Exception as error:
        _write_row(db_path, row | {
            "input_tokens": 0,
            "output_tokens": 0,
            "seconds": clock() - start,
            "cost_usd": 0.0,
            "status": "error",
            "error_type": type(error).__name__,
        })
        if spend is not None:
            spend.release(hold)
        raise

    # 6f. seconds = clock() - start; parse the reply; work out the cost.
    seconds = clock() - start
    text, tool_calls, stop_reason, input_tokens, output_tokens = _parse_reply(response)
    cost = cost_usd(chosen, input_tokens, output_tokens)
    if spend is not None:
        spend.settle(hold, cost)

    # 6g. Write the ok row, then return the ModelReply.
    _write_row(db_path, row | {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "seconds": seconds,
        "cost_usd": cost,
        "status": "ok",
        "error_type": None,
    })
    return ModelReply(
        text=text,
        tool_calls=tool_calls,
        stop_reason=stop_reason,
        model=chosen.litellm_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        seconds=seconds,
    )


def calls_for_request(db_path: Target, request_id: str) -> list[dict[str, object]]:
    """Every log row for one request ID, oldest first."""
    # 7a. SELECT * ... WHERE request_id = ? ORDER BY id.
    with connect(db_path) as conn:
        # 7b. Each row as a dict keyed by column name.
        return conn.fetch_dicts(
            "SELECT * FROM calls WHERE request_id = ? ORDER BY id", (request_id,)
        )


# --- The fake model for drills (plan rule A4, D13) --------------------------------------

FAKE_ANSWER = "Fake model answer: no model was called (drill mode)."


CHART_SKILL = "chart-review"  # P09, chart-review spec rule 5
CHART_TOOLS = ("get_visits", "get_diagnoses", "get_medications")
CHART_WORDS = ("chart review", "pre-visit", "prepare for", "review the chart")
NO_RESULTS = "No results are available to SCIA, so pending results can't be checked here."


def _field(message: Any, key: str) -> Any:
    return message.get(key) if isinstance(message, dict) else getattr(message, key, None)


def _calls_made(messages: list[Any]) -> dict[str, str]:
    """tool_call_id -> tool name, for every tool call the model has made so far."""
    made = {}
    for m in messages:
        for call in _field(m, "tool_calls") or []:
            fn = _field(call, "function")
            made[_field(call, "id")] = _field(fn, "name")
    return made


def _text(value: Any) -> str:
    return str(value.get("untrusted_text", "")) if isinstance(value, dict) else str(value or "")


def _chart_review_answer(results: dict[str, Any]) -> str:
    """The four sections, from tool results only, each line citing tool and date."""
    def day(row: dict[str, Any], key: str = "START") -> str:
        return str(row.get(key) or "")[:10]

    def section(tool: str, heading: str, rows_to_lines: Callable[[list], list[str]]) -> list:
        result = results.get(tool) or {}
        if result.get("decision") != "allow":
            who = " or ".join(result.get("who_can") or []) or "someone with access"
            return [f"**{heading}**", f"- I can't share this; {who} can. [{tool}]"]
        rows = result.get("rows") or []
        return [f"**{heading}**", *(rows_to_lines(rows) or [f"- None in the record. [{tool}]"])]

    def visits(rows: list) -> list[str]:
        return [f"- {day(r)}: {r.get('ENCOUNTERCLASS', '')}, {_text(r.get('DESCRIPTION'))}"
                + (f", for {_text(r.get('REASONDESCRIPTION'))}" if r.get("REASONDESCRIPTION")
                   else "") + f" [get_visits, {day(r)}]" for r in rows[:3]]

    def active(tool: str) -> Callable[[list], list[str]]:
        def lines(rows: list) -> list[str]:
            out = [f"- {_text(r.get('DESCRIPTION'))}, since {day(r)} [{tool}, {day(r)}]"
                   for r in rows if not r.get("STOP")]
            out += [f"- Ended: {_text(r.get('DESCRIPTION'))}, {day(r)} to {day(r, 'STOP')}"
                    f" [{tool}, {day(r, 'STOP')}]" for r in rows if r.get("STOP")]
            return out
        return lines

    lines = ["Pre-visit chart review (fake model: built from tool results, drill mode)."]
    lines += section("get_visits", "Recent visits", visits)
    lines += section("get_diagnoses", "Active problems", active("get_diagnoses"))
    lines += section("get_medications", "Current medications", active("get_medications"))
    lines += ["**Pending results**", f"- {NO_RESULTS}",
              "Sources: " + ", ".join(t for t in CHART_TOOLS if t in results) + "."]
    return "\n".join(lines)


FAKE_DELAY_VAR = "SCIA_FAKE_MODEL_DELAY_S"


def fake_completion(**kwargs: Any) -> Any:
    """A stand-in for litellm.completion built on LiteLLM's mock responses: nothing leaves
    the machine and no key is used. First call: ask for the first patient tool offered.
    Once a tool result is in the messages, or when no tool is offered: a fixed answer.
    P09: a question asking for a chart review loads that skill and follows it."""
    # Chat-load spec, rule B3: SCIA_FAKE_MODEL_DELAY_S gives each call a mean delay
    # (0.5 to 1.5 times it), so load-run latency is not flat. Unset: no wait.
    delay = float(os.environ.get(FAKE_DELAY_VAR, "") or 0)
    if delay > 0:
        time.sleep(delay * random.uniform(0.5, 1.5))
    messages = kwargs["messages"]
    offered = [t["function"]["name"] for t in kwargs.get("tools") or []]
    tool_names = [n for n in offered if n != "load_skill"]
    made = _calls_made(messages)
    question = next((str(_field(m, "content") or "") for m in messages
                     if _field(m, "role") == "user"), "").lower()
    if "load_skill" in offered and any(w in question for w in CHART_WORDS):
        if "load_skill" not in made.values():
            return litellm.completion(model=kwargs["model"], messages=messages, mock_tool_calls=[
                {"id": "call_fake_skill", "type": "function", "function": {
                    "name": "load_skill", "arguments": json.dumps({"name": CHART_SKILL})}}])
        missing = [t for t in CHART_TOOLS if t in offered and t not in made.values()]
        if missing:
            return litellm.completion(model=kwargs["model"], messages=messages, mock_tool_calls=[
                {"id": f"call_fake_{t}", "type": "function",
                 "function": {"name": t, "arguments": "{}"}} for t in missing])
        results = {made[_field(m, "tool_call_id")]: json.loads(_field(m, "content"))
                   for m in messages if _field(m, "role") == "tool"
                   and made.get(_field(m, "tool_call_id")) in CHART_TOOLS}
        return litellm.completion(model=kwargs["model"], messages=messages,
                                  mock_response=_chart_review_answer(results))
    asked_already = any(_field(m, "role") == "tool" for m in messages)
    if tool_names and not asked_already:
        call = {"id": "call_fake_1", "type": "function",
                "function": {"name": tool_names[0], "arguments": "{}"}}
        return litellm.completion(model=kwargs["model"], messages=messages,
                                  mock_tool_calls=[call])
    return litellm.completion(model=kwargs["model"], messages=messages, mock_response=FAKE_ANSWER)
