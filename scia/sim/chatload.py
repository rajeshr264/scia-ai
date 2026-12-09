"""The chat-load simulation (docs/specs/chat-load-and-metrics.md, Part B).

Many simulated staff hold chat sessions with SCIA at once, through the same /api/login
and /api/ask as a person (rule B1). Questions come from config/chat_load.yaml, not from a
model (rule B2). One row per question goes to the chat_load table: labels, IDs, seconds
and status only, never question or answer text (rule B6).

    python -m scia.sim.chatload --run-id L1 --users 10 --minutes 30 --model fake --seed 7

In the cluster it runs as a Job (k8s/job-chat-load.yaml), started by scripts/sciactl.py load.
"""

import argparse
import json
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import yaml

from scia.store.db import Target, connect, is_postgres

ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_FILE = ROOT / "config" / "chat_load.yaml"
PATIENTS = {c: f"00000000-0000-4000-8000-00000000000{c}" for c in "abcde"}
MODELS = ("fake", "real")
PAUSED = "paused"
REAL_USD_PER_QUESTION = 0.0004  # Claude Haiku 5.5, timing run 2026-12-05; an estimate only
Post = Callable[[str, dict[str, Any], str | None], tuple[int, dict[str, Any]]]

_COLUMNS = """
    run_id      TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    turn        INTEGER NOT NULL,
    sim_user    TEXT NOT NULL,
    staff_id    TEXT NOT NULL,
    role        TEXT NOT NULL,
    patient_id  TEXT NOT NULL,
    task        TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    seconds     {real} NOT NULL,
    http_status INTEGER NOT NULL,
    outcome     TEXT NOT NULL,
    request_id  TEXT,
    cited       INTEGER
"""
_RUNS = """
CREATE TABLE IF NOT EXISTS chat_load_runs (
    run_id           TEXT PRIMARY KEY,
    started_at       TEXT NOT NULL,
    finished_at      TEXT,
    users            INTEGER NOT NULL,
    minutes          {real} NOT NULL,
    model            TEXT NOT NULL,
    budget           {real},
    seed             INTEGER NOT NULL,
    target           TEXT NOT NULL,
    status           TEXT NOT NULL,
    stop_reason      TEXT,
    sessions_planned INTEGER NOT NULL
)"""
SQLITE_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS chat_load (id INTEGER PRIMARY KEY AUTOINCREMENT,"
    + _COLUMNS.format(real="REAL") + ")",
    _RUNS.format(real="REAL"),
    "CREATE INDEX IF NOT EXISTS chat_load_run ON chat_load (run_id)",
)
POSTGRES_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS chat_load (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,"
    + _COLUMNS.format(real="DOUBLE PRECISION") + ")",
    _RUNS.format(real="DOUBLE PRECISION"),
    "CREATE INDEX IF NOT EXISTS chat_load_run ON chat_load (run_id)",
    "ALTER TABLE chat_load ADD COLUMN IF NOT EXISTS cited INTEGER",  # added in Part C
)
CHART_REVIEW = "chart_review"  # its answers get the citation check (Part C)


# --- Config and the plan -----------------------------------------------------------------


@dataclass(frozen=True)
class Task:
    label: str
    weight: float
    staff: dict[str, tuple[str, ...]]  # staff ID -> the patient IDs they ask about
    questions: tuple[str, ...]


@dataclass(frozen=True)
class LoadConfig:
    run_id: str
    users: int
    minutes: float
    seed: int
    model: str
    budget: float | None
    multi_turn_share: float
    max_turns: int
    think_s: float
    sessions_per_user_per_minute: float
    fake_model_delay_s: float
    target: str = "mac"

    @classmethod
    def from_file(cls, path: Path, *, run_id: str, users: int, minutes: float, seed: int,
                  model: str, budget: float | None = None, target: str = "mac") -> LoadConfig:
        if model not in MODELS:
            raise ValueError(f"model must be one of {MODELS}")
        if model == "real" and (budget is None or budget <= 0):
            raise ValueError("a real-model run needs a budget in dollars (rule B3)")
        if users < 1 or minutes <= 0:
            raise ValueError("users and minutes must be positive")
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(run_id=run_id, users=users, minutes=minutes, seed=seed, model=model,
                   budget=budget, multi_turn_share=float(raw["multi_turn_share"]),
                   max_turns=int(raw["max_turns"]), think_s=float(raw["think_s"]),
                   sessions_per_user_per_minute=float(raw["sessions_per_user_per_minute"]),
                   fake_model_delay_s=float(raw.get("fake_model_delay_s", 0)), target=target)


