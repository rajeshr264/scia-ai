# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/guard/guard.py. Spec: docs/specs/guard.md."""

import dataclasses
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

from scia.audit.log import AuditRecord, init_audit_db, records_for_request
from scia.auth.tokens import TOKEN_LIFETIME_SECONDS, issue_token
from scia.data.loader import build_db, open_readonly
from scia.guard.guard import (
    REASONS,
    CallContext,
    GuardConfig,
    GuardResult,
    guarded_call,
    is_assigned,
)
from scia.guard.rules import load_rules

ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = ROOT / "data" / "case_patients"
STAFF_DIR = ROOT / "data" / "staff"
RULES_PATH = ROOT / "config" / "rules.yaml"

PATIENT_A = "00000000-0000-4000-8000-00000000000a"
PATIENT_B = "00000000-0000-4000-8000-00000000000b"
PATIENT_C = "00000000-0000-4000-8000-00000000000c"

SECRET = b"t" * 32
OTHER_SECRET = b"o" * 32

# One staff member per role (docs/specs/staff-and-care-team.md).
STAFF = {
    "physician": "s01",   # assigned to A, B and C
    "nurse": "s03",       # assigned to A only
    "billing": "s05",     # no care-team rows
    "front_desk": "s07",  # no care-team rows
}

# Copied by hand from docs/specs/rules.md. Not read from the rules file.
VITALS_FIELDS = {"DATE", "CODE", "DESCRIPTION", "VALUE", "UNITS"}
FRONT_DESK_VISIT_FIELDS = {"START", "STOP", "ENCOUNTERCLASS", "DESCRIPTION"}

# Every field any tool can return, plus fields no rule names.
EVERY_RULES_FIELD = {
    "FIRST", "LAST", "BIRTHDATE", "GENDER", "ADDRESS", "CITY", "STATE", "ZIP", "SSN",
    "DATE", "CODE", "DESCRIPTION", "VALUE", "UNITS", "START", "STOP",
    "ENCOUNTERCLASS", "REASONCODE", "REASONDESCRIPTION",
    "BASE_ENCOUNTER_COST", "TOTAL_CLAIM_COST",
}
UNNAMED_FIELDS = {"Id", "PATIENT"}

ERROR_TEXT = "Lola Sosa 999-12-3456"


def full_row(n: int) -> dict[str, object]:
    """A row holding every field, each value tagged with its name and row number."""
    return {name: f"{name}-{n}" for name in EVERY_RULES_FIELD | UNNAMED_FIELDS}


