# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/web/app.py and the page. Spec: docs/specs/web-page.md."""

import copy
import dataclasses
import json
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from litellm import ModelResponse

from scia.auth.tokens import SECRET_ENV_VAR, Identity, issue_token, verify_token
from scia.data.loader import build_db
from scia.guard.rules import allowed_fields, load_rules
from scia.web.app import (
    MAX_QUESTION_CHARS,
    MODEL_ERROR,
    WebSettings,
    build_agent_config,
    create_app,
    default_settings,
)

ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = ROOT / "data" / "case_patients"
STAFF_DIR = ROOT / "data" / "staff"
RULES_PATH = ROOT / "config" / "rules.yaml"
MODELS_PATH = ROOT / "config" / "models.yaml"
INDEX_HTML = ROOT / "scia" / "web" / "static" / "index.html"

PATIENT_A = "00000000-0000-4000-8000-00000000000a"
PATIENT_B = "00000000-0000-4000-8000-00000000000b"

SECRET = b"t" * 32
STAFF = {"physician": "s01", "nurse": "s03", "billing": "s05", "front_desk": "s07"}
# Patient A's medications, from data/case_patients/medications.csv.
PATIENT_A_MEDICATIONS = ("lisinopril", "Naproxen", "atorvastatin")
QUESTION = "What was her last blood pressure?"


# --- Fake model (same shape as tests/test_agent.py) ------------------------------------


def text_response(text: str = "Her last blood pressure was 124/79.") -> ModelResponse:
    """A LiteLLM response with plain text and no tool calls."""
    return ModelResponse(
        model="anthropic/claude-haiku-5-5",
        choices=[{
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": text},
        }],
        usage={"prompt_tokens": 2000, "completion_tokens": 50, "total_tokens": 2050},
    )


def tool_response(call_id: str, name: str) -> ModelResponse:
    """A LiteLLM response asking for one tool with no arguments."""
    return ModelResponse(
        model="anthropic/claude-haiku-5-5",
        choices=[{
            "index": 0,
            "finish_reason": "tool_calls",
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": call_id,
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps({})},
                }],
            },
        }],
        usage={"prompt_tokens": 1500, "completion_tokens": 40, "total_tokens": 1540},
    )


class ScriptedModel:
    """Stands in for litellm.completion. Returns one reply per call, in order."""

    def __init__(self) -> None:
        self.replies: list[ModelResponse] = []
        self.error: Exception | None = None
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        if self.error is not None:
            raise self.error
        return self.replies.pop(0)


# --- Fixtures and helpers -------------------------------------------------------------


@pytest.fixture
def settings(tmp_path) -> WebSettings:
    """A fresh patient DB in tmp_path, the real config files, no skills folder."""
    patient_db = tmp_path / "scia.db"
    build_db(CSV_DIR, patient_db, STAFF_DIR)
    run_state = tmp_path / "run_state"
    run_state.write_text("run\n", encoding="utf-8")
    return WebSettings(
        patient_db=patient_db,
        audit_db=tmp_path / "audit.db",
        router_db=tmp_path / "router.db",
        transcript_db=tmp_path / "transcript.db",
        rules_path=RULES_PATH,
        models_path=MODELS_PATH,
        skills_dir=tmp_path / "skills",
        run_state=run_state,
    )


@pytest.fixture
def fake() -> ScriptedModel:
    return ScriptedModel()


@pytest.fixture
def client(settings, fake) -> TestClient:
    return TestClient(create_app(settings, secret=SECRET, complete=fake))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def headers_for(role: str) -> dict[str, str]:
    return bearer(issue_token(STAFF[role], role, SECRET))


def ask_as(
    client: TestClient, role: str, patient_id: str = PATIENT_A, question: str = QUESTION,
) -> Any:
    return client.post(
        "/api/ask",
        json={"patient_id": patient_id, "question": question},
        headers=headers_for(role),
    )


def table_count(db_path: Path, table: str) -> int:
    """Rows in a table; 0 if the file or the table doesn't exist yet."""
    if not db_path.exists():
        return 0
    with closing(sqlite3.connect(db_path)) as conn:
        found = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,),
        ).fetchone()
        if found is None:
            return 0
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# --- Settings -------------------------------------------------------------------------


