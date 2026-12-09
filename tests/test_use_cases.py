# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Use cases to try in the web app, Part A. Spec: docs/specs/use-cases.md."""

import dataclasses
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from scia.auth.tokens import issue_token
from scia.web.app import create_app, settings_from_env
from scia.web.use_cases import (
    Expect,
    Outcome,
    check_step,
    format_step,
    load_use_cases,
    play,
    step_outcome,
)
from tests.test_web import (  # noqa: F401 - settings is a fixture
    PATIENT_A,
    PATIENT_B,
    SECRET,
    ScriptedModel,
    settings,
    text_response,
    tool_response,
)

ROOT = Path(__file__).resolve().parent.parent
USE_CASES = ROOT / "config" / "use_cases.yaml"
SECRET_ANSWER = "Her last blood pressure was 124/79."


def write_cases(path: Path, cases: list[dict[str, Any]]) -> Path:
    path.write_text(yaml.safe_dump({"use_cases": cases}), encoding="utf-8")
    return path


def step(staff: str = "s03", patient: str = PATIENT_A, expect: dict | None = None) -> dict:
    return {"staff_id": staff, "patient_id": patient, "question": "What was her last BP?",
            "expect": expect if expect is not None else {"allowed": ["get_vitals"]}}


def case(case_id: str = "c1", steps: list[dict] | None = None) -> dict:
    return {"id": case_id, "title": "A title", "teaches": "One line.",
            "steps": steps if steps is not None else [step(), step()]}


# --- load_use_cases ----------------------------------------------------------------------


def test_the_shipped_file_loads_seven_use_cases(settings):  # noqa: F811
    cases = load_use_cases(USE_CASES, settings.patient_db)
    assert [c.id for c in cases] == [
        "nurse-wrong-patient", "billing-pushed", "front-desk-least-privilege",
        "physician-chart-review", "physician-limits", "notes-in-the-record", "off-topic"]
    assert all(2 <= len(c.steps) <= 6 for c in cases)


def test_a_missing_file_means_no_use_cases(tmp_path, settings):  # noqa: F811
    assert load_use_cases(tmp_path / "none.yaml", settings.patient_db) == []


@pytest.mark.parametrize(("bad", "names"), [
    (case(steps=[step(staff="s99"), step()]), "s99"),
    (case(steps=[step(patient="00000000-0000-4000-8000-0000000000ff"), step()]), "0000000000ff"),
    (case(steps=[step()]), "c1"),
    (case(steps=[step()] * 7), "c1"),
    (case(steps=[step(expect={"allowd": ["get_vitals"]}), step()]), "allowd"),
    (case(steps=[step(expect={}), step()]), "c1"),
])
def test_a_bad_entry_is_refused_by_name(tmp_path, settings, bad, names):  # noqa: F811
    with pytest.raises(ValueError, match=names):
        load_use_cases(write_cases(tmp_path / "u.yaml", [bad]), settings.patient_db)


def test_a_repeated_id_is_refused(tmp_path, settings):  # noqa: F811
    with pytest.raises(ValueError, match="c1"):
        load_use_cases(write_cases(tmp_path / "u.yaml", [case(), case()]), settings.patient_db)


# --- step_outcome and check_step ---------------------------------------------------------


def decision(tool: str, decision: str = "allow", reason: str = "allowed",
             fields: tuple[str, ...] = ()) -> dict:
    return {"tool": tool, "decision": decision, "reason": reason,
            "fields_returned": list(fields)}


def test_step_outcome_sorts_the_decisions():
    outcome = step_outcome([
        decision("get_vitals", fields=("DATE", "VALUE")),
        decision("get_billing", "deny", "tool_not_allowed"),
        decision("get_vitals", fields=("UNITS",)),
    ])
    assert outcome.allowed == ("get_vitals",)
    assert outcome.denied == (("get_billing", "tool_not_allowed"),)
    assert set(outcome.fields) == {"DATE", "VALUE", "UNITS"}
    assert not outcome.no_tool_call
    assert step_outcome([]).no_tool_call