def load_tasks(path: Path = CONFIG_FILE) -> list[Task]:
    """The task mix; ValueError naming a bad patient code, an empty pool or a bad weight."""
    tasks = []
    for raw in yaml.safe_load(path.read_text(encoding="utf-8"))["tasks"]:
        label = raw["label"]
        if float(raw["weight"]) <= 0 or not raw["questions"] or not raw["staff"]:
            raise ValueError(f"task {label}: needs a positive weight, staff and questions")
        staff = {}
        for staff_id, codes in raw["staff"].items():
            unknown = [c for c in codes if c not in PATIENTS]
            if unknown:
                raise ValueError(f"task {label}: unknown patient code(s) {unknown}")
            staff[str(staff_id)] = tuple(PATIENTS[c] for c in codes)
        tasks.append(Task(label, float(raw["weight"]), staff, tuple(raw["questions"])))
    return tasks


@dataclass(frozen=True)
class PlannedSession:
    session_id: str
    start_s: float
    sim_user: str
    staff_id: str
    patient_id: str
    task: str
    questions: tuple[str, ...]
    think_s: tuple[float, ...]  # the wait before each turn after the first


def plan_sessions(config: LoadConfig, tasks: list[Task]) -> list[PlannedSession]:
    """Poisson arrivals over the run; the same config and seed give the same plan."""
    rng = random.Random(config.seed)
    rate = config.users * config.sessions_per_user_per_minute / 60  # sessions a second
    end, t, plan = config.minutes * 60, 0.0, []
    weights = [task.weight for task in tasks]
    while True:
        t += rng.expovariate(rate)
        if t >= end:
            return plan
        task = rng.choices(tasks, weights)[0]
        staff_id = rng.choice(sorted(task.staff))
        patient_id = rng.choice(task.staff[staff_id])
        turns = (rng.randint(2, config.max_turns) if rng.random() < config.multi_turn_share
                 else 1)
        pool = list(task.questions)
        questions = (tuple(rng.sample(pool, turns)) if turns <= len(pool)
                     else tuple(rng.choice(pool) for _ in range(turns)))
        think = tuple(rng.expovariate(1 / config.think_s) for _ in range(turns - 1))
        sim_user = f"{staff_id}-u{rng.randrange(max(1, config.users // 2)):02d}"
        plan.append(PlannedSession(f"{config.run_id}-s{len(plan) + 1:05d}", t, sim_user,
                                   staff_id, patient_id, task.label, questions, think))


# --- The store ---------------------------------------------------------------------------


def init_chat_load(target: Target) -> None:
    with connect(target) as conn:
        for sql in POSTGRES_SCHEMA if is_postgres(target) else SQLITE_SCHEMA:
            conn.execute(sql)
        conn.commit()


def run_spend(target: Target, run_id: str) -> float:
    """Real dollars spent on this run's questions, from the shared spend ledger."""
    with connect(target) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(s.usd), 0) FROM spend s WHERE s.real AND s.status = 'spent'"
            " AND s.request_id IN (SELECT request_id FROM chat_load WHERE run_id = ?)",
            (run_id,)).fetchone()
    return float(row[0])


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# --- The run -----------------------------------------------------------------------------


class Clock(Protocol):
    def now(self) -> float: ...
    def sleep(self, seconds: float) -> None: ...


