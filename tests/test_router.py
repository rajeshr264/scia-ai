# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/router/router.py. Spec: docs/specs/router.md."""

import dataclasses
import os
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest
from litellm import ModelResponse

from scia.router.router import (
    ModelConfig,
    ModelReply,
    RouterConfig,
    ToolCall,
    api_key_env,
    call_model,
    calls_for_request,
    cost_usd,
    init_router_db,
    is_openrouter,
    load_router_config,
)

REAL_CONFIG = Path(__file__).resolve().parent.parent / "config" / "models.yaml"

SPEC_COLUMNS = [
    "id", "time", "request_id", "model_alias", "model", "input_tokens",
    "output_tokens", "seconds", "cost_usd", "status", "error_type",
]

HAIKU = ModelConfig(
    alias="haiku",
    litellm_name="anthropic/claude-haiku-5-5",
    input_per_million=0.10,
    output_per_million=0.50,
    max_tokens=1024,
)
BIG = ModelConfig(
    alias="big",
    litellm_name="anthropic/some-bigger-model",
    input_per_million=1.0,
    output_per_million=5.0,
    max_tokens=2048,
)
CONFIG = RouterConfig(default="haiku", models={"haiku": HAIKU, "big": BIG})

MESSAGES = [{"role": "user", "content": "What is the latest blood pressure?"}]
TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_vitals",
        "description": "Vital signs for the picked patient.",
        "parameters": {"type": "object", "properties": {}},
    },
}]


def text_response(text: str = "It is 124/80.", prompt_tokens: int = 2000,
                  completion_tokens: int = 100) -> ModelResponse:
    """A LiteLLM response with plain text and no tool calls."""
    return ModelResponse(
        model=HAIKU.litellm_name,
        choices=[{
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": text},
        }],
        usage={
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    )


def tool_response() -> ModelResponse:
    """A LiteLLM response with one tool call and no text."""
    return ModelResponse(
        model=HAIKU.litellm_name,
        choices=[{
            "index": 0,
            "finish_reason": "tool_calls",
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "get_vitals", "arguments": '{"limit": 1}'},
                }],
            },
        }],
        usage={"prompt_tokens": 1500, "completion_tokens": 40, "total_tokens": 1540},
    )


class FakeModel:
    """Stands in for litellm.completion. Records each call's keyword arguments."""

    def __init__(self, response=None, error: Exception | None = None):
        self.response = response if response is not None else text_response()
        self.error = error
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


def fixed_clock(*readings: float):
    """A clock that returns the given readings in order."""
    values = iter(readings)
    return lambda: next(values)


@pytest.fixture
def db(tmp_path) -> Path:
    path = tmp_path / "router.db"
    init_router_db(path)
    return path


def row_count(db_path: Path) -> int:
    conn = sqlite3.connect(db_path)
    count = conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    conn.close()
    return count


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(text)
    return path


GOOD_YAML = """\
default: haiku
models:
  haiku:
    litellm_name: anthropic/claude-haiku-5-5
    input_per_million: 0.10
    output_per_million: 0.50
    max_tokens: 1024
"""


# Test 1
def test_real_config_loads_with_haiku_default():
    config = load_router_config(REAL_CONFIG)
    assert config.default == "haiku"
    # The real file adds the timeout the Developer approved on 2026-12-06 (rule J4).
    assert config.models["haiku"] == dataclasses.replace(HAIKU, timeout_seconds=30.0)


def test_good_yaml_loads(tmp_path):
    config = load_router_config(write_config(tmp_path, GOOD_YAML))
    assert config == RouterConfig(default="haiku", models={"haiku": HAIKU})