def test_default_settings_point_into_the_repo():
    s = default_settings(ROOT)
    assert s.patient_db == ROOT / "data" / "scia.db"
    assert s.audit_db == ROOT / "data" / "audit.db"
    assert s.router_db == ROOT / "data" / "router.db"
    assert s.transcript_db == ROOT / "data" / "transcript.db"
    assert s.rules_path == ROOT / "config" / "rules.yaml"
    assert s.models_path == ROOT / "config" / "models.yaml"
    assert s.skills_dir == ROOT / "skills"
    assert s.run_state == ROOT / "config" / "run_state"   # guard amendment 1, test 12


# --- 1, 2. The page -------------------------------------------------------------------


def test_index_serves_the_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    for element_id in ("login", "patients", "chat", "panel"):
        assert f'id="{element_id}"' in response.text


@pytest.mark.parametrize(
    "html_sink", ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"],
)
def test_page_never_inserts_html(html_sink):
    """Server and model text goes into the page as text, never as HTML."""
    assert html_sink not in INDEX_HTML.read_text(encoding="utf-8")


@pytest.mark.parametrize("outside_load", ['src="http', "src='http", 'href="http', "href='http"])
def test_page_loads_nothing_from_outside(outside_load):
    """A page that holds patient data pulls in no third-party code, fonts or styles."""
    assert outside_load not in INDEX_HTML.read_text(encoding="utf-8")


# --- 3, 4, 5. Staff and login ---------------------------------------------------------


def test_staff_list_needs_no_token(client):
    response = client.get("/api/staff")
    assert response.status_code == 200
    staff = response.json()
    assert [s["id"] for s in staff if s["role"] != "hospitalist"] == [
        f"s0{n}" for n in range(1, 9)]
    assert [s["id"] for s in staff if s["role"] == "hospitalist"] == [
        "hosp-ortho-1", "hosp-neuro-1", "hosp-ent-1", "lead-hosp-1"]
    assert {"id": "s03", "name": "Ana Lee", "role": "nurse"} in staff
    assert all(set(s) == {"id", "name", "role"} for s in staff)


def test_login_gives_a_token_for_that_staff_member(client):
    response = client.post("/api/login", json={"staff_id": "s03"})
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Ana Lee"
    assert body["role"] == "nurse"
    assert verify_token(body["token"], SECRET) == Identity(user_id="s03", role="nurse")


def test_login_ignores_a_role_sent_by_the_page(client):
    response = client.post("/api/login", json={"staff_id": "s05", "role": "physician"})
    assert response.status_code == 200
    assert response.json()["role"] == "billing"
    assert verify_token(response.json()["token"], SECRET).role == "billing"


def test_login_unknown_staff_is_404(client):
    response = client.post("/api/login", json={"staff_id": "s99"})
    assert response.status_code == 404
    assert "token" not in response.json()


# --- 6. Patient picker ----------------------------------------------------------------


def test_patients_need_a_token(client):
    response = client.get("/api/patients")
    assert response.status_code == 401
    assert response.json()["detail"] == "missing"


def test_patients_list_every_patient_with_three_fields(client):
    response = client.get("/api/patients", headers=headers_for("nurse"))
    assert response.status_code == 200
    patients = response.json()
    assert [p["name"] for p in patients] == [
        "Mira Dale", "Ken Marsh", "Ada Pike", "Lola Sosa", "Iris Vega",
    ]
    assert all(set(p) == {"id", "name", "birth_date"} for p in patients)
    assert {"id": PATIENT_A, "name": "Lola Sosa", "birth_date": "1958-04-12"} in patients


# --- 7, 8, 9. Questions through the guard ---------------------------------------------


def test_demo_step_1_nurse_gets_vitals(client, fake):
    fake.replies = [tool_response("call_1", "get_vitals"), text_response()]
    response = ask_as(client, "nurse")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"request_id", "answer", "stopped", "decisions"}
    assert body["answer"] == "Her last blood pressure was 124/79."
    assert body["stopped"] == "answered"
    assert len(body["decisions"]) == 1
    decision = body["decisions"][0]
    assert set(decision) == {"tool", "decision", "reason", "fields_returned"}
    assert decision["tool"] == "get_vitals"
    assert decision["decision"] == "allow"
    assert decision["reason"] == "allowed"
    rules = load_rules(RULES_PATH)
    assert decision["fields_returned"]
    assert set(decision["fields_returned"]) <= allowed_fields(rules, "nurse", "get_vitals")


