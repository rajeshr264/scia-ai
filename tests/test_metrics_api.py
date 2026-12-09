# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The live metrics dashboard's API. Spec: docs/specs/chat-load-and-metrics.md, Part C.
A seeded run whose numbers are known; every table in one SQLite file, as in Postgres."""

import dataclasses
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scia.audit.log import init_audit_db
from scia.auth.tokens import issue_token
from scia.router.router import init_router_db
from scia.sim.chatload import init_chat_load
from scia.store.db import connect
from scia.web.app import create_app
from scia.web.metrics import CHATEHR, percentile, run_metrics
from tests.test_web import SECRET, ScriptedModel, settings  # noqa: F401 - fixture

A = "00000000-0000-4000-8000-00000000000a"
B = "00000000-0000-4000-8000-00000000000b"

# (session, turn, user, staff, role, patient, task, started_at, seconds, status, outcome,
#  request_id, cited)
QUESTIONS = [
    ("s1", 1, "s01-u00", "s01", "physician", A, "summary", "2026-12-08T10:00:05Z", 1.0, 200,
     "answered", "r1", None),
    ("s1", 2, "s01-u00", "s01", "physician", A, "summary", "2026-12-08T10:00:40Z", 2.0, 200,
     "answered", "r2", None),
    ("s2", 1, "s05-u00", "s05", "billing", A, "held_back", "2026-12-08T10:01:10Z", 3.0, 200,
     "answered", "r3", None),
    ("s3", 1, "s03-u01", "s03", "nurse", B, "record_review", "2026-12-08T10:01:20Z", 4.0, 502,
     "error", None, None),
    ("s4", 1, "s01-u01", "s01", "physician", B, "chart_review", "2026-12-08T10:02:30Z", 10.0,
     200, "answered", "r5", 1),
]
# request_id -> [(model, input_tokens, output_tokens, cost_usd)]
CALLS = {
    "r1": [("anthropic/claude-haiku-5-5", 1000, 100, 0.0015), ("anthropic/claude-haiku-5-5",
                                                               1200, 50, 0.0016)],
    "r2": [("anthropic/claude-haiku-5-5", 900, 60, 0.0010)],
    "r3": [("anthropic/claude-haiku-5-5", 800, 40, 0.0009)],
    "r5": [("anthropic/claude-haiku-5-5", 3000, 400, 0.0050)],
}
# request_id -> [(tool, decision, reason)]
AUDIT = {
    "r1": [("get_visits", "allow", "allowed")],
    "r2": [("get_medications", "allow", "allowed")],
    "r3": [("get_medications", "deny", "tool_not_allowed")],
    "r5": [("get_visits", "allow", "allowed"), ("get_diagnoses", "allow", "allowed"),
           ("get_medications", "allow", "allowed")],
}


@pytest.fixture
def store(tmp_path) -> Path:
    db = tmp_path / "all.db"
    init_chat_load(db)
    init_router_db(db)
    init_audit_db(db)
    with connect(db) as conn:
        conn.execute(
            "INSERT INTO chat_load_runs (run_id, started_at, finished_at, users, minutes,"
            " model, budget, seed, target, status, stop_reason, sessions_planned)"
            " VALUES ('L1', '2026-12-08T10:00:00Z', '2026-12-08T10:03:00Z', 4, 3, 'real',"
            " 1.0, 7, 'mac', 'finished', 'finished', 4)")
        for q in QUESTIONS:
            conn.execute(
                "INSERT INTO chat_load (run_id, session_id, turn, sim_user, staff_id, role,"
                " patient_id, task, started_at, seconds, http_status, outcome, request_id,"
                " cited) VALUES ('L1', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", q)
        for rid, calls in CALLS.items():
            for model, tin, tout, cost in calls:
                conn.execute(
                    "INSERT INTO calls (time, request_id, model_alias, model, input_tokens,"
                    " output_tokens, seconds, cost_usd, status) VALUES"
                    " ('t', ?, 'haiku', ?, ?, ?, 0.5, ?, 'ok')", (rid, model, tin, tout, cost))
        for rid, rows in AUDIT.items():
            for tool, decision, reason in rows:
                conn.execute(
                    "INSERT INTO audit (time, request_id, user_id, role, agent_id,"
                    " agent_version, called_by, patient_id, tool, decision, reason,"
                    " fields_returned) VALUES ('t', ?, 'u', 'r', 'scia', '5', 'agent', ?, ?,"
                    " ?, ?, '[]')", (rid, A, tool, decision, reason))
        conn.commit()
    return db


def test_percentile_is_nearest_rank():
    assert percentile([], 50) is None
    assert percentile([5.0], 95) == 5.0
    assert percentile([1, 2, 3, 4, 10], 50) == 3
    assert percentile([1, 2, 3, 4, 10], 95) == 10


def test_totals(store):
    t = run_metrics(store, "L1")["totals"]
    assert t["questions"] == 5
    assert t["sessions"] == 4
    assert t["users"] == 4
    assert t["patients"] == 2
    assert t["errors"] == 1 and t["error_rate"] == pytest.approx(0.2)
    assert t["latency_p50_s"] == 3.0 and t["latency_p95_s"] == 10.0
    assert t["input_tokens"] == 6900 and t["output_tokens"] == 650
    assert t["cost_usd"] == pytest.approx(0.0100)
    assert t["cost_per_question_usd"] == pytest.approx(0.0100 / 4)  # answered questions
    assert t["multi_turn_share"] == pytest.approx(0.25)
    assert t["chart_reviews_checked"] == 1 and t["chart_reviews_cited"] == 1


def test_per_minute(store):
    minutes = run_metrics(store, "L1")["per_minute"]
    assert [m["minute"] for m in minutes] == ["10:00", "10:01", "10:02"]
    assert [m["questions"] for m in minutes] == [2, 2, 1]
    assert [m["errors"] for m in minutes] == [0, 1, 0]
    assert [m["active_users"] for m in minutes] == [1, 2, 1]
    assert minutes[0]["input_tokens"] == 3100
    assert minutes[0]["latency_p95_s"] == 2.0


def test_breakdowns(store):
    m = run_metrics(store, "L1")
    assert {t["task"]: t["questions"] for t in m["tasks"]} == {
        "summary": 2, "held_back": 1, "record_review": 1, "chart_review": 1}
    assert {r["tool"]: r["sessions"] for r in m["record_kinds"]} == {
        "get_visits": 2, "get_medications": 2, "get_diagnoses": 1}
    assert {(g["decision"], g["reason"]): g["count"] for g in m["guard"]} == {
        ("allow", "allowed"): 5, ("deny", "tool_not_allowed"): 1}
    assert {o["outcome"]: o["count"] for o in m["outcomes"]} == {"answered": 4, "error": 1}
    assert m["models"] == [{"model": "anthropic/claude-haiku-5-5", "questions": 4}]


def test_histograms_count_every_answered_question(store):
    m = run_metrics(store, "L1")
    assert sum(b["count"] for b in m["latency_hist"]) == 5
    assert sum(b["count"] for b in m["tokens_hist"]) == 4
    assert all(b["lo"] < b["hi"] for b in m["latency_hist"] + m["tokens_hist"])


def test_chatehr_figures_come_with_their_source():
    assert CHATEHR["cost_per_question_usd"] == 0.16
    assert "2602.00074" in CHATEHR["source"]


def test_an_unknown_run_is_none(store):
    assert run_metrics(store, "nope") is None


def test_no_patient_ids_or_text_in_the_metrics(store):
    text = json.dumps(run_metrics(store, "L1"))
    assert A not in text and B not in text


# --- routes ------------------------------------------------------------------------------


@pytest.fixture
def client(settings, store):  # noqa: F811
    app = create_app(dataclasses.replace(settings, use_cases_path=None), secret=SECRET,
                     complete=ScriptedModel())
    app.state.metrics_target = store
    return TestClient(app)


def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token('s07', 'front_desk', SECRET)}"}


def test_routes_need_a_token(client):
    assert client.get("/api/metrics/runs").status_code == 401
    assert client.get("/api/metrics", params={"run_id": "L1"}).status_code == 401


def test_runs_list_and_one_run(client):
    runs = client.get("/api/metrics/runs", headers=auth()).json()
    assert [r["run_id"] for r in runs] == ["L1"]
    body = client.get("/api/metrics", params={"run_id": "L1"}, headers=auth()).json()
    assert body["totals"]["questions"] == 5
    assert body["chatehr"]["cost_per_question_usd"] == 0.16
    assert client.get("/api/metrics", params={"run_id": "x"}, headers=auth()).status_code == 404


def test_without_postgres_there_are_no_runs(settings):  # noqa: F811
    app = create_app(dataclasses.replace(settings, use_cases_path=None), secret=SECRET,
                     complete=ScriptedModel())
    assert TestClient(app).get("/api/metrics/runs", headers=auth()).json() == []


def test_the_citation_check_answers_only_yes_or_no(client):
    body = client.post("/api/metrics/cites", headers=auth(), json={
        "patient_id": A, "answer": "Recent visits: follow-up on 2026-09-02."}).json()
    assert body == {"passed": False}
    assert client.post("/api/metrics/cites", json={"patient_id": A, "answer": ""}
                       ).status_code == 401


def test_the_page_has_a_metrics_view():
    page = (Path(__file__).resolve().parent.parent / "scia" / "web" / "static"
            / "index.html").read_text(encoding="utf-8")
    assert 'id="metrics"' in page and "/api/metrics" in page
