# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The chat-load simulation. Spec: docs/specs/chat-load-and-metrics.md, Part B.
The web app is replaced by a fake post function, and time by a fake clock."""

import threading
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

from scia.sim.chatload import (
    LoadConfig,
    init_chat_load,
    load_tasks,
    plan_sessions,
    run_load,
    run_spend,
)
from scia.store.db import connect

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "chat_load.yaml"


def config(users: int = 10, minutes: float = 30, **kw) -> LoadConfig:
    return LoadConfig.from_file(CONFIG, run_id="t1", users=users, minutes=minutes, seed=7,
                                model="fake", **kw)


class FakeClock:
    """Shared fake time: sleep advances it at once, so a 30-minute run takes no time."""

    def __init__(self) -> None:
        self.t = 0.0
        self.lock = threading.Lock()

    def now(self) -> float:
        with self.lock:
            return self.t

    def sleep(self, seconds: float) -> None:
        with self.lock:
            self.t += max(seconds, 0.0)


class FakeWeb:
    """Stands in for /api/login and /api/ask. Counts questions in flight at once."""

    def __init__(self, stopped: str = "answered", status: int = 200) -> None:
        self.lock = threading.Lock()
        self.in_flight = 0
        self.most = 0
        self.asked = 0
        self.stopped = stopped
        self.status = status

    def __call__(self, path: str, body: dict, token: str | None) -> tuple[int, dict]:
        if path == "/api/login":
            return 200, {"token": "tok-" + body["staff_id"], "role": "x", "name": "n"}
        if path == "/api/metrics/cites":
            return 200, {"passed": True}
        with self.lock:
            self.in_flight += 1
            self.most = max(self.most, self.in_flight)
            self.asked += 1
            n = self.asked
        threading.Event().wait(0.001)
        with self.lock:
            self.in_flight -= 1
        if self.status != 200:
            return self.status, {}
        return 200, {"request_id": f"r{n}", "answer": "PATIENT TEXT", "stopped": self.stopped,
                     "decisions": []}


@pytest.fixture
def store(tmp_path) -> Path:
    db = tmp_path / "load.db"
    init_chat_load(db)
    return db


def rows(store: Path) -> list[tuple]:
    with connect(store) as conn:
        return conn.execute("SELECT run_id, session_id, turn, sim_user, staff_id, patient_id,"
                            " task, seconds, http_status, outcome, request_id FROM chat_load"
                            " ORDER BY id").fetchall()


# --- the plan ----------------------------------------------------------------------------


def test_the_same_seed_gives_the_same_plan():
    tasks = load_tasks(CONFIG)
    assert plan_sessions(config(), tasks) == plan_sessions(config(), tasks)
    assert plan_sessions(config(), tasks) != plan_sessions(
        LoadConfig.from_file(CONFIG, run_id="t1", users=10, minutes=30, seed=8,
                             model="fake"), tasks)


def test_the_plan_follows_the_mix_and_the_multi_turn_share():
    tasks = load_tasks(CONFIG)
    plan = plan_sessions(config(users=20, minutes=240), tasks)
    assert len(plan) > 1000
    shares = Counter(s.task for s in plan)
    total = sum(t.weight for t in tasks)
    for t in tasks:
        assert abs(shares[t.label] / len(plan) - t.weight / total) < 0.04, t.label
    multi = sum(len(s.questions) > 1 for s in plan) / len(plan)
    assert abs(multi - 0.25) < 0.04
    assert all(1 <= len(s.questions) <= 4 for s in plan)


def test_sessions_use_only_a_staff_members_listed_patients():
    tasks = {t.label: t for t in load_tasks(CONFIG)}
    for s in plan_sessions(config(), list(tasks.values())):
        assert s.patient_id in tasks[s.task].staff[s.staff_id]
        assert len(s.think_s) == len(s.questions) - 1


def test_sessions_start_inside_the_run():
    plan = plan_sessions(config(minutes=10), load_tasks(CONFIG))
    assert plan == sorted(plan, key=lambda s: s.start_s)
    assert all(0 <= s.start_s < 600 for s in plan)


def test_a_bad_task_file_is_refused(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("tasks:\n  - label: x\n    weight: 1\n    staff: {s01: [z]}\n"
                   "    questions: [q]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="z"):
        load_tasks(bad)


# --- the run -----------------------------------------------------------------------------


def test_a_run_records_one_row_per_question_and_no_text(store):
    web = FakeWeb()
    cfg = config(users=5, minutes=5)
    plan = plan_sessions(cfg, load_tasks(CONFIG))
    summary = run_load(cfg, plan, web, store, FakeClock())
    found = rows(store)
    assert len(found) == web.asked == summary.questions == sum(len(s.questions) for s in plan)
    assert summary.sessions_finished == len(plan)
    assert summary.stop_reason == "finished"
    assert {r[9] for r in found} == {"answered"}
    assert "PATIENT TEXT" not in str(found)
    with connect(store) as conn:
        cited = conn.execute("SELECT task, cited FROM chat_load").fetchall()
    assert {c for t, c in cited if t == "chart_review"} <= {1}
    assert {c for t, c in cited if t != "chart_review"} == {None}
    with connect(store) as conn:
        run = conn.execute("SELECT status, stop_reason, users FROM chat_load_runs"
                           " WHERE run_id = 't1'").fetchone()
    assert tuple(run) == ("finished", "finished", 5)


def test_questions_in_flight_never_pass_users(store):
    web = FakeWeb()
    cfg = config(users=3, minutes=20)
    run_load(cfg, plan_sessions(cfg, load_tasks(CONFIG)), web, store, FakeClock())
    assert 1 <= web.most <= 3


def test_the_run_stops_at_its_budget(store):
    web = FakeWeb()
    cfg = config(users=4, minutes=30, budget=0.01)
    spent = iter([0.0] * 5 + [0.02] * 10_000)
    summary = run_load(cfg, plan_sessions(cfg, load_tasks(CONFIG)), web, store, FakeClock(),
                       spent=lambda: next(spent))
    assert summary.stop_reason == "budget"
    assert summary.questions < sum(len(s.questions) for s in plan_sessions(
        cfg, load_tasks(CONFIG)))


def test_the_kill_switch_stops_the_run(store):
    web = FakeWeb(stopped="paused")
    cfg = config(users=2, minutes=10)
    summary = run_load(cfg, plan_sessions(cfg, load_tasks(CONFIG)), web, store, FakeClock())
    assert summary.stop_reason == "paused"
    assert summary.questions <= 2
    assert {r[9] for r in rows(store)} == {"paused"}


def test_errors_are_recorded_by_status(store):
    web = FakeWeb(status=502)
    cfg = config(users=2, minutes=2)
    summary = run_load(cfg, plan_sessions(cfg, load_tasks(CONFIG)), web, store, FakeClock())
    found = rows(store)
    assert found and {(r[8], r[9]) for r in found} == {(502, "error")}
    assert summary.errors == len(found)


def test_a_real_run_needs_a_budget():
    with pytest.raises(ValueError, match="budget"):
        LoadConfig.from_file(CONFIG, run_id="t1", users=2, minutes=1, seed=7, model="real")


def test_run_spend_counts_only_real_spend_for_the_runs_requests(store):
    with closing_conn(store) as conn:
        conn.execute("CREATE TABLE spend (request_id TEXT, real INTEGER, status TEXT, usd REAL)")
        conn.executemany("INSERT INTO spend VALUES (?, ?, ?, ?)", [
            ("r1", 1, "spent", 0.5), ("r2", 0, "spent", 9.0), ("other", 1, "spent", 7.0)])
        conn.executemany(
            "INSERT INTO chat_load (run_id, session_id, turn, sim_user, staff_id, role,"
            " patient_id, task, started_at, seconds, http_status, outcome, request_id)"
            " VALUES ('t1', 's', 1, 'u', 's01', 'physician', 'p', 'summary', 't', 1, 200,"
            " 'answered', ?)", [("r1",), ("r2",)])
        conn.commit()
    assert run_spend(store, "t1") == pytest.approx(0.5)


def closing_conn(path: Path):
    import sqlite3
    return closing(sqlite3.connect(path))
