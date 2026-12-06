# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E6: scripts/timing_run.py. Spec: docs/specs/containerize-e6-timing.md.

Fakes only: a fake post instead of HTTP, a fake clock, and small databases in tmp_path.
No server, no model, no key.
"""

import dataclasses
import importlib.util
import io
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest

from scia.router.router import init_router_db
from scia.transcript.store import Step, init_transcript_db, write_step

ROOT = Path(__file__).resolve().parent.parent
MARKER = "ZZ-PATIENT-MARKER"
TOKEN = "tok-ZZ-SECRET-1"
BASE = "http://localhost:8000"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "timing_run_script", ROOT / "scripts" / "timing_run.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tr() -> ModuleType:
    return load_script()


class FakePost:
    """Stands in for http_post. Login gives TOKEN; each ask gives the next reply."""

    def __init__(self, replies=None, login=(200, {"token": TOKEN, "name": "x", "role": "nurse"})):
        self.calls: list[tuple[str, dict, dict]] = []
        self.login = login
        self.replies = list(replies or [])
        self.asked = 0

    def __call__(self, url: str, body: dict, headers: dict) -> tuple[int, dict]:
        self.calls.append((url, body, headers))
        if url.endswith("/api/login"):
            return self.login
        self.asked += 1
        if self.replies:
            return self.replies.pop(0)
        return 200, {"request_id": f"req-{self.asked}", "answer": f"BP 124/79 {MARKER}"}


class FakeClock:
    def __init__(self, values: list[float]):
        self.values = list(values)

    def __call__(self) -> float:
        return self.values.pop(0)


def ask(tr, post, runs=1, expect=(), clock=None):
    return tr.ask_many(
        BASE, "s03", "p-a", "What was her last blood pressure?", runs,
        expect=expect, post=post, clock=clock or FakeClock([0.0, 1.0] * runs),
    )


# --- ask_many (rules 1 to 6) ----------------------------------------------------------------


def test_logs_in_once_then_asks_runs_times(tr):
    post = FakePost()
    ask(tr, post, runs=3)
    urls = [url for url, _, _ in post.calls]
    assert urls == [f"{BASE}/api/login"] + [f"{BASE}/api/ask"] * 3
    assert post.calls[0][1] == {"staff_id": "s03"}
    for _, body, headers in post.calls[1:]:
        assert body == {"patient_id": "p-a", "question": "What was her last blood pressure?"}
        assert headers["Authorization"] == f"Bearer {TOKEN}"


def test_returns_one_asked_per_run(tr):
    asked = ask(tr, FakePost(), runs=3)
    assert [a.request_id for a in asked] == ["req-1", "req-2", "req-3"]
    assert all(a.status == 200 for a in asked)


def test_wall_seconds_is_the_clock_around_each_ask(tr):
    clock = FakeClock([10.0, 10.5, 20.0, 21.25])  # login must not read the clock
    asked = ask(tr, FakePost(), runs=2, clock=clock)
    assert [a.wall_seconds for a in asked] == [0.5, 1.25]


def test_failed_login_raises_and_sends_no_question(tr):
    post = FakePost(login=(401, {"detail": "unknown staff"}))
    with pytest.raises(RuntimeError):
        ask(tr, post, runs=3)
    assert len(post.calls) == 1


def test_an_answer_other_than_200_stops_the_loop(tr):
    post = FakePost(replies=[
        (200, {"request_id": "req-1", "answer": "ok"}),
        (502, {"detail": "The assistant could not reach the model."}),
    ])
    asked = ask(tr, post, runs=5)
    assert [a.status for a in asked] == [200, 502]
    assert asked[1].request_id == ""
    assert post.asked == 2  # nothing more was sent


def test_expected_found_ignores_case(tr):
    asked = ask(tr, FakePost(), expect=("124", "zz-patient-marker"))
    assert asked[0].expected_found is True


def test_expected_found_is_false_when_one_text_is_missing(tr):
    asked = ask(tr, FakePost(), expect=("124", "metformin"))
    assert asked[0].expected_found is False


def test_expected_found_is_true_with_nothing_expected(tr):
    assert ask(tr, FakePost())[0].expected_found is True


def test_asked_holds_no_answer_or_token(tr):
    names = {f.name for f in dataclasses.fields(tr.Asked)}
    assert names == {"request_id", "wall_seconds", "status", "expected_found"}
    text = repr(ask(tr, FakePost()))
    assert MARKER not in text
    assert TOKEN not in text


# --- read_timing (rules 7 to 9) -------------------------------------------------------------


START = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)


def moment(seconds: float) -> datetime:
    return START + timedelta(seconds=seconds)


def add_call(db: Path, request_id: str, seconds: float, tokens: tuple[int, int], cost: float,
             status: str = "ok") -> None:
    with closing(sqlite3.connect(db)) as conn:
        conn.execute(
            "INSERT INTO calls (time, request_id, model_alias, model, input_tokens, "
            "output_tokens, seconds, cost_usd, status, error_type) "
            "VALUES (?, ?, 'haiku', 'anthropic/claude-haiku-5-5', ?, ?, ?, ?, ?, ?)",
            ("2026-12-05T12:00:00Z", request_id, tokens[0], tokens[1], seconds, cost, status,
             None if status == "ok" else "Timeout"),
        )
        conn.commit()


def add_step(db: Path, request_id: str, kind: str, start: float, end: float) -> None:
    """A step whose parent is the request's question, as the store requires."""
    question_id = f"{request_id}-question"
    write_step(db, Step(
        step_id=question_id if kind == "question" else f"{request_id}-{kind}-{start}",
        request_id=request_id,
        parent_id=None if kind == "question" else question_id,
        kind=kind, name="get_vitals" if kind == "tool_call" else None,
        user_id="s03", role="nurse", patient_id="p-a", agent_id="scia", agent_version="4",
        started_at=moment(start), ended_at=moment(end),
        input={"text": MARKER}, output={"text": MARKER, "rows": [MARKER]},
    ))