# Test 2
@pytest.mark.parametrize(
    ("label", "text"),
    [
        ("default not in models", GOOD_YAML.replace("default: haiku", "default: missing")),
        ("missing key", GOOD_YAML.replace("    max_tokens: 1024\n", "")),
        ("negative input price", GOOD_YAML.replace("input_per_million: 0.10",
                                                   "input_per_million: -0.10")),
        ("negative output price", GOOD_YAML.replace("output_per_million: 0.50",
                                                    "output_per_million: -0.50")),
        ("zero max_tokens", GOOD_YAML.replace("max_tokens: 1024", "max_tokens: 0")),
        ("text max_tokens", GOOD_YAML.replace("max_tokens: 1024", "max_tokens: lots")),
    ],
)
def test_broken_config_raises(tmp_path, label, text):
    with pytest.raises(ValueError):
        load_router_config(write_config(tmp_path, text))


# Test 3
def test_cost_for_a_million_each_way():
    assert cost_usd(HAIKU, 1_000_000, 1_000_000) == pytest.approx(0.60)


def test_cost_for_zero_tokens_is_zero():
    assert cost_usd(HAIKU, 0, 0) == 0


# Test 4
def test_text_reply(db):
    fake = FakeModel(text_response("It is 124/80.", 2000, 100))
    reply = call_model(CONFIG, db, "req-1", MESSAGES, complete=fake, clock=fixed_clock(10.0, 10.5))
    assert isinstance(reply, ModelReply)
    assert reply.text == "It is 124/80."
    assert reply.tool_calls == ()
    assert reply.stop_reason == "stop"
    assert reply.model == HAIKU.litellm_name
    assert reply.input_tokens == 2000
    assert reply.output_tokens == 100
    assert reply.cost_usd == pytest.approx(cost_usd(HAIKU, 2000, 100))
    assert reply.seconds == pytest.approx(0.5)


# Test 5
def test_tool_call_reply(db):
    fake = FakeModel(tool_response())
    reply = call_model(CONFIG, db, "req-1", MESSAGES, tools=TOOLS, complete=fake,
                       clock=fixed_clock(0.0, 1.0))
    assert reply.text is None
    assert reply.stop_reason == "tool_calls"
    assert reply.tool_calls == (ToolCall(id="call-1", name="get_vitals", arguments={"limit": 1}),)


# Test 6
def test_fake_receives_model_settings_messages_and_tools(db):
    fake = FakeModel()
    call_model(CONFIG, db, "req-1", MESSAGES, tools=TOOLS, complete=fake,
               clock=fixed_clock(0.0, 1.0))
    assert len(fake.calls) == 1
    sent = fake.calls[0]
    assert sent["model"] == HAIKU.litellm_name
    assert sent["max_tokens"] == HAIKU.max_tokens
    assert sent["messages"] == MESSAGES
    assert sent["tools"] == TOOLS


def test_no_tools_sent_when_none_given(db):
    fake = FakeModel()
    call_model(CONFIG, db, "req-1", MESSAGES, complete=fake, clock=fixed_clock(0.0, 1.0))
    assert not fake.calls[0].get("tools")


# Test 7
def test_model_override_uses_that_alias(db):
    fake = FakeModel()
    reply = call_model(CONFIG, db, "req-1", MESSAGES, model="big", complete=fake,
                       clock=fixed_clock(0.0, 1.0))
    assert fake.calls[0]["model"] == BIG.litellm_name
    assert fake.calls[0]["max_tokens"] == BIG.max_tokens
    assert reply.cost_usd == pytest.approx(cost_usd(BIG, 2000, 100))
    assert calls_for_request(db, "req-1")[0]["model_alias"] == "big"


