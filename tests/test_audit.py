# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/audit/log.py. Spec: docs/specs/audit-log.md."""

import dataclasses
import json
import sqlite3
from datetime import UTC, datetime

import pytest

from scia.audit.log import (
    AuditEntry,
    AuditRecord,
    init_audit_db,
    records_for_request,
    write_record,
)

NOW = datetime(2026, 11, 22, 14, 3, 7, tzinfo=UTC)
NOW_TEXT = "2026-11-22T14:03:07Z"

SPEC_COLUMNS = [
    "id", "time", "request_id", "user_id", "role", "agent_id", "agent_version",
    "called_by", "patient_id", "tool", "decision", "reason", "fields_returned",
]


def allow_entry(**changes) -> AuditEntry:
    """A valid allow entry: nurse s03 reads vitals. Keyword arguments replace fields."""
    entry = AuditEntry(
        request_id="req-1",
        user_id="s03",
        role="nurse",
        agent_id="scia.records-assistant",
        agent_version="1",
        called_by=None,
        patient_id="patient-a",
        tool="get_vitals",
        decision="allow",
        reason="allowed",
        fields_returned=("DATE", "DESCRIPTION", "VALUE"),
    )
    return dataclasses.replace(entry, **changes)


def deny_entry(**changes) -> AuditEntry:
    """A valid deny entry: a call with a changed token. Keyword arguments replace fields."""
    entry = allow_entry(
        user_id=None, role=None, decision="deny",
        reason="bad_signature", fields_returned=(),
    )
    return dataclasses.replace(entry, **changes)


def row_count(db_path) -> int:
    with sqlite3.connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
    conn.close()
    return count


@pytest.fixture
def db(tmp_path):
    """A fresh audit database in a temporary folder."""
    path = tmp_path / "audit.db"
    init_audit_db(path)
    return path


# --- Test 1: init makes the table and keeps old rows ---


def test_init_creates_file_and_table(tmp_path):
    path = tmp_path / "audit.db"
    init_audit_db(path)
    assert path.is_file()
    assert row_count(path) == 0


def test_init_twice_keeps_rows(db):
    write_record(db, allow_entry(), now=NOW)
    init_audit_db(db)
    assert row_count(db) == 1


# --- Test 2: an allow entry round-trips ---


def test_allow_entry_round_trips(db):
    entry = allow_entry()
    record_id = write_record(db, entry, now=NOW)

    records = records_for_request(db, "req-1")
    assert len(records) == 1
    record = records[0]
    assert isinstance(record, AuditRecord)
    assert record.id == record_id
    assert record.id > 0
    assert record.time == NOW_TEXT
    for field in dataclasses.fields(AuditEntry):
        assert getattr(record, field.name) == getattr(entry, field.name), field.name


def test_time_defaults_to_now_in_utc(db):
    before = datetime.now(UTC).replace(microsecond=0)
    write_record(db, allow_entry())
    after = datetime.now(UTC)

    stamp = records_for_request(db, "req-1")[0].time
    assert stamp.endswith("Z")
    parsed = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert before <= parsed <= after


# --- Test 3: reading by request ID ---


def test_records_for_request_filters_and_orders(db):
    first = write_record(db, allow_entry(tool="get_vitals"), now=NOW)
    write_record(db, allow_entry(request_id="req-2"), now=NOW)
    second = write_record(db, deny_entry(tool="get_billing"), now=NOW)

    records = records_for_request(db, "req-1")
    assert [r.id for r in records] == [first, second]
    assert [r.tool for r in records] == ["get_vitals", "get_billing"]


def test_unknown_request_gives_empty_list(db):
    write_record(db, allow_entry(), now=NOW)
    assert records_for_request(db, "no-such-request") == []


# --- Test 4: a deny with a bad token keeps its empty values ---


def test_deny_with_bad_token_round_trips(db):
    write_record(db, deny_entry(), now=NOW)
    record = records_for_request(db, "req-1")[0]
    assert record.user_id is None
    assert record.role is None
    assert record.called_by is None
    assert record.decision == "deny"
    assert record.reason == "bad_signature"
    assert record.fields_returned == ()


