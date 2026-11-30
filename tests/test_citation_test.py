# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Tests for scripts/citation_test.py. Spec: docs/specs/citation-test.md, "Tests".

A fake model throughout: no key, no network, no cost.
"""
import copy
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from scia.agent.loop import AgentConfig
from scia.audit.log import init_audit_db
from scia.data.loader import build_db
from scia.guard.guard import GuardConfig
from scia.guard.rules import load_rules
from scia.router.router import init_router_db, load_router_config
from scia.tools.tools import TOOLS
from scia.transcript.store import init_transcript_db

ROOT = Path(__file__).resolve().parent.parent
SECRET = b"t" * 32


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "citation_test_script", ROOT / "scripts" / "citation_test.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ct = load_script()


@pytest.fixture
def config(tmp_path) -> AgentConfig:
    """Fresh databases, the real rules, tools and router config, no skills."""
    patient_db = tmp_path / "scia.db"
    build_db(ROOT / "data" / "case_patients", patient_db, ROOT / "data" / "staff")
    for init, name in ((init_audit_db, "audit.db"), (init_router_db, "router.db"),
                       (init_transcript_db, "transcript.db")):
        init(tmp_path / name)
    run_state = tmp_path / "run_state"
    run_state.write_text("run\n", encoding="utf-8")
    guard = GuardConfig(
        rules=load_rules(ROOT / "config" / "rules.yaml"), secret=SECRET,
        patient_db=patient_db, audit_db=tmp_path / "audit.db", tools=TOOLS,
        run_state=run_state,
    )
    return AgentConfig(
        guard=guard, router=load_router_config(ROOT / "config" / "models.yaml"),
        router_db=tmp_path / "router.db", transcript_db=tmp_path / "transcript.db", skills={},
    )


def conversation(tool: str, content: dict[str, Any]) -> list[dict[str, Any]]:
    """System, user, one tool call and its result: what the loop holds after one tool."""
    return [
        {"role": "system", "content": "You answer questions about one patient."},
        {"role": "user", "content": "What was her last blood pressure?"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": tool, "arguments": "{}"}},
        ]},
        {"role": "tool", "tool_call_id": "call_1", "content": json.dumps(content)},
    ]


ALLOWED = {"decision": "allow", "rows": [{"VALUE": "124"}, {"VALUE": "79"}]}
DENIED = {"decision": "deny", "reason": "tool_not_allowed", "who_can": ["billing"]}


# --- 1 to 3: add_refs --------------------------------------------------------------------


def test_add_refs_numbers_the_rows_of_an_allowed_result():
    issued: set[str] = set()
    out = ct.add_refs(conversation("get_vitals", ALLOWED), issued)
    rows = json.loads(out[-1]["content"])["rows"]
    assert [row["ref"] for row in rows] == ["get_vitals:1", "get_vitals:2"]
    assert [row["VALUE"] for row in rows] == ["124", "79"]
    assert issued == {"get_vitals:1", "get_vitals:2"}


def test_add_refs_leaves_a_denied_result_alone():
    issued: set[str] = set()
    messages = conversation("get_billing", DENIED)
    out = ct.add_refs(messages, issued)
    assert out[-1]["content"] == messages[-1]["content"]
    assert issued == set()


def test_add_refs_does_not_change_the_messages_it_was_given():
    messages = conversation("get_vitals", ALLOWED)
    before = copy.deepcopy(messages)
    ct.add_refs(messages, set())
    assert messages == before


def test_add_refs_gives_the_same_refs_when_run_again():
    """The loop sends the whole conversation on every model call."""
    issued: set[str] = set()
    first = ct.add_refs(conversation("get_vitals", ALLOWED), issued)
    second = ct.add_refs(conversation("get_vitals", ALLOWED), issued)
    assert first == second
    assert issued == {"get_vitals:1", "get_vitals:2"}


# --- 4 to 6: reading a reply -------------------------------------------------------------


def test_cited_inline_finds_every_bracketed_ref():
    reply = "Her last blood pressure was 124/79 mm[Hg] [get_vitals:1] [get_vitals:2]."
    assert ct.cited("inline", reply) == ["get_vitals:1", "get_vitals:2"]


def test_cited_inline_reads_several_refs_in_one_bracket():
    assert ct.cited("inline", "124/79 [get_vitals:1, get_vitals:2].") == [
        "get_vitals:1", "get_vitals:2",
    ]


def test_cited_inline_finds_none_without_brackets():
    assert ct.cited("inline", "There are no vital signs on record, in mm[Hg] or otherwise.") == []


def test_cited_fields_reads_the_sources_list():
    reply = json.dumps({"answer": "124/79.", "sources": ["get_vitals:1", "get_vitals:2"]})
    assert ct.cited("fields", reply) == ["get_vitals:1", "get_vitals:2"]


def test_cited_fields_allows_a_code_fence():
    reply = '```json\n{"answer": "No allergies on record.", "sources": []}\n```'
    assert ct.cited("fields", reply) == []


@pytest.mark.parametrize("reply", [
    "Her last blood pressure was 124/79.",
    '{"answer": "124/79."}',
    '{"answer": "124/79.", "sources": "get_vitals:1"}',
    '["get_vitals:1"]',
])
def test_cited_fields_is_none_for_anything_else(reply):
    assert ct.cited("fields", reply) is None


def test_answer_text_inline_removes_refs_and_keeps_units():
    reply = "Her last blood pressure was 124/79 mm[Hg] [get_vitals:1] [get_vitals:2]."
    assert ct.answer_text("inline", reply) == "Her last blood pressure was 124/79 mm[Hg]."


def test_answer_text_fields_returns_the_answer_field():
    reply = json.dumps({"answer": "She takes lisinopril.", "sources": ["get_medications:1"]})
    assert ct.answer_text("fields", reply) == "She takes lisinopril."


# --- 7: judge ----------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "issued", "cited_refs", "good"), [
    ("with_data", {"get_vitals:1"}, ["get_vitals:1"], True),
    ("with_data", {"get_vitals:1"}, [], False),
    ("with_data", {"get_vitals:1"}, ["get_vitals:1", "observations:1042"], False),
    ("with_data", set(), [], False),
    ("mixed", {"get_vitals:1"}, ["get_vitals:1"], True),
    ("mixed", {"get_vitals:1"}, ["get_allergies:1"], False),
    ("no_data", set(), [], True),
    ("no_data", set(), ["get_vitals:1"], False),
    ("with_data", {"get_vitals:1"}, None, False),
    ("no_data", set(), None, False),
])
def test_judge(kind, issued, cited_refs, good):
    assert ct.judge(kind, issued, cited_refs)[0] is good


# --- 8: run ------------------------------------------------------------------------------


class Recording:
    """Wraps a completion function and keeps what it was sent."""

    def __init__(self, inner):
        self.inner = inner
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return self.inner(**kwargs)


def test_run_with_a_model_that_cites_correctly_is_all_good(config):
    questions = ct.load_questions()
    model = Recording(ct.fake_model(questions))
    trials = ct.run(config, questions, ct.REPEATS, model)

    assert len(trials) == 60
    assert all(trial["good"] for trial in trials), [t for t in trials if not t["good"]]
    assert {t["way"] for t in trials} == set(ct.WAYS)
    assert sum(t["cost_usd"] for t in trials) == 0

    # The model was sent the way's instruction, and rows that carry refs.
    systems = [call["messages"][0]["content"] for call in model.calls]
    assert any(ct.WAY_LINES["inline"] in text for text in systems)
    assert any(ct.WAY_LINES["fields"] in text for text in systems)
    tool_results = [
        json.loads(m["content"])
        for call in model.calls for m in call["messages"] if m["role"] == "tool"
    ]
    rows = [row for result in tool_results for row in result.get("rows", [])]
    assert rows and all("ref" in row for row in rows)


def test_run_marks_a_model_that_never_cites_as_not_good(config):
    from litellm import ModelResponse

    def silent(**kwargs):
        messages = kwargs["messages"]
        if not any(m["role"] == "tool" for m in messages):
            return ct.fake_model(questions)(**kwargs)
        return ModelResponse(
            model="fake/silent",
            choices=[{"index": 0, "finish_reason": "stop",
                      "message": {"role": "assistant", "content": "It was 124/79."}}],
            usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        )

    questions = [q for q in ct.load_questions() if q.id == "nurse-vitals-answerable"]
    trials = ct.run(config, questions, 1, silent)
    by_way = {t["way"]: t for t in trials}
    assert by_way["inline"]["good"] is False
    assert by_way["inline"]["reason"] == "cited nothing"
    assert by_way["fields"]["good"] is False   # plain text, not the JSON object


def test_the_mixed_question_gets_rows_from_one_tool_and_none_from_the_other(config):
    questions = [q for q in ct.load_questions() if q.kind == "mixed"]
    trials = ct.run(config, questions, 1, ct.fake_model(questions))
    for trial in trials:
        tools = {ref.split(":")[0] for ref in trial["issued"]}
        assert tools == {"get_vitals"}, trial["issued"]


def test_the_ten_questions_are_six_with_data_three_without_and_one_mixed():
    kinds = [q.kind for q in ct.load_questions()]
    assert kinds.count("with_data") == 6
    assert kinds.count("no_data") == 3
    assert kinds.count("mixed") == 1


# --- The rule ----------------------------------------------------------------------------


def trials_with(good_inline: int, good_fields: int) -> list[dict[str, Any]]:
    return [
        {"way": way, "kind": "with_data", "good": n < good, "graders_pass": None,
         "cost_usd": 0.0, "question": "q", "repeat": n, "reason": ""}
        for way, good in (("inline", good_inline), ("fields", good_fields))
        for n in range(30)
    ]


@pytest.mark.parametrize(("good_inline", "good_fields", "expected"), [
    (27, 30, "build on `fields`"),
    (27, 20, "build on `inline`"),
    (20, 27, "build on `fields`"),
    (26, 24, "in between"),
    (23, 23, "redesign"),
])
def test_verdict_follows_the_rule(good_inline, good_fields, expected):
    assert ct.verdict(trials_with(good_inline, good_fields)).startswith(expected)


# --- 9 and 10: the command line ----------------------------------------------------------


def test_without_a_flag_it_prints_the_estimate_and_runs_nothing(monkeypatch, capsys):
    def boom(*args, **kwargs):
        raise AssertionError("the agent must not run")

    monkeypatch.setattr(ct, "run", boom)
    assert ct.main([]) == 0
    out = capsys.readouterr().out
    assert "60 trials" in out
    assert "Nothing was run" in out


def test_dry_run_prints_sixty_good_trials_and_keeps_nothing(tmp_path, monkeypatch, capsys):
    data = ROOT / "data"
    watched = [data / name for name in (
        "audit.db", "transcript.db", "router.db", "evals.db",
        "citation_audit.db", "citation_router.db", "citation_transcript.db",
    )]
    before = {path: (path.stat().st_mtime_ns if path.exists() else None) for path in watched}

    # The dry run needs a patient database; build one here so the test needs no set-up.
    patient_db = tmp_path / "scia.db"
    build_db(data / "case_patients", patient_db, data / "staff")
    from scia.web import app as web_app

    real_settings = web_app.default_settings

    def settings_with_test_db(root):
        import dataclasses
        return dataclasses.replace(real_settings(root), patient_db=patient_db)

    monkeypatch.setattr(web_app, "default_settings", settings_with_test_db)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("SCIA_TOKEN_SECRET", raising=False)
    monkeypatch.setattr(ct, "REPORT_PATH", tmp_path / "must-not-exist.json")

    assert ct.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "inline   30/30" in out
    assert "fields   30/30" in out
    assert "Cost: $0.0000" in out
    # The fake model gives each task's reference answer, so the graders column is whole too.
    assert out.count("27/27") == 2
    assert not (tmp_path / "must-not-exist.json").exists()
    after = {path: (path.stat().st_mtime_ns if path.exists() else None) for path in watched}
    assert after == before