# Test 8
def test_one_row_per_call_with_the_right_fields(db):
    fake = FakeModel(text_response(prompt_tokens=2000, completion_tokens=100))
    call_model(CONFIG, db, "req-1", MESSAGES, complete=fake, clock=fixed_clock(5.0, 7.25))
    rows = calls_for_request(db, "req-1")
    assert len(rows) == 1
    row = rows[0]
    assert row["request_id"] == "req-1"
    assert row["model_alias"] == "haiku"
    assert row["model"] == HAIKU.litellm_name
    assert row["input_tokens"] == 2000
    assert row["output_tokens"] == 100
    assert row["seconds"] == pytest.approx(2.25)
    assert row["cost_usd"] == pytest.approx(cost_usd(HAIKU, 2000, 100))
    assert row["status"] == "ok"
    assert row["error_type"] is None
    assert isinstance(row["id"], int)
    assert row["id"] > 0
    assert isinstance(row["time"], str)
    assert row["time"].endswith("Z")
    datetime.fromisoformat(row["time"])


def test_rows_for_one_request_only_oldest_first(db):
    fake = FakeModel()
    for request_id in ("req-1", "req-2", "req-1"):
        call_model(CONFIG, db, request_id, MESSAGES, complete=fake, clock=fixed_clock(0.0, 1.0))
    rows = calls_for_request(db, "req-1")
    assert len(rows) == 2
    first_id, second_id = rows[0]["id"], rows[1]["id"]
    assert isinstance(first_id, int)
    assert isinstance(second_id, int)
    assert first_id < second_id
    assert calls_for_request(db, "unknown") == []


def test_init_twice_keeps_rows(db):
    call_model(CONFIG, db, "req-1", MESSAGES, complete=FakeModel(), clock=fixed_clock(0.0, 1.0))
    init_router_db(db)
    assert row_count(db) == 1


# Test 9
def test_error_is_logged_then_raised(db):
    boom = RuntimeError("vendor is down")
    fake = FakeModel(error=boom)
    with pytest.raises(RuntimeError) as caught:
        call_model(CONFIG, db, "req-1", MESSAGES, complete=fake, clock=fixed_clock(3.0, 4.5))
    assert caught.value is boom
    rows = calls_for_request(db, "req-1")
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "error"
    assert row["error_type"] == "RuntimeError"
    assert row["input_tokens"] == 0
    assert row["output_tokens"] == 0
    assert row["cost_usd"] == 0
    assert row["seconds"] == pytest.approx(1.5)


# Test 10
def test_unknown_alias_raises_without_call_or_row(db):
    fake = FakeModel()
    with pytest.raises(ValueError):
        call_model(CONFIG, db, "req-1", MESSAGES, model="missing", complete=fake,
                   clock=fixed_clock(0.0, 1.0))
    assert fake.calls == []
    assert row_count(db) == 0


def test_empty_request_id_raises_without_call_or_row(db):
    fake = FakeModel()
    with pytest.raises(ValueError):
        call_model(CONFIG, db, "", MESSAGES, complete=fake, clock=fixed_clock(0.0, 1.0))
    assert fake.calls == []
    assert row_count(db) == 0


# Test 11
def test_log_holds_no_prompt_or_reply_text(db):
    prompt_marker = "PROMPT-MARKER-7731"
    reply_marker = "REPLY-MARKER-4410"
    messages = [{"role": "user", "content": f"Blood pressure for {prompt_marker}?"}]
    fake = FakeModel(text_response(f"Answer {reply_marker}"))
    call_model(CONFIG, db, "req-1", messages, complete=fake, clock=fixed_clock(0.0, 1.0))

    conn = sqlite3.connect(db)
    columns = [info[1] for info in conn.execute("PRAGMA table_info(calls)")]
    raw_rows = conn.execute("SELECT * FROM calls").fetchall()
    conn.close()

    assert columns == SPEC_COLUMNS
    for raw in raw_rows:
        for value in raw:
            assert prompt_marker not in str(value)
            assert reply_marker not in str(value)


# Test 12
@pytest.mark.skipif(os.environ.get("SCIA_LIVE") != "1", reason="set SCIA_LIVE=1 for a real call")
def test_live_call_to_haiku(tmp_path):
    db_path = tmp_path / "router.db"
    init_router_db(db_path)
    config = load_router_config(REAL_CONFIG)
    reply = call_model(config, db_path, "live-1", [{"role": "user", "content": "Say OK"}])
    assert reply.input_tokens > 0
    assert reply.output_tokens > 0
    assert reply.cost_usd > 0
    assert len(calls_for_request(db_path, "live-1")) == 1