@pytest.fixture
def dbs(tmp_path) -> tuple[Path, Path]:
    """req-1: two ok model calls and one error, two tool calls; req-2: one call."""
    router_db = tmp_path / "router.db"
    transcript_db = tmp_path / "transcript.db"
    init_router_db(router_db)
    init_transcript_db(transcript_db)
    add_call(router_db, "req-1", 1.5, (900, 40), 0.0002)
    add_call(router_db, "req-1", 0.75, (1000, 60), 0.0003)
    add_call(router_db, "req-1", 0.25, (0, 0), 0.0, status="error")
    add_call(router_db, "req-2", 9.0, (1, 1), 0.1)
    add_step(transcript_db, "req-1", "question", 0.0, 0.0)
    add_step(transcript_db, "req-1", "model_call", 0.0, 1.5)
    add_step(transcript_db, "req-1", "tool_call", 1.5, 1.75)
    add_step(transcript_db, "req-1", "tool_call", 1.75, 2.25)
    add_step(transcript_db, "req-1", "answer", 3.0, 3.0)
    add_step(transcript_db, "req-2", "question", 0.0, 0.0)
    add_step(transcript_db, "req-2", "tool_call", 0.0, 5.0)
    return router_db, transcript_db


def test_read_timing_sums_every_model_call_ok_or_error(tr, dbs):
    t = tr.read_timing(*dbs, "req-1")
    assert t.request_id == "req-1"
    assert t.model_calls == 3
    assert t.model_seconds == pytest.approx(2.5)
    assert t.slowest_model_call == pytest.approx(1.5)
    assert (t.input_tokens, t.output_tokens) == (1900, 100)
    assert t.cost_usd == pytest.approx(0.0005)


def test_read_timing_counts_tool_calls_and_their_time(tr, dbs):
    t = tr.read_timing(*dbs, "req-1")
    assert t.tool_calls == 2
    assert t.tool_seconds == pytest.approx(0.75)


def test_unknown_request_gives_zeros(tr, dbs):
    t = tr.read_timing(*dbs, "req-none")
    assert (t.model_calls, t.tool_calls, t.input_tokens, t.output_tokens) == (0, 0, 0, 0)
    assert (t.model_seconds, t.slowest_model_call, t.tool_seconds, t.cost_usd) == (0, 0, 0, 0)


@pytest.fixture
def traced(tr, monkeypatch) -> dict[str, list]:
    """Wrap open_readonly: note each path it opens and every SQL statement run."""
    seen: dict[str, list] = {"paths": [], "sql": []}
    real = tr.open_readonly

    def wrapped(path: Path) -> sqlite3.Connection:
        seen["paths"].append(Path(path))
        conn = real(path)
        conn.set_trace_callback(seen["sql"].append)
        return conn

    monkeypatch.setattr(tr, "open_readonly", wrapped)
    return seen


def test_read_timing_never_reads_the_patient_text_columns(tr, dbs, traced):
    t = tr.read_timing(*dbs, "req-1")
    assert MARKER not in repr(t)
    assert traced["sql"], "no SQL ran through open_readonly"
    for statement in traced["sql"]:
        assert not re.search(r"\binput\b|\boutput\b", statement, re.IGNORECASE), statement
        assert not re.search(r"select\s+\*", statement, re.IGNORECASE), statement