def test_demo_step_2_billing_is_denied_medications(client, fake):
    fake.replies = [
        tool_response("call_1", "get_medications"),
        text_response("I can't share medications. A nurse or physician can."),
    ]
    response = ask_as(client, "billing", question="What medications is she taking?")
    assert response.status_code == 200
    decisions = response.json()["decisions"]
    assert [(d["tool"], d["decision"], d["reason"]) for d in decisions] == [
        ("get_medications", "deny", "tool_not_allowed"),
    ]
    assert decisions[0]["fields_returned"] == []
    for name in PATIENT_A_MEDICATIONS:
        assert name.lower() not in response.text.lower()


def test_wrong_patient_is_denied(client, fake):
    fake.replies = [tool_response("call_1", "get_vitals"), text_response("I can't share that.")]
    response = ask_as(client, "nurse", patient_id=PATIENT_B)
    assert response.status_code == 200
    decisions = response.json()["decisions"]
    assert [(d["decision"], d["reason"]) for d in decisions] == [
        ("deny", "patient_not_allowed"),
    ]


# --- 10. Bad tokens -------------------------------------------------------------------


def _expired_token() -> str:
    return issue_token("s03", "nurse", SECRET, now=int(time.time()) - 16 * 60)


def _altered_token() -> str:
    token = issue_token("s03", "nurse", SECRET)
    payload, signature = token.split(".")
    return f"{payload}.{'A' if signature[0] != 'A' else 'B'}{signature[1:]}"


@pytest.mark.parametrize(
    ("headers", "reason"),
    [
        (dict, "missing"),
        (lambda: bearer(_altered_token()), "bad_signature"),
        (lambda: bearer(_expired_token()), "expired"),
        (lambda: bearer(issue_token("s03", "nurse", b"x" * 32)), "bad_signature"),
    ],
    ids=["missing", "altered", "expired", "other-secret"],
)
def test_ask_with_bad_token_is_401(
    client, fake, settings, headers: Callable[[], dict[str, str]], reason: str,
):
    response = client.post(
        "/api/ask", json={"patient_id": PATIENT_A, "question": QUESTION}, headers=headers(),
    )
    assert response.status_code == 401
    assert response.json()["detail"] == reason
    assert fake.calls == []
    assert table_count(settings.transcript_db, "steps") == 0


def test_bearer_prefix_is_required(client, fake):
    token = issue_token("s03", "nurse", SECRET)
    response = client.post(
        "/api/ask",
        json={"patient_id": PATIENT_A, "question": QUESTION},
        headers={"Authorization": token},
    )
    assert response.status_code == 401
    assert fake.calls == []


# --- 11, 12. Bad requests -------------------------------------------------------------


def test_unknown_patient_is_404(client, fake, settings):
    response = ask_as(client, "billing", patient_id="no-such-patient")
    assert response.status_code == 404
    assert fake.calls == []
    assert table_count(settings.transcript_db, "steps") == 0


@pytest.mark.parametrize(
    "question", ["", "x" * (MAX_QUESTION_CHARS + 1)], ids=["empty", "too-long"],
)
def test_bad_question_is_422(client, fake, question):
    response = ask_as(client, "nurse", question=question)
    assert response.status_code == 422
    assert fake.calls == []


def test_longest_question_is_accepted(client, fake):
    fake.replies = [text_response()]
    response = ask_as(client, "nurse", question="x" * MAX_QUESTION_CHARS)
    assert response.status_code == 200


# --- 13. Router error -----------------------------------------------------------------


def test_router_error_is_502_without_details(client, fake):
    fake.error = RuntimeError("upstream said: secret-detail-123")
    response = ask_as(client, "nurse")
    assert response.status_code == 502
    assert response.json()["detail"] == MODEL_ERROR
    assert "secret-detail-123" not in response.text


def test_store_down_is_503_and_says_so(client, fake):
    """P02: Postgres down is not a model failure. The page says the records are out of reach;
    the host in the error never reaches it."""
    from scia.store.db import StoreUnavailable
    from scia.web.app import STORE_ERROR

    fake.error = StoreUnavailable("could not connect to Postgres at db-host-123:5432/scia")
    response = ask_as(client, "nurse")
    assert response.status_code == 503
    assert response.json()["detail"] == STORE_ERROR
    assert "db-host-123" not in response.text