class RealClock:
    def now(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


@dataclass
class LoadSummary:
    run_id: str
    sessions_planned: int
    sessions_started: int = 0
    sessions_finished: int = 0
    questions: int = 0
    errors: int = 0
    stop_reason: str = "finished"
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def public(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "lock"}


def run_load(config: LoadConfig, plan: list[PlannedSession], post: Post, store: Target,
             clock: Clock, *, spent: Callable[[], float] | None = None,
             report: Callable[[dict[str, Any]], None] | None = None) -> LoadSummary:
    """Play the plan with up to config.users questions in flight; one row per question.
    Stops at the end of the run, at the budget, or when SCIA is paused (rules B3, B8)."""
    if spent is None:
        def spent() -> float:
            return run_spend(store, config.run_id)
    summary = LoadSummary(config.run_id, len(plan))
    stop = threading.Event()
    write = threading.Lock()

    def halt(reason: str) -> None:
        with summary.lock:
            if not stop.is_set():
                summary.stop_reason = reason
                stop.set()

    def record(session: PlannedSession, turn: int, role: str, started_at: str,
               seconds: float, status: int, outcome: str, request_id: str | None,
               cited: int | None) -> None:
        with write, connect(store) as conn:
            conn.execute(
                "INSERT INTO chat_load (run_id, session_id, turn, sim_user, staff_id, role,"
                " patient_id, task, started_at, seconds, http_status, outcome, request_id,"
                " cited) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (config.run_id, session.session_id, turn, session.sim_user, session.staff_id,
                 role, session.patient_id, session.task, started_at, round(seconds, 4),
                 status, outcome, request_id, cited))
            conn.commit()

    def play(session: PlannedSession) -> None:
        if stop.is_set():
            return
        with summary.lock:
            summary.sessions_started += 1
        status, user = post("/api/login", {"staff_id": session.staff_id}, None)
        if status != 200:
            with summary.lock:
                summary.errors += 1
            return
        token, role = user["token"], user.get("role", "")
        for turn, question in enumerate(session.questions, 1):
            if turn > 1:
                clock.sleep(session.think_s[turn - 2])
            if stop.is_set():
                return
            started_at, t0 = _now(), clock.now()
            try:
                status, body = post("/api/ask", {"patient_id": session.patient_id,
                                                 "question": question}, token)
            except (TimeoutError, OSError):
                status, body = 0, {}
            seconds = max(clock.now() - t0, 0.0)
            if status == 0:
                outcome = "timeout"
            elif status != 200:
                outcome = "error"
            elif body.get("stopped") == PAUSED:
                outcome = PAUSED
            else:
                outcome = "answered"
            cited = None
            if session.task == CHART_REVIEW and outcome == "answered":
                # The answer goes to the citation check and is then dropped; only yes or
                # no is kept (rule B6).
                code, check = post("/api/metrics/cites", {"patient_id": session.patient_id,
                                                          "answer": body.get("answer", "")},
                                   token)
                cited = int(bool(check.get("passed"))) if code == 200 else None
            record(session, turn, role, started_at, seconds, status, outcome,
                   body.get("request_id"), cited)
            with summary.lock:
                summary.questions += 1
                summary.errors += outcome in ("error", "timeout")
            if outcome == PAUSED:
                halt(PAUSED)
                return
            if config.budget is not None and spent() >= config.budget:
                halt("budget")
                return
        with summary.lock:
            summary.sessions_finished += 1

    with connect(store) as conn:
        conn.execute(
            "INSERT INTO chat_load_runs (run_id, started_at, users, minutes, model, budget,"
            " seed, target, status, sessions_planned) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (config.run_id, _now(), config.users, config.minutes, config.model, config.budget,
             config.seed, config.target, "running", len(plan)))
        conn.commit()
    start, last_report = clock.now(), clock.now()
    with ThreadPoolExecutor(max_workers=config.users) as pool:
        for session in plan:
            wait = start + session.start_s - clock.now()
            while wait > 0 and not stop.is_set():
                step = min(wait, 1.0)
                clock.sleep(step)
                wait -= step
            if stop.is_set():
                break
            pool.submit(play, session)
            if report and clock.now() - last_report >= 30:
                last_report = clock.now()
                with summary.lock:
                    report(summary.public())
    with connect(store) as conn:
        conn.execute("UPDATE chat_load_runs SET finished_at = ?, status = ?, stop_reason = ?"
                     " WHERE run_id = ?", (_now(), "finished", summary.stop_reason,
                                           config.run_id))
        conn.commit()
    return summary


# --- Command line ------------------------------------------------------------------------


def http_post(base: str, timeout_s: float) -> Post:
    def post(path: str, body: dict[str, Any], token: str | None) -> tuple[int, dict]:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(base + path, json.dumps(body).encode(), headers,
                                         method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout_s) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, {}
    return post


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Run a chat-load simulation against SCIA.")
    p.add_argument("--run-id", required=True)
    p.add_argument("--users", type=int, default=10)
    p.add_argument("--minutes", type=float, default=30)
    p.add_argument("--model", choices=MODELS, default="fake")
    p.add_argument("--budget", type=float)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--target", default="mac")
    p.add_argument("--base", default="http://scia-web.scia.svc.cluster.local:8000")
    p.add_argument("--timeout", type=float, default=120)
    args = p.parse_args(argv)
    store = os.environ.get("SCIA_DATABASE_URL", "")
    if not store:
        print("SCIA_DATABASE_URL is not set", file=sys.stderr)
        return 2
    config = LoadConfig.from_file(CONFIG_FILE, run_id=args.run_id, users=args.users,
                                  minutes=args.minutes, seed=args.seed, model=args.model,
                                  budget=args.budget, target=args.target)
    plan = plan_sessions(config, load_tasks())
    questions = sum(len(s.questions) for s in plan)
    print(json.dumps({"event": "plan", "run_id": config.run_id, "sessions": len(plan),
                      "questions": questions, "users": config.users,
                      "minutes": config.minutes, "model": config.model,
                      "estimate_usd": round(questions * REAL_USD_PER_QUESTION, 2)
                      if config.model == "real" else 0}), flush=True)
    init_chat_load(store)
    summary = run_load(config, plan, http_post(args.base, args.timeout), store, RealClock(),
                       report=lambda s: print(json.dumps({"event": "progress", **s}),
                                              flush=True))
    print(json.dumps({"event": "done", **summary.public()}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
