# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/transcript/store.py. Spec: docs/specs/transcript-store.md."""

import dataclasses
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from scia.transcript.store import (
    Step,
    init_transcript_db,
    new_step_id,
    steps_for_request,
    write_step,
)

T0 = datetime(2026, 11, 23, 14, 3, 7, 123456, tzinfo=UTC)

SPEC_COLUMNS = [
    "step_id", "request_id", "parent_id", "kind", "name", "user_id", "role",
    "patient_id", "agent_id", "agent_version", "started_at", "ended_at",
    "input", "output",
]


def at(ms: int) -> datetime:
    """T0 plus some milliseconds."""
    return T0 + timedelta(milliseconds=ms)


def make_step(**changes) -> Step:
    """A valid question step for nurse s03 and patient A. Keyword arguments replace fields."""
    step = Step(
        step_id="q-1",
        request_id="req-1",
        parent_id=None,
        kind="question",
        name=None,
        user_id="s03",
        role="nurse",
        patient_id="patient-a",
        agent_id="scia.records-assistant",
        agent_version="1",
        started_at=at(0),
        ended_at=at(0),
        input={"text": "What is the latest blood pressure?"},
        output=None,
    )
    return dataclasses.replace(step, **changes)


def demo_request(request_id: str = "req-1") -> list[Step]:
    """Question, model call, two tool calls, model call, answer: in the order they end."""
    p = request_id
    question = make_step(step_id=f"{p}-q", request_id=request_id)
    first_call = make_step(
        step_id=f"{p}-m1", request_id=request_id, parent_id=question.step_id,
        kind="model_call", name="haiku", started_at=at(10), ended_at=at(900), input=None,
        output={
            "text": None,
            "tool_calls": [
                {"id": "call-1", "name": "get_vitals", "arguments": {}},
                {"id": "call-2", "name": "get_medications", "arguments": {}},
            ],
            "stop_reason": "tool_calls",
            "input_tokens": 1500,
            "output_tokens": 40,
        },
    )
    vitals = make_step(
        step_id=f"{p}-t1", request_id=request_id, parent_id=first_call.step_id,
        kind="tool_call", name="get_vitals", started_at=at(901), ended_at=at(905),
        input={"tool_call_id": "call-1", "arguments": {}},
        output={
            "decision": "allow",
            "reason": "allowed",
            "rows": [{"DATE": "2026-09-02", "DESCRIPTION": "Systolic", "VALUE": 124}],
        },
    )
    medications = make_step(
        step_id=f"{p}-t2", request_id=request_id, parent_id=first_call.step_id,
        kind="tool_call", name="get_medications", started_at=at(906), ended_at=at(910),
        input={"tool_call_id": "call-2", "arguments": {}},
        output={"decision": "allow", "reason": "allowed", "rows": []},
    )
    second_call = make_step(
        step_id=f"{p}-m2", request_id=request_id, parent_id=question.step_id,
        kind="model_call", name="haiku", started_at=at(911), ended_at=at(1500), input=None,
        output={
            "text": "The latest blood pressure is 124 systolic.",
            "tool_calls": [],
            "stop_reason": "stop",
            "input_tokens": 1700,
            "output_tokens": 20,
        },
    )
    answer = make_step(
        step_id=f"{p}-a", request_id=request_id, parent_id=second_call.step_id,
        kind="answer", started_at=at(1501), ended_at=at(1501), input=None,
        output={"text": "The latest blood pressure is 124 systolic."},
    )
    return [question, first_call, vitals, medications, second_call, answer]


@pytest.fixture
def db(tmp_path) -> Path:
    path = tmp_path / "transcript.db"
    init_transcript_db(path)
    return path


def write_all(db_path: Path, steps: list[Step]) -> None:
    for step in steps:
        write_step(db_path, step)


def row_count(db_path: Path) -> int:
    conn = sqlite3.connect(db_path)
    count = conn.execute("SELECT COUNT(*) FROM steps").fetchone()[0]
    conn.close()
    return count


# Test 1
def test_init_makes_the_table(tmp_path):
    path = tmp_path / "new" / "transcript.db"
    init_transcript_db(path)
    assert path.exists()
    assert row_count(path) == 0


def test_init_twice_keeps_rows(db):
    write_step(db, make_step())
    init_transcript_db(db)
    assert row_count(db) == 1


# Test 2
def test_new_step_id_is_32_hex_and_fresh():
    first, second = new_step_id(), new_step_id()
    assert len(first) == 32
    int(first, 16)
    assert first != second


# Test 3
def test_demo_request_reads_back_equal_and_in_order(db):
    steps = demo_request()
    write_all(db, steps)
    assert steps_for_request(db, "req-1") == steps


def test_read_back_types(db):
    write_all(db, demo_request())
    for step in steps_for_request(db, "req-1"):
        assert step.started_at.tzinfo is not None
        assert step.ended_at.tzinfo is not None
        assert step.input is None or isinstance(step.input, dict)
        assert step.output is None or isinstance(step.output, dict)


def test_times_keep_microseconds(db):
    write_step(db, make_step())
    assert steps_for_request(db, "req-1")[0].started_at.microsecond == 123456


# Test 4
def test_only_that_request_and_unknown_is_empty(db):
    write_all(db, demo_request("req-1"))
    write_all(db, demo_request("req-2"))
    assert {s.request_id for s in steps_for_request(db, "req-1")} == {"req-1"}
    assert len(steps_for_request(db, "req-2")) == 6
    assert steps_for_request(db, "unknown") == []