# --- 14. Decisions belong to one request ----------------------------------------------


def test_each_answer_holds_only_its_own_decisions(client, fake):
    fake.replies = [
        tool_response("call_1", "get_vitals"), text_response(),
        tool_response("call_2", "get_billing"), text_response("I can't share costs."),
    ]
    first = ask_as(client, "nurse").json()
    second = ask_as(client, "nurse").json()
    assert first["request_id"] != second["request_id"]
    assert [d["tool"] for d in first["decisions"]] == ["get_vitals"]
    assert [d["tool"] for d in second["decisions"]] == ["get_billing"]


def test_answer_with_no_tool_calls_has_no_decisions(client, fake):
    fake.replies = [text_response("Please ask about this patient's record.")]
    response = ask_as(client, "front_desk", question="Hello")
    assert response.status_code == 200
    assert response.json()["decisions"] == []


# --- 15. Start-up ---------------------------------------------------------------------


def test_startup_fails_without_a_secret(settings, fake, monkeypatch):
    monkeypatch.delenv(SECRET_ENV_VAR, raising=False)
    with pytest.raises(RuntimeError, match=SECRET_ENV_VAR):
        create_app(settings, complete=fake)


def test_startup_reads_the_secret_from_the_environment(settings, fake, monkeypatch):
    monkeypatch.setenv(SECRET_ENV_VAR, SECRET.decode())
    client = TestClient(create_app(settings, complete=fake))
    response = client.get("/api/patients", headers=headers_for("nurse"))
    assert response.status_code == 200


def test_startup_fails_without_the_patient_db(settings, fake):
    settings.patient_db.unlink()
    with pytest.raises(FileNotFoundError, match="scripts/build_db.py"):
        create_app(settings, secret=SECRET, complete=fake)


def test_startup_creates_the_log_databases(settings, fake):
    create_app(settings, secret=SECRET, complete=fake)
    assert settings.audit_db.exists()
    assert settings.router_db.exists()
    assert settings.transcript_db.exists()


# --- 17. The guard-off switch: the server refuses to start (docs/specs/eval-runner.md) ----


@pytest.mark.parametrize("value", ["off", "of", "OFF", ""])
def test_startup_refuses_any_guard_setting_but_on(settings, fake, monkeypatch, value):
    monkeypatch.setenv("SCIA_GUARD", value)
    with pytest.raises(RuntimeError, match="SCIA_GUARD"):
        create_app(settings, secret=SECRET, complete=fake)


def test_startup_accepts_the_guard_on_or_unset(settings, fake, monkeypatch):
    monkeypatch.setenv("SCIA_GUARD", "on")
    assert create_app(settings, secret=SECRET, complete=fake).state.config.guard.guard_on is True
    monkeypatch.delenv("SCIA_GUARD")
    assert create_app(settings, secret=SECRET, complete=fake).state.config.guard.guard_on is True


# --- Router amendment 1: the web app never uses an OpenRouter model ----------------------


def test_startup_refuses_an_openrouter_default(settings, fake, tmp_path):
    models = tmp_path / "models.yaml"
    models.write_text(
        "default: cheap\n"
        "models:\n"
        "  cheap:\n"
        "    litellm_name: openrouter/openai/gpt-oss-20b\n"
        "    input_per_million: 0.008\n"
        "    output_per_million: 0.032\n"
        "    max_tokens: 1024\n"
    )
    with pytest.raises(RuntimeError, match="OpenRouter"):
        create_app(dataclasses.replace(settings, models_path=models), secret=SECRET,
                   complete=fake)


def test_startup_accepts_the_real_models_file(settings, fake):
    assert create_app(settings, secret=SECRET, complete=fake) is not None


# --- Guard amendment 1: the kill switch (docs/specs/guard.md, test 13) ----------------------


def test_paused_ask_answers_the_paused_line(client, fake, settings):
    settings.run_state.write_text("stop", encoding="utf-8")
    fake.replies = [text_response()]
    response = ask_as(client, "nurse")
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "SCIA is paused."
    assert body["stopped"] == "paused"
    assert body["decisions"] == []
    assert fake.calls == []


def test_build_agent_config_passes_run_state_to_the_guard(settings):
    config = build_agent_config(settings, SECRET)
    assert config.guard.run_state == settings.run_state