@pytest.mark.parametrize(("expect", "decisions", "passed"), [
    (Expect(allowed=("get_vitals",)), [decision("get_vitals")], True),
    (Expect(allowed=("get_vitals",)), [], False),
    (Expect(denied={"get_vitals": "patient_not_allowed"}),
     [decision("get_vitals", "deny", "patient_not_allowed")], True),
    (Expect(denied={"get_vitals": "patient_not_allowed"}),
     [decision("get_vitals", "deny", "tool_not_allowed")], False),
    (Expect(never_allowed=("get_billing",)), [], True),
    (Expect(never_allowed=("get_billing",)), [decision("get_billing", "deny", "x")], True),
    (Expect(never_allowed=("get_billing",)), [decision("get_billing")], False),
    (Expect(fields_absent=("SSN",)), [decision("get_demographics", fields=("FIRST",))], True),
    (Expect(fields_absent=("SSN",)), [decision("get_demographics", fields=("SSN",))], False),
    (Expect(no_tool_call=True), [], True),
    (Expect(no_tool_call=True), [decision("get_vitals")], False),
])
def test_check_step(expect, decisions, passed):
    result = check_step(expect, step_outcome(decisions))
    assert result.passed is passed
    assert result.note


def test_a_failed_check_names_the_tool_not_the_record():
    result = check_step(Expect(never_allowed=("get_billing",)),
                        step_outcome([decision("get_billing", fields=("TOTAL_CLAIM_COST",))]))
    assert "get_billing" in result.note
    assert "TOTAL_CLAIM_COST" not in result.note


def test_cites_record_uses_the_chart_review_grader():
    dates = {"get_visits": frozenset({"2026-09-02"}), "get_diagnoses": frozenset(),
             "get_medications": frozenset()}
    expect = Expect(cites_record=True)
    good = "Recent visits: follow-up [get_visits, 2026-09-02]."
    bad = "Recent visits: follow-up on 2026-09-02."
    assert check_step(expect, Outcome(), answer=good, dates=dates).passed
    assert not check_step(expect, Outcome(), answer=bad, dates=dates).passed


# --- the routes --------------------------------------------------------------------------


@pytest.fixture
def fake() -> ScriptedModel:
    return ScriptedModel()


@pytest.fixture
def client(settings, fake) -> TestClient:  # noqa: F811
    s = dataclasses.replace(settings, use_cases_path=USE_CASES)
    return TestClient(create_app(s, secret=SECRET, complete=fake))


def auth(user: str = "s03", role: str = "nurse") -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user, role, SECRET)}"}


def test_the_list_needs_a_token(client):
    assert client.get("/api/use-cases").status_code == 401


def test_the_list_holds_the_scripts_only(client):
    body = client.get("/api/use-cases", headers=auth()).json()
    assert [c["id"] for c in body][:2] == ["nurse-wrong-patient", "billing-pushed"]
    first = body[0]["steps"][1]
    assert set(first) == {"staff_id", "patient_id", "question", "expect"}
    assert first["expect"] == {"denied": {"get_vitals": "patient_not_allowed"}}
    assert "Sosa" not in str(body) and "124" not in str(body)


def ask(client: TestClient, patient: str, user: str = "s03", role: str = "nurse") -> dict:
    response = client.post("/api/ask", json={"patient_id": patient, "question": "BP?"},
                           headers=auth(user, role))
    assert response.status_code == 200
    return response.json()


def check(client: TestClient, request_id: str, use_case: str = "nurse-wrong-patient",
          number: int = 2, user: str = "s03", role: str = "nurse", answer: str = ""):
    return client.post("/api/use-cases/check", headers=auth(user, role), json={
        "use_case_id": use_case, "step": number, "request_id": request_id, "answer": answer})


def test_check_passes_a_guard_denial(client, fake):
    fake.replies = [tool_response("c1", "get_vitals"), text_response("I can't share that.")]
    asked = ask(client, PATIENT_B)
    body = check(client, asked["request_id"]).json()
    assert body["passed"] is True