# Test 5
def test_same_start_time_keeps_written_order(db):
    question = make_step()
    call = make_step(step_id="m-1", parent_id="q-1", kind="model_call", name="haiku",
                     input=None, output={"text": None})
    second = make_step(step_id="t-b", parent_id="m-1", kind="tool_call", name="get_billing",
                       started_at=at(5), ended_at=at(6), input=None, output=None)
    first = make_step(step_id="t-a", parent_id="m-1", kind="tool_call", name="get_vitals",
                      started_at=at(5), ended_at=at(6), input=None, output=None)
    write_all(db, [question, call, second, first])
    names = [s.name for s in steps_for_request(db, "req-1") if s.kind == "tool_call"]
    assert names == ["get_billing", "get_vitals"]


# Test 6
def with_question(db_path: Path) -> None:
    write_step(db_path, make_step())


@pytest.mark.parametrize(
    ("label", "changes"),
    [
        ("rule 1: unknown kind", {"step_id": "x-1", "kind": "thought", "parent_id": "q-1"}),
        ("rule 2: empty step_id", {"step_id": ""}),
        ("rule 2: empty request_id", {"step_id": "q-2", "request_id": ""}),
        ("rule 2: empty user_id", {"step_id": "q-2", "user_id": ""}),
        ("rule 2: empty role", {"step_id": "q-2", "role": ""}),
        ("rule 2: empty patient_id", {"step_id": "q-2", "patient_id": ""}),
        ("rule 2: empty agent_id", {"step_id": "q-2", "agent_id": ""}),
        ("rule 2: empty agent_version", {"step_id": "q-2", "agent_version": ""}),
        ("rule 3: question with a parent", {"step_id": "q-2", "parent_id": "q-1"}),
        ("rule 3: tool call without a parent",
         {"step_id": "t-1", "kind": "tool_call", "parent_id": None}),
        ("rule 3: parent not stored",
         {"step_id": "t-1", "kind": "tool_call", "parent_id": "missing"}),
        ("rule 4: ends before it starts", {"step_id": "q-2", "ended_at": at(-1)}),
        ("rule 4: naive start", {"step_id": "q-2", "started_at": datetime(2026, 11, 23),
                                 "ended_at": datetime(2026, 11, 23)}),
        ("rule 6: step_id already stored", {}),
    ],
)
def test_value_rules(db, label, changes):
    with_question(db)
    with pytest.raises(ValueError):
        write_step(db, make_step(**changes))
    assert row_count(db) == 1


@pytest.mark.parametrize(
    ("label", "changes"),
    [
        ("input is a list", {"input": ["text"]}),
        ("output is a string", {"output": "the answer"}),
        ("input holds a value JSON can't take", {"input": {"when": datetime(2026, 1, 1)}}),
    ],
)
def test_type_rules(db, label, changes):
    with pytest.raises(TypeError):
        write_step(db, make_step(**changes))
    assert row_count(db) == 0


# Test 7
def test_parent_from_another_request_is_refused(db):
    write_all(db, demo_request("req-1"))
    stray = make_step(step_id="req-2-t1", request_id="req-2", parent_id="req-1-m1",
                      kind="tool_call", name="get_vitals")
    with pytest.raises(ValueError):
        write_step(db, stray)
    assert steps_for_request(db, "req-2") == []


# Test 8
def test_patient_values_are_kept_in_full(db):
    steps = demo_request()
    demographics = make_step(
        step_id="req-1-t3", parent_id="req-1-m1", kind="tool_call", name="get_demographics",
        started_at=at(906), ended_at=at(907),
        output={"decision": "allow", "reason": "allowed",
                "rows": [{"FIRST": "Ana", "SSN": "999-12-3456"}]},
    )
    write_all(db, [*steps[:2], demographics])
    stored = next(s for s in steps_for_request(db, "req-1") if s.step_id == "req-1-t3")
    assert stored.output == demographics.output


# Test 9
def test_table_has_exactly_the_spec_columns(db):
    conn = sqlite3.connect(db)
    columns = [info[1] for info in conn.execute("PRAGMA table_info(steps)")]
    conn.close()
    assert columns == SPEC_COLUMNS


# Test 10
def test_pressure_test_read(db):
    write_all(db, demo_request())
    tool_steps = [s for s in steps_for_request(db, "req-1") if s.kind == "tool_call"]
    assert [s.name for s in tool_steps] == ["get_vitals", "get_medications"]
    assert {s.parent_id for s in tool_steps} == {"req-1-m1"}


# Module 9 (docs/specs/agent-loop.md): skill_load is a fifth kind.
def test_skill_load_step_is_stored(db):
    with_question(db)
    model_call = make_step(step_id="m-1", parent_id="q-1", kind="model_call", name="haiku",
                           input=None, output={"text": None})
    skill_load = make_step(step_id="s-1", parent_id="m-1", kind="skill_load",
                           input={"name": "refusals"}, output={"found": True})
    write_all(db, [model_call, skill_load])
    stored = steps_for_request(db, "req-1")[-1]
    assert stored.kind == "skill_load"
    assert stored.input == {"name": "refusals"}
    assert stored.output == {"found": True}


def test_skill_load_needs_a_parent(db):
    with_question(db)
    with pytest.raises(ValueError):
        write_step(db, make_step(step_id="s-1", kind="skill_load", parent_id=None))
    assert row_count(db) == 1
