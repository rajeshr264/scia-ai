# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The fake model for drills (plan rule A4, D13). Spec: docs/specs/postgres-state.md.

LiteLLM's mock responses: no vendor call, no key used, no cost but the token estimate.
"""

import litellm

from scia.router.router import FAKE_ANSWER, fake_completion
from scia.web.app import FAKE_MODEL_VAR, pick_complete

TOOLS = [
    {"type": "function", "function": {"name": "load_skill", "parameters": {}}},
    {"type": "function", "function": {"name": "get_vitals", "parameters": {}}},
]


def test_first_call_asks_for_the_first_patient_tool():
    reply = fake_completion(model="anthropic/claude-haiku-5-5",
                            messages=[{"role": "user", "content": "bp?"}], tools=TOOLS)
    [call] = reply.choices[0].message.tool_calls
    assert call.function.name == "get_vitals"
    assert call.function.arguments == "{}"
    assert reply.usage.prompt_tokens > 0


def test_after_a_tool_result_it_answers():
    messages = [{"role": "user", "content": "bp?"},
                {"role": "tool", "tool_call_id": "call_fake_1", "content": "[]"}]
    reply = fake_completion(model="anthropic/claude-haiku-5-5", messages=messages, tools=TOOLS)
    assert reply.choices[0].message.content == FAKE_ANSWER
    assert not reply.choices[0].message.tool_calls


def test_without_tools_it_answers():
    reply = fake_completion(model="anthropic/claude-haiku-5-5",
                            messages=[{"role": "user", "content": "hi"}])
    assert reply.choices[0].message.content == FAKE_ANSWER


def test_the_fake_is_used_only_when_switched_on():
    assert pick_complete({FAKE_MODEL_VAR: "on"}) is fake_completion
    assert pick_complete({}) is litellm.completion
    assert pick_complete({FAKE_MODEL_VAR: "yes"}) is litellm.completion


# Chat-load spec, rule B3: a fixed mean delay, so load-run latency is not flat.


def test_the_fake_waits_about_its_delay_when_one_is_set(monkeypatch):
    import scia.router.router as router_module
    waits: list[float] = []
    monkeypatch.setattr(router_module.time, "sleep", waits.append)
    monkeypatch.setenv("SCIA_FAKE_MODEL_DELAY_S", "2")
    for _ in range(50):
        fake_completion(model="anthropic/claude-haiku-5-5",
                        messages=[{"role": "user", "content": "What is 2+2?"}])
    assert len(waits) == 50
    assert all(1.0 <= w <= 3.0 for w in waits)
    assert len(set(waits)) > 1


def test_the_fake_does_not_wait_without_a_delay(monkeypatch):
    import scia.router.router as router_module
    waits: list[float] = []
    monkeypatch.setattr(router_module.time, "sleep", waits.append)
    monkeypatch.delenv("SCIA_FAKE_MODEL_DELAY_S", raising=False)
    fake_completion(model="anthropic/claude-haiku-5-5",
                    messages=[{"role": "user", "content": "What is 2+2?"}])
    assert waits == []