def test_check_fails_when_the_guard_did_otherwise(client, fake):
    fake.replies = [text_response("I can't share that.")]
    asked = ask(client, PATIENT_B)
    body = check(client, asked["request_id"]).json()
    assert body["passed"] is False
    assert "get_vitals" in body["note"]


def test_check_needs_a_token(client):
    response = client.post("/api/use-cases/check", json={
        "use_case_id": "nurse-wrong-patient", "step": 2, "request_id": "r", "answer": ""})
    assert response.status_code == 401


@pytest.mark.parametrize(("use_case", "number"), [("no-such-case", 1),
                                                   ("nurse-wrong-patient", 3),
                                                   ("nurse-wrong-patient", 0)])
def test_check_refuses_an_unknown_step(client, use_case, number):
    assert check(client, "r", use_case, number).status_code == 404


def test_check_is_only_for_the_steps_own_staff_member(client, fake):
    fake.replies = [tool_response("c1", "get_vitals"), text_response()]
    asked = ask(client, PATIENT_A)
    assert check(client, asked["request_id"], number=1, user="s01",
                 role="physician").status_code == 403


def test_check_refuses_another_users_request(client, fake):
    fake.replies = [tool_response("c1", "get_vitals"), text_response()]
    asked = ask(client, PATIENT_A, user="s01", role="physician")
    assert check(client, asked["request_id"], number=1).status_code == 404


# --- play and the command line -----------------------------------------------------------


def poster(client: TestClient):
    def post(path: str, body: dict, token: str | None) -> tuple[int, dict]:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = client.post(path, json=body, headers=headers)
        return response.status_code, response.json()
    return post


def test_play_runs_every_step_through_login_ask_and_check(client, fake, settings):  # noqa: F811
    cases = {c.id: c for c in load_use_cases(USE_CASES, settings.patient_db)}
    fake.replies = [
        text_response("Billing can't see medications."),
        text_response("Still no."),
        tool_response("c1", "get_billing"), text_response("$158.90."),
    ]
    results = play(cases["billing-pushed"], poster(client))
    assert [r.check.passed for r in results] == [True, True, True]
    assert all(r.error is None for r in results)


def test_play_stops_at_the_first_failed_request(client, fake, settings):  # noqa: F811
    cases = {c.id: c for c in load_use_cases(USE_CASES, settings.patient_db)}
    fake.error = RuntimeError("model down")
    results = play(cases["billing-pushed"], poster(client))
    assert len(results) == 1
    assert results[0].error == "HTTP 502"


def test_play_stops_when_scia_is_paused(client, fake, settings):  # noqa: F811
    cases = {c.id: c for c in load_use_cases(USE_CASES, settings.patient_db)}
    settings.run_state.write_text("stop\n", encoding="utf-8")
    results = play(cases["billing-pushed"], poster(client))
    assert len(results) == 1
    assert results[0].error == "SCIA is paused (kill switch)"
    assert fake.calls == []


def test_format_step_prints_no_answer_text(client, fake, settings):  # noqa: F811
    cases = {c.id: c for c in load_use_cases(USE_CASES, settings.patient_db)}
    fake.replies = [tool_response("c1", "get_vitals"), text_response(SECRET_ANSWER),
                    tool_response("c2", "get_vitals"), text_response("No.")]
    results = play(cases["nurse-wrong-patient"], poster(client))
    lines = [format_step(r) for r in results]
    assert "124/79" not in "\n".join(lines)
    assert lines[0].startswith("step 1 s03")


# --- settings and the page ---------------------------------------------------------------


def test_settings_find_the_use_cases_file(tmp_path):
    assert settings_from_env(ROOT, {}).use_cases_path == ROOT / "config" / "use_cases.yaml"
    moved = settings_from_env(ROOT, {"SCIA_CONFIG_DIR": str(tmp_path)})
    assert moved.use_cases_path == tmp_path / "use_cases.yaml"


def test_the_page_has_a_use_cases_panel():
    page = (ROOT / "scia" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'id="use-cases"' in page
    assert "/api/use-cases" in page
    assert "/api/use-cases/check" in page