# --- Amendment 1: OpenRouter for the evaluation harness -----------------------------------

OPENROUTER_YAML = GOOD_YAML + """\
  cheap:
    litellm_name: openrouter/openai/gpt-oss-20b
    input_per_million: 0.008
    output_per_million: 0.032
    max_tokens: 1024
    provider: some-provider
    fee_percent: 5.5
"""


def openrouter_model(**changes) -> ModelConfig:
    base = {"alias": "cheap", "litellm_name": "openrouter/openai/gpt-oss-20b",
            "input_per_million": 0.008, "output_per_million": 0.032, "max_tokens": 1024}
    return ModelConfig(**(base | changes))


# Test 13
def test_provider_and_fee_load_and_default_to_none_and_zero(tmp_path):
    config = load_router_config(write_config(tmp_path, OPENROUTER_YAML))
    cheap = config.models["cheap"]
    assert (cheap.provider, cheap.fee_percent) == ("some-provider", 5.5)
    haiku = config.models["haiku"]
    assert (haiku.provider, haiku.fee_percent) == (None, 0.0)


# Test 14
@pytest.mark.parametrize(
    ("key", "value"),
    [("provider", '""'), ("provider", "7"), ("fee_percent", "-1"), ("fee_percent", "true"),
     ("fee_percent", "lots")],
)
def test_bad_provider_or_fee_raises(tmp_path, key, value):
    text = GOOD_YAML + f"    {key}: {value}\n"
    with pytest.raises(ValueError, match=key):
        load_router_config(write_config(tmp_path, text))


# Test 15
def test_cost_includes_the_fee():
    plain = cost_usd(openrouter_model(), 1_000_000, 1_000_000)
    with_fee = cost_usd(openrouter_model(fee_percent=5.5), 1_000_000, 1_000_000)
    assert plain == pytest.approx(0.040)
    assert with_fee == pytest.approx(0.040 * 1.055)


# Test 16
def test_a_pinned_provider_is_sent_as_extra_body(db, tmp_path):
    config = load_router_config(write_config(tmp_path, OPENROUTER_YAML))
    fake = FakeModel()
    call_model(config, db, "req-1", [{"role": "user", "content": "hi"}], model="cheap",
               complete=fake)
    assert fake.calls[0]["extra_body"] == {
        "provider": {"order": ["some-provider"], "allow_fallbacks": False}
    }
    call_model(config, db, "req-2", [{"role": "user", "content": "hi"}], complete=fake)
    assert "extra_body" not in fake.calls[1]


# Test 17
def test_is_openrouter_and_api_key_env():
    assert is_openrouter(openrouter_model()) is True
    assert is_openrouter(HAIKU) is False
    assert api_key_env(openrouter_model()) == "OPENROUTER_API_KEY"
    assert api_key_env(HAIKU) == "ANTHROPIC_API_KEY"


# Test 19
@pytest.mark.skipif(os.environ.get("SCIA_LIVE_OPENROUTER") != "1",
                    reason="set SCIA_LIVE_OPENROUTER=1 for a real OpenRouter call")
def test_live_tool_call_through_openrouter(tmp_path):
    db_path = tmp_path / "router.db"
    init_router_db(db_path)
    config = load_router_config(REAL_CONFIG)
    tool = {"type": "function", "function": {
        "name": "get_vitals", "description": "Vital signs of the patient on screen.",
        "parameters": {"type": "object", "properties": {}}}}
    reply = call_model(config, db_path, "live-or-1",
                       [{"role": "user", "content": "Call get_vitals now."}],
                       tools=[tool], model="gpt-oss-20b")
    assert [call.name for call in reply.tool_calls] == ["get_vitals"]
    assert reply.cost_usd > 0

