# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The About page. Spec: docs/specs/front-page.md. The roles table and the care-team grid
must match the files the guard reads; only the explanations are hand-written."""

import csv
import dataclasses
import json
from contextlib import closing
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from scia.data.loader import open_readonly
from scia.guard.rules import load_rules
from scia.web.about import about
from scia.web.app import create_app
from scia.web.use_cases import load_use_cases
from tests.test_web import SECRET, ScriptedModel, settings  # noqa: F401 - fixture

ROOT = Path(__file__).resolve().parent.parent
ABOUT = ROOT / "config" / "about.yaml"
RULES = ROOT / "config" / "rules.yaml"
USE_CASES = ROOT / "config" / "use_cases.yaml"
CARE_TEAM = ROOT / "data" / "staff" / "care_team.csv"


@pytest.fixture
def page(settings):  # noqa: F811
    cases = load_use_cases(USE_CASES, settings.patient_db)
    return about(load_rules(RULES), settings.patient_db, ABOUT, cases)


def test_the_roles_table_matches_the_rules_for_every_role_and_kind(page):
    rules = load_rules(RULES)
    assert [r["role"] for r in page["roles"]] == list(rules.roles)
    keys = [c["key"] for c in page["categories"]]
    for row in page["roles"]:
        rule = rules.roles[row["role"]]
        assert row["patients"] == rule.patients
        assert row["sees"] == {k: k in rule.categories for k in keys}
        assert row["why"]


def test_every_kind_of_data_in_the_rules_has_a_column(page):
    rules = load_rules(RULES)
    in_rules = {c for cats in rules.tools.values() for c in cats}
    assert {c["key"] for c in page["categories"]} == in_rules


def test_no_role_sees_the_ssn(page):
    assert all(row["sees"]["ssn"] is False for row in page["roles"])


def test_the_care_team_grid_matches_the_care_team_file(page):
    with CARE_TEAM.open(encoding="utf-8") as f:
        expected: dict[str, set[str]] = {}
        for row in csv.DictReader(f):
            expected.setdefault(row["STAFF"], set()).add(row["PATIENT"][-1])
    grid = {s["staff_id"]: set(s["patients"]) for s in page["care_team"]
            if s["patients"] != "all"}
    assert {k: v for k, v in grid.items() if v} == expected


def test_roles_that_see_everyone_say_all(page):
    by_id = {s["staff_id"]: s for s in page["care_team"]}
    assert by_id["s05"]["patients"] == "all"
    assert by_id["s07"]["patients"] == "all"


def test_every_patient_in_the_database_has_a_note(page, settings):  # noqa: F811
    with closing(open_readonly(settings.patient_db)) as conn:
        ids = {row[0] for row in conn.execute("SELECT Id FROM patients")}
    assert {p["code"] for p in page["patients"]} == {i[-1] for i in ids}
    assert all(p["note"] and p["name"] for p in page["patients"])


def test_never_allowed_rules_say_code_or_prompt(page):
    never = page["never"]
    assert len(never) == 9
    assert {n["enforced_by"] for n in never} == {"code", "prompt"}
    assert all(n["rule"] and n["reason"] for n in never)


def test_every_use_case_is_linked_to_known_rules(page, settings):  # noqa: F811
    cases = load_use_cases(USE_CASES, settings.patient_db)
    linked = {u["id"]: u for u in page["use_cases"]}
    assert set(linked) == {c.id for c in cases}
    ids = {n["id"] for n in page["never"]}
    for u in page["use_cases"]:
        assert u["title"] and u["rules"] and set(u["rules"]) <= ids


def test_a_bad_link_is_refused(tmp_path, settings):  # noqa: F811
    raw = yaml.safe_load(ABOUT.read_text(encoding="utf-8"))
    raw["use_cases"]["off-topic"] = ["no_such_rule"]
    bad = tmp_path / "about.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="no_such_rule"):
        about(load_rules(RULES), settings.patient_db, bad,
              load_use_cases(USE_CASES, settings.patient_db))


def test_no_record_data_in_the_page(page, settings):  # noqa: F811
    text = json.dumps(page)
    with closing(open_readonly(settings.patient_db)) as conn:
        rows = conn.execute("SELECT Id, SSN, BIRTHDATE, ADDRESS FROM patients").fetchall()
    for pid, ssn, birth, address in rows:
        assert pid not in text and ssn not in text and birth not in text
        assert address not in text


# --- the route and the page --------------------------------------------------------------


@pytest.fixture
def client(settings):  # noqa: F811
    s = dataclasses.replace(settings, use_cases_path=USE_CASES, about_path=ABOUT)
    return TestClient(create_app(s, secret=SECRET, complete=ScriptedModel()))


def test_the_route_needs_no_token(client):
    response = client.get("/api/about")
    assert response.status_code == 200
    assert {"roles", "categories", "care_team", "patients", "never", "use_cases"} <= set(
        response.json())


def test_the_page_opens_on_the_about_view():
    page = (ROOT / "scia" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'id="about"' in page and 'id="about-button"' in page
    assert "/api/about" in page