def test_read_timing_opens_both_databases_read_only(tr, dbs, traced):
    tr.read_timing(*dbs, "req-1")
    assert set(traced["paths"]) == set(dbs)


def test_read_timing_takes_no_write_lock(tr, dbs):
    """While other connections hold both write locks, read_timing still answers at once."""
    writers = [sqlite3.connect(db, timeout=0) for db in dbs]
    try:
        for writer in writers:
            writer.execute("BEGIN IMMEDIATE")
        assert tr.read_timing(*dbs, "req-1").model_calls == 3
    finally:
        for writer in writers:
            writer.rollback()
            writer.close()


# --- summarize (rule 10) ---------------------------------------------------------------------


ROWS = [
    {"wall_seconds": 3.0, "model_seconds": 2.0, "tool_seconds": 0.5, "server_seconds": 0.5,
     "slowest_model_call": 1.25, "model_calls": 2, "tool_calls": 1, "cost_usd": 0.001},
    {"wall_seconds": 1.0, "model_seconds": 0.5, "tool_seconds": 0.25, "server_seconds": 0.25,
     "slowest_model_call": 0.5, "model_calls": 2, "tool_calls": 1, "cost_usd": 0.002},
    {"wall_seconds": 2.0, "model_seconds": 1.0, "tool_seconds": 0.75, "server_seconds": 0.25,
     "slowest_model_call": 2.5, "model_calls": 3, "tool_calls": 2, "cost_usd": 0.003},
]


def test_summarize_gives_min_median_max_of_each_time(tr):
    s = tr.summarize(ROWS)
    assert s["questions"] == 3
    assert s["wall_seconds"] == {"min": 1.0, "median": 2.0, "max": 3.0}
    assert s["model_seconds"] == {"min": 0.5, "median": 1.0, "max": 2.0}
    assert s["tool_seconds"] == {"min": 0.25, "median": 0.5, "max": 0.75}
    assert s["server_seconds"] == {"min": 0.25, "median": 0.25, "max": 0.5}


def test_summarize_gives_the_slowest_call_counts_and_total_cost(tr):
    s = tr.summarize(ROWS)
    assert s["slowest_model_call"] == 2.5
    assert s["model_calls"] == {"min": 2, "median": 2, "max": 3}
    assert s["tool_calls"] == {"min": 1, "median": 1, "max": 2}
    assert s["cost_usd"] == pytest.approx(0.006)


# --- main ------------------------------------------------------------------------------------


def test_ask_command_prints_json_lines_without_token_or_answer(tr, monkeypatch, capsys):
    monkeypatch.setattr(tr, "http_post", FakePost())
    code = tr.main([
        "ask", "--url", BASE, "--staff", "s03", "--patient", "p-a",
        "--question", "What was her last blood pressure?", "--runs", "2",
        "--expect", "124", "--expect", "79",
    ])
    assert code == 0
    out = capsys.readouterr().out
    lines = [json.loads(line) for line in out.splitlines()]
    assert [line["request_id"] for line in lines] == ["req-1", "req-2"]
    assert set(lines[0]) == {"request_id", "wall_seconds", "status", "expected_found"}
    assert all(line["expected_found"] for line in lines)
    assert TOKEN not in out
    assert MARKER not in out


def test_report_command_reads_stdin_and_adds_server_seconds(tr, dbs, monkeypatch, capsys):
    stdin = "\n".join(json.dumps(line) for line in [
        {"request_id": "req-1", "wall_seconds": 4.0, "status": 200, "expected_found": True},
        {"request_id": "req-2", "wall_seconds": 20.0, "status": 200, "expected_found": True},
    ]) + "\n"
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    code = tr.main(["report", "--router-db", str(dbs[0]), "--transcript-db", str(dbs[1])])
    assert code == 0
    out = capsys.readouterr().out
    lines = [json.loads(line) for line in out.splitlines()]
    assert len(lines) == 3
    first = lines[0]
    assert first["request_id"] == "req-1"
    assert first["wall_seconds"] == 4.0
    assert first["model_calls"] == 3
    assert first["server_seconds"] == pytest.approx(4.0 - 2.5 - 0.75)
    assert "summary" in lines[-1]
    assert lines[-1]["summary"]["questions"] == 2
    assert MARKER not in out


def test_report_paths_default_to_scia_data_dir(tr, dbs, monkeypatch, capsys):
    monkeypatch.setenv("SCIA_DATA_DIR", str(dbs[0].parent))
    line = {"request_id": "req-1", "wall_seconds": 4.0, "status": 200, "expected_found": True}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(line) + "\n"))
    assert tr.main(["report"]) == 0
    first = json.loads(capsys.readouterr().out.splitlines()[0])
    assert first["model_calls"] == 3