# --- Test 5: rules 1 to 3 raise ValueError, rule 4 raises TypeError; nothing is written ---


@pytest.mark.parametrize(
    "entry",
    [
        # Rule 1: decision is allow or deny.
        pytest.param(allow_entry(decision="maybe"), id="bad_decision"),
        pytest.param(allow_entry(decision="ALLOW"), id="decision_wrong_case"),
        # Rule 2: required text is not empty.
        pytest.param(allow_entry(request_id=""), id="empty_request_id"),
        pytest.param(allow_entry(agent_id=""), id="empty_agent_id"),
        pytest.param(allow_entry(agent_version=""), id="empty_agent_version"),
        pytest.param(allow_entry(patient_id=""), id="empty_patient_id"),
        pytest.param(allow_entry(tool=""), id="empty_tool"),
        pytest.param(allow_entry(reason=""), id="empty_reason"),
        # Rule 3: a deny returns no fields.
        pytest.param(deny_entry(fields_returned=("VALUE",)), id="deny_with_fields"),
    ],
)
def test_bad_value_rejected(db, entry):
    with pytest.raises(ValueError):
        write_record(db, entry, now=NOW)
    assert row_count(db) == 0


@pytest.mark.parametrize(
    "entry",
    [
        # Rule 4: field names only, never a row of values.
        pytest.param(allow_entry(fields_returned={"VALUE": "120/80"}), id="dict_of_values"),
        pytest.param(allow_entry(fields_returned=("VALUE", 120)), id="non_string_name"),
        pytest.param(allow_entry(fields_returned="VALUE"), id="bare_string"),
    ],
)
def test_bad_type_rejected(db, entry):
    with pytest.raises(TypeError) as error:
        write_record(db, entry, now=NOW)
    assert "120" not in str(error.value), "the message must not hold a value"
    assert row_count(db) == 0


# --- Test 6: field names are sorted and deduplicated ---


def test_field_names_sorted_and_deduplicated(db):
    write_record(db, allow_entry(fields_returned=("VALUE", "DATE", "DATE")), now=NOW)
    assert records_for_request(db, "req-1")[0].fields_returned == ("DATE", "VALUE")


# --- Test 7: names only, in exactly the agreed columns ---


def test_table_has_exactly_spec_columns(db):
    with sqlite3.connect(db) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(audit)")]
    conn.close()
    assert columns == SPEC_COLUMNS


def test_stored_fields_are_a_json_list_of_names(db):
    write_record(db, allow_entry(fields_returned=("VALUE", "DATE")), now=NOW)
    with sqlite3.connect(db) as conn:
        raw = conn.execute("SELECT fields_returned FROM audit").fetchone()[0]
    conn.close()
    assert json.loads(raw) == ["DATE", "VALUE"]


def test_deny_stores_empty_json_list(db):
    write_record(db, deny_entry(), now=NOW)
    with sqlite3.connect(db) as conn:
        raw = conn.execute("SELECT fields_returned FROM audit").fetchone()[0]
    conn.close()
    assert json.loads(raw) == []


# --- Test 8: the triggers refuse changes ---


@pytest.mark.parametrize(
    "sql",
    [
        pytest.param("UPDATE audit SET decision = 'allow'", id="update"),
        pytest.param("DELETE FROM audit", id="delete"),
    ],
)
def test_triggers_refuse_changes(db, sql):
    write_record(db, deny_entry(), now=NOW)
    conn = sqlite3.connect(db)
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql)
    finally:
        conn.close()
    assert records_for_request(db, "req-1")[0].decision == "deny"


# --- Test 9: ids increase and each write is committed ---


def test_ids_increase(db):
    first = write_record(db, allow_entry(), now=NOW)
    second = write_record(db, allow_entry(), now=NOW)
    assert second > first


def test_write_is_committed(db):
    write_record(db, allow_entry(), now=NOW)
    fresh = sqlite3.connect(db)
    try:
        assert fresh.execute("SELECT COUNT(*) FROM audit").fetchone()[0] == 1
    finally:
        fresh.close()