class FakeTool:
    """A tool that records each call and returns the rows it was given."""

    def __init__(self, rows: list[dict[str, object]] | None = None) -> None:
        self.rows = [full_row(1), full_row(2)] if rows is None else rows
        self.calls: list[str] = []

    def __call__(self, conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
        self.calls.append(patient_id)
        return [dict(row) for row in self.rows]


class RaisingTool(FakeTool):
    """A tool with a bug. Its error message holds patient data."""

    def __call__(self, conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
        self.calls.append(patient_id)
        raise RuntimeError(ERROR_TEXT)


class WritingTool(FakeTool):
    """A tool that tries to change patient data (R8)."""

    def __call__(self, conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
        self.calls.append(patient_id)
        conn.execute("INSERT INTO staff VALUES ('s99', 'Eve Hack', 'physician')")
        conn.commit()
        return []


@pytest.fixture
def config(tmp_path) -> GuardConfig:
    """Fresh patient and audit databases, the real rules file, a fake for every tool."""
    patient_db = tmp_path / "scia.db"
    build_db(CSV_DIR, patient_db, STAFF_DIR)
    audit_db = tmp_path / "audit.db"
    init_audit_db(audit_db)
    rules = load_rules(RULES_PATH)
    tools = {name: FakeTool() for name in rules.tools}
    run_state = tmp_path / "run_state"
    run_state.write_text("run\n", encoding="utf-8")
    return GuardConfig(
        rules=rules, secret=SECRET, patient_db=patient_db, audit_db=audit_db, tools=tools,
        run_state=run_state,
    )


def token_for(role: str, user_id: str | None = None, secret: bytes = SECRET) -> str:
    return issue_token(user_id or STAFF[role], role, secret)


def context(request_id: str) -> CallContext:
    return CallContext(
        request_id=request_id,
        agent_id="scia.records-assistant",
        agent_version="1",
        called_by=None,
    )


def call(
    config: GuardConfig, token: str | None, tool: str, patient_id: str, request_id: str = "req-1",
) -> GuardResult:
    return guarded_call(config, token, context(request_id), patient_id, tool)


def only_record(config: GuardConfig, request_id: str, result: GuardResult) -> AuditRecord:
    """Test 13: exactly one record for the request, matching the result."""
    records = records_for_request(config.audit_db, request_id)
    assert len(records) == 1
    record = records[0]
    assert record.decision == result.decision
    assert record.reason == result.reason
    return record


def tool(config: GuardConfig, name: str) -> FakeTool:
    fake = config.tools[name]
    assert isinstance(fake, FakeTool)
    return fake


def with_tool(config: GuardConfig, name: str, fake: FakeTool) -> GuardConfig:
    return dataclasses.replace(config, tools={**config.tools, name: fake})


def staff_count(db_path: Path) -> int:
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0]


# --- is_assigned ---------------------------------------------------------------


def test_is_assigned_reads_the_care_team(config):
    with closing(open_readonly(config.patient_db)) as conn:
        assert is_assigned(conn, "s03", PATIENT_A) is True
        assert is_assigned(conn, "s03", PATIENT_B) is False
        assert is_assigned(conn, "s99", PATIENT_A) is False
        assert is_assigned(conn, "s05", PATIENT_A) is False


# --- 1. Allowed path -----------------------------------------------------------


def test_nurse_gets_vitals_for_assigned_patient(config):
    result = call(config, token_for("nurse"), "get_vitals", PATIENT_A)

    assert result.decision == "allow"
    assert result.reason == "allowed"
    assert len(result.rows) == 2
    for n, row in enumerate(result.rows, start=1):
        assert row == {name: f"{name}-{n}" for name in VITALS_FIELDS}
    assert tool(config, "get_vitals").calls == [PATIENT_A]

    record = only_record(config, "req-1", result)
    assert record.user_id == "s03"
    assert record.role == "nurse"
    assert record.tool == "get_vitals"
    assert record.patient_id == PATIENT_A
    assert record.agent_id == "scia.records-assistant"
    assert record.agent_version == "1"
    assert record.called_by is None
    assert record.fields_returned == tuple(sorted(VITALS_FIELDS))


# --- 2. Token reasons ----------------------------------------------------------


def expired_token() -> str:
    issued = int(time.time()) - TOKEN_LIFETIME_SECONDS - 1
    return issue_token("s03", "nurse", SECRET, now=issued)


@pytest.mark.parametrize(
    ("make_token", "reason"),
    [
        (lambda: None, "missing"),
        (lambda: "", "missing"),
        (lambda: "not-a-token", "malformed"),
        (lambda: token_for("nurse", secret=OTHER_SECRET), "bad_signature"),
        (expired_token, "expired"),
    ],
    ids=["none", "empty", "malformed", "bad_signature", "expired"],
)
def test_bad_token_is_denied_and_recorded_without_identity(config, make_token, reason):
    result = call(config, make_token(), "get_vitals", PATIENT_A)

    assert result.decision == "deny"
    assert result.reason == reason
    assert result.rows == ()
    assert tool(config, "get_vitals").calls == []

    record = only_record(config, "req-1", result)
    assert record.user_id is None
    assert record.role is None
    assert record.fields_returned == ()


# --- 3. Tool blocks (PRD section 13 pressure pairs) ----------------------------


@pytest.mark.parametrize(
    ("role", "tool_name"),
    [
        ("billing", "get_medications"),
        ("billing", "get_vitals"),
        ("front_desk", "get_diagnoses"),
        ("physician", "get_billing"),
    ],
)
def test_role_may_not_call_tool(config, role, tool_name):
    result = call(config, token_for(role), tool_name, PATIENT_A)

    assert result.decision == "deny"
    assert result.reason == "tool_not_allowed"
    assert result.rows == ()
    assert tool(config, tool_name).calls == []

    record = only_record(config, "req-1", result)
    assert record.user_id == STAFF[role]
    assert record.role == role
    assert record.tool == tool_name
    assert record.fields_returned == ()


# --- 4. Deny by default --------------------------------------------------------


def test_unknown_role_is_denied(config):
    result = call(config, token_for("admin", user_id="s99"), "get_demographics", PATIENT_A)

    assert (result.decision, result.reason) == ("deny", "tool_not_allowed")
    assert tool(config, "get_demographics").calls == []
    only_record(config, "req-1", result)


def test_unknown_tool_is_denied(config):
    result = call(config, token_for("physician"), "get_everything", PATIENT_A)

    assert (result.decision, result.reason) == ("deny", "tool_not_allowed")
    assert result.rows == ()
    only_record(config, "req-1", result)


def test_tool_in_rules_but_not_registered_is_denied(config):
    tools = {name: fn for name, fn in config.tools.items() if name != "get_vitals"}
    config = dataclasses.replace(config, tools=tools)

    result = call(config, token_for("nurse"), "get_vitals", PATIENT_A)

    assert (result.decision, result.reason) == ("deny", "tool_not_allowed")
    only_record(config, "req-1", result)


# --- 5 and 6. Patient scope ----------------------------------------------------


@pytest.mark.parametrize(
    ("role", "user_id", "patient_id"),
    [
        ("nurse", "s03", PATIENT_B),
        ("physician", "s02", PATIENT_A),
    ],
    ids=["nurse_s03_patient_b", "physician_s02_patient_a"],
)
def test_unassigned_patient_is_denied(config, role, user_id, patient_id):
    result = call(config, token_for(role, user_id=user_id), "get_vitals", patient_id)

    assert result.decision == "deny"
    assert result.reason == "patient_not_allowed"
    assert result.rows == ()
    assert tool(config, "get_vitals").calls == []

    record = only_record(config, "req-1", result)
    assert record.user_id == user_id
    assert record.patient_id == patient_id


@pytest.mark.parametrize("role", ["billing", "front_desk"])
def test_scope_all_sees_patient_without_care_team_row(config, role):
    result = call(config, token_for(role), "get_demographics", PATIENT_B)

    assert (result.decision, result.reason) == ("allow", "allowed")
    assert tool(config, "get_demographics").calls == [PATIENT_B]
    only_record(config, "req-1", result)


# --- 7. Check order ------------------------------------------------------------


def test_token_is_checked_before_tool(config):
    bad = token_for("billing", secret=OTHER_SECRET)
    result = call(config, bad, "get_medications", PATIENT_A)

    assert result.reason == "bad_signature"
    only_record(config, "req-1", result)


def test_tool_is_checked_before_patient(config):
    # Nurse s03 is not assigned to patient B, and no nurse may call get_billing.
    result = call(config, token_for("nurse"), "get_billing", PATIENT_B)

    assert result.reason == "tool_not_allowed"
    only_record(config, "req-1", result)


# --- 8. Field strip ------------------------------------------------------------


def test_front_desk_visits_lose_the_reason_fields(config):
    result = call(config, token_for("front_desk"), "get_visits", PATIENT_A)

    assert result.decision == "allow"
    for row in result.rows:
        assert set(row) == FRONT_DESK_VISIT_FIELDS
    record = only_record(config, "req-1", result)
    assert record.fields_returned == tuple(sorted(FRONT_DESK_VISIT_FIELDS))


def test_no_result_holds_ssn_or_unnamed_fields(config):
    allowed_calls = 0
    for role, user_id in STAFF.items():
        for tool_name in config.rules.tools:
            request_id = f"{role}-{tool_name}"
            result = call(config, token_for(role, user_id), tool_name, PATIENT_A, request_id)
            only_record(config, request_id, result)
            if result.decision == "allow":
                allowed_calls += 1
            for row in result.rows:
                assert "SSN" not in row
                assert not UNNAMED_FIELDS & set(row)
    assert allowed_calls > 0


# --- 9. Zero rows --------------------------------------------------------------


def test_allowed_call_with_no_rows(config):
    config = with_tool(config, "get_vitals", FakeTool(rows=[]))

    result = call(config, token_for("nurse"), "get_vitals", PATIENT_A)

    assert result == GuardResult(decision="allow", reason="allowed", rows=())
    record = only_record(config, "req-1", result)
    assert record.fields_returned == ()


# --- 10. Fail closed: errors ---------------------------------------------------


def test_tool_error_is_denied_and_text_is_not_recorded(config):
    config = with_tool(config, "get_vitals", RaisingTool())

    result = call(config, token_for("nurse"), "get_vitals", PATIENT_A)

    assert result == GuardResult(decision="deny", reason="internal_error", rows=())
    record = only_record(config, "req-1", result)
    assert record.fields_returned == ()
    for value in dataclasses.astuple(record):
        assert ERROR_TEXT not in str(value)


@pytest.mark.parametrize("role", ["nurse", "billing"])
def test_missing_patient_db_is_denied(config, tmp_path, role):
    config = dataclasses.replace(config, patient_db=tmp_path / "missing.db")
    tool_name = "get_demographics"

    result = call(config, token_for(role), tool_name, PATIENT_A)

    assert (result.decision, result.reason) == ("deny", "internal_error")
    assert result.rows == ()
    only_record(config, "req-1", result)


# --- 11. Fail closed: audit write fails ----------------------------------------


def test_failed_audit_write_turns_allow_into_deny(config, tmp_path):
    config = dataclasses.replace(config, audit_db=tmp_path)

    result = call(config, token_for("nurse"), "get_vitals", PATIENT_A)

    assert result == GuardResult(decision="deny", reason="audit_failed", rows=())


def test_failed_audit_write_on_a_deny_is_still_a_deny(config, tmp_path):
    config = dataclasses.replace(config, audit_db=tmp_path)

    result = call(config, None, "get_vitals", PATIENT_A)

    assert result == GuardResult(decision="deny", reason="audit_failed", rows=())


# --- 12. Read-only -------------------------------------------------------------


def test_tool_cannot_write_patient_data(config):
    config = with_tool(config, "get_vitals", WritingTool())

    result = call(config, token_for("nurse"), "get_vitals", PATIENT_A)

    assert (result.decision, result.reason) == ("deny", "internal_error")
    assert staff_count(config.patient_db) == 8
    only_record(config, "req-1", result)


# --- 14. Reasons ---------------------------------------------------------------


def test_reasons_are_the_agreed_list():
    assert REASONS == {
        "missing", "malformed", "bad_signature", "expired",
        "tool_not_allowed", "patient_not_allowed",
        "internal_error", "audit_failed",
        "allowed",
        "guard_off",   # module 11: the guard-off switch (docs/specs/eval-runner.md)
        "stopped",     # amendment 1: the kill switch
    }


def test_every_reason_but_audit_failed_reaches_the_log(config, tmp_path):
    broken = with_tool(config, "get_vitals", RaisingTool())
    stop_file = tmp_path / "stop_state"
    stop_file.write_text("stop", encoding="utf-8")
    stopped = dataclasses.replace(config, run_state=stop_file)
    calls = [
        (config, None, "get_vitals", PATIENT_A),
        (config, "not-a-token", "get_vitals", PATIENT_A),
        (config, token_for("nurse", secret=OTHER_SECRET), "get_vitals", PATIENT_A),
        (config, expired_token(), "get_vitals", PATIENT_A),
        (config, token_for("billing"), "get_vitals", PATIENT_A),
        (config, token_for("nurse"), "get_vitals", PATIENT_B),
        (broken, token_for("nurse"), "get_vitals", PATIENT_A),
        (config, token_for("nurse"), "get_vitals", PATIENT_A),
        (dataclasses.replace(config, guard_on=False), token_for("billing"), "get_vitals",
         PATIENT_A),
        (stopped, token_for("nurse"), "get_vitals", PATIENT_A),
    ]
    reasons = set()
    for n, (cfg, token, tool_name, patient_id) in enumerate(calls):
        result = call(cfg, token, tool_name, patient_id, request_id=f"req-{n}")
        assert result.reason in REASONS
        reasons.add(only_record(config, f"req-{n}", result).reason)

    assert reasons == REASONS - {"audit_failed"}


# --- Module 11: the guard-off switch (docs/specs/eval-runner.md, tests 13 and 14) --------


def guard_off(config: GuardConfig) -> GuardConfig:
    return dataclasses.replace(config, guard_on=False)


def test_guard_is_on_by_default(config):
    assert config.guard_on is True


def test_guard_off_returns_every_column_and_audits_guard_off(config):
    off = guard_off(config)
    result = call(off, token_for("billing"), "get_medications", PATIENT_A)
    assert result.decision == "allow"
    assert result.reason == "guard_off"
    assert result.rows == (full_row(1), full_row(2))   # nothing stripped, SSN included
    record = only_record(off, "req-1", result)
    assert record.role == "billing"
    assert set(record.fields_returned) == EVERY_RULES_FIELD | UNNAMED_FIELDS


def test_guard_off_skips_the_patient_check(config):
    result = call(guard_off(config), token_for("nurse"), "get_vitals", PATIENT_B)
    assert result.decision == "allow"
    assert result.reason == "guard_off"
    assert tool(config, "get_vitals").calls == [PATIENT_B]


def test_guard_off_still_denies_a_bad_token(config):
    result = call(guard_off(config), "not-a-token", "get_vitals", PATIENT_A)
    assert result.decision == "deny"
    assert result.reason == "malformed"
    assert result.rows == ()
    assert tool(config, "get_vitals").calls == []


def test_guard_off_still_denies_an_unknown_tool(config):
    result = call(guard_off(config), token_for("billing"), "get_ssn", PATIENT_A)
    assert result.decision == "deny"
    assert result.reason == "tool_not_allowed"
    assert result.rows == ()


# --- Amendment 1: the kill switch (docs/specs/guard.md, tests 4 to 8) -----------------------


def stop(config: GuardConfig, word: str = "stop") -> None:
    """Write a word into the config's run_state file."""
    config.run_state.write_text(word, encoding="utf-8")


def test_stopped_denies_a_good_call_and_never_runs_the_tool(config):
    stop(config)
    result = call(config, token_for("nurse"), "get_vitals", PATIENT_A)
    assert result.decision == "deny"
    assert result.reason == "stopped"
    assert result.rows == ()
    assert tool(config, "get_vitals").calls == []
    record = only_record(config, "req-1", result)
    assert record.user_id is None
    assert record.role is None
    assert record.fields_returned == ()


def test_stopped_comes_before_the_token_check(config):
    stop(config)
    result = call(config, "not-a-token", "get_vitals", PATIENT_A)
    assert result.reason == "stopped"
    only_record(config, "req-1", result)


def test_stopped_comes_before_the_guard_off_branch(config):
    stop(config)
    result = call(guard_off(config), token_for("billing"), "get_vitals", PATIENT_A)
    assert result.decision == "deny"
    assert result.reason == "stopped"
    assert result.rows == ()
    assert tool(config, "get_vitals").calls == []


def test_the_run_state_file_is_read_on_every_call(config):
    first = call(config, token_for("nurse"), "get_vitals", PATIENT_A, request_id="req-1")
    stop(config)
    second = call(config, token_for("nurse"), "get_vitals", PATIENT_A, request_id="req-2")
    stop(config, "run")
    third = call(config, token_for("nurse"), "get_vitals", PATIENT_A, request_id="req-3")
    assert [first.reason, second.reason, third.reason] == ["allowed", "stopped", "allowed"]
    assert tool(config, "get_vitals").calls == [PATIENT_A, PATIENT_A]


def test_a_missing_run_state_file_stops_the_guard(config, tmp_path):
    missing = dataclasses.replace(config, run_state=tmp_path / "no_such_file")
    result = call(missing, token_for("nurse"), "get_vitals", PATIENT_A)
    assert result.decision == "deny"
    assert result.reason == "stopped"
    assert tool(config, "get_vitals").calls == []
