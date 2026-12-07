# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""P02: SCIA's changing state in Postgres. Spec: docs/specs/postgres-state.md.

The first group needs no database. The second runs only when SCIA_TEST_DATABASE_URL names
a Postgres the tests may write to; each test gets its own schema, dropped afterwards.
"""

import dataclasses
import os
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import pytest

from scia.audit.log import AuditEntry, init_audit_db, records_for_request, write_record
from scia.guard.guard import CallContext, GuardConfig, _finish, is_running
from scia.guard.rules import load_rules
from scia.router.router import _write_row, calls_for_request, init_router_db
from scia.store.db import (
    connect,
    init_postgres,
    is_postgres,
    probe,
    read_run_state,
    set_run_state,
    to_postgres_sql,
)
from scia.transcript.store import Step, init_transcript_db, steps_for_request, write_step
from scia.web.app import settings_from_env

ROOT = Path(__file__).resolve().parent.parent
UNREACHABLE = "postgresql://scia:not-the-password@127.0.0.1:1/scia?connect_timeout=1"
TEST_URL = os.environ.get("SCIA_TEST_DATABASE_URL")


def entry(request_id: str = "r1", decision: str = "allow") -> AuditEntry:
    return AuditEntry(
        request_id=request_id, user_id="s03", role="nurse", agent_id="scia",
        agent_version="4", called_by=None, patient_id="p1", tool="get_vitals",
        decision=decision, reason="allowed" if decision == "allow" else "role",
        fields_returned=("bp",) if decision == "allow" else (),
    )


# --- No database needed --------------------------------------------------------------


@pytest.mark.parametrize(
    ("sql", "want"),
    [
        ("SELECT 1 FROM t WHERE a = ? AND b = ?", "SELECT 1 FROM t WHERE a = %s AND b = %s"),
        ("VALUES (:time, :request_id)", "VALUES (%(time)s, %(request_id)s)"),
        ("SELECT '5%' WHERE a = ?", "SELECT '5%%' WHERE a = %s"),
    ],
)
def test_rule1_placeholders_become_psycopg_style(sql, want):
    assert to_postgres_sql(sql) == want


@pytest.mark.parametrize(
    ("target", "want"),
    [
        ("postgresql://u@h/db", True),
        ("postgres://u@h/db", True),
        (Path("data/audit.db"), False),
        ("data/audit.db", False),
        ("mysql://u@h/db", False),
    ],
)
def test_rule2_only_a_postgres_url_is_postgres(target, want):
    assert is_postgres(target) is want


def test_rule3_the_database_url_moves_every_changing_store(tmp_path):
    url = "postgresql://scia:pw@postgres:5432/scia"
    settings = settings_from_env(ROOT, {"SCIA_DATABASE_URL": url})
    assert settings.audit_db == url
    assert settings.router_db == url
    assert settings.transcript_db == url
    assert settings.run_state == url
    assert isinstance(settings.patient_db, Path)


def test_rule3_without_the_url_nothing_changes():
    settings = settings_from_env(ROOT, {})
    assert isinstance(settings.audit_db, Path)
    assert isinstance(settings.run_state, Path)


def test_rule5_an_unreachable_audit_database_fails_closed():
    with pytest.raises(Exception):  # noqa: B017 - any error; the guard turns it into a deny
        write_record(UNREACHABLE, entry())


def test_rule5_the_guard_denies_when_postgres_is_down():
    cfg = GuardConfig(
        rules=load_rules(ROOT / "config" / "rules.yaml"), secret=b"t" * 32,
        patient_db=Path("unused"), audit_db=UNREACHABLE, tools={}, run_state=Path("unused"),
    )
    ctx = CallContext(request_id="r-down", agent_id="scia", agent_version="4", called_by=None)
    result = _finish(cfg, ctx, "s03", "nurse", "p1", "get_vitals",
                     "allow", "allowed", [{"bp": "120/80"}])
    assert result.decision == "deny"
    assert result.reason == "audit_failed"
    assert result.rows == ()


def test_rule6_an_unreachable_database_means_stopped():
    assert is_running(UNREACHABLE) is False


def test_rule9_an_error_never_carries_the_password():
    with pytest.raises(Exception) as caught:
        write_record(UNREACHABLE, entry())
    assert "not-the-password" not in str(caught.value)


# --- With a Postgres -----------------------------------------------------------------

needs_pg = pytest.mark.skipif(TEST_URL is None, reason="SCIA_TEST_DATABASE_URL is not set")


@pytest.fixture
def pg() -> str:
    """A URL whose search_path is a new, empty schema; the schema is dropped afterwards."""
    assert TEST_URL is not None
    schema = f"t_{uuid.uuid4().hex[:12]}"
    with connect(TEST_URL) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
        conn.commit()
    sep = "&" if "?" in TEST_URL else "?"
    url = f"{TEST_URL}{sep}options={quote(f'-csearch_path={schema}')}"
    init_postgres(url)
    yield url
    with connect(TEST_URL) as conn:
        conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
        conn.commit()


@needs_pg
def test_rule4_audit_round_trip_and_ids_grow(pg):
    init_audit_db(pg)  # a second init changes nothing
    first = write_record(pg, entry("r1"))
    second = write_record(pg, entry("r1", "deny"))
    assert second > first
    records = records_for_request(pg, "r1")
    assert [r.decision for r in records] == ["allow", "deny"]
    assert records[0].fields_returned == ("bp",)


@needs_pg
@pytest.mark.parametrize(
    "sql", ["UPDATE audit SET reason = 'x'", "DELETE FROM audit", "TRUNCATE audit"]
)
def test_rule4_audit_records_cannot_be_changed(pg, sql):
    write_record(pg, entry())
    with connect(pg) as conn, pytest.raises(Exception, match="cannot"):
        conn.execute(sql)
    assert len(records_for_request(pg, "r1")) == 1


@needs_pg
def test_rule4_audit_checks_still_run_before_writing(pg):
    with pytest.raises(ValueError):
        write_record(pg, dataclasses.replace(entry(), decision="maybe"))


@needs_pg
def test_transcript_round_trip_in_written_order(pg):
    init_transcript_db(pg)
    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    common = {"request_id": "r1", "name": None, "user_id": "s03", "role": "nurse",
              "patient_id": "p1", "agent_id": "scia", "agent_version": "4",
              "input": {"q": 1}, "output": None}
    write_step(pg, Step(step_id="a", parent_id=None, kind="question",
                        started_at=now, ended_at=now, **common))
    for sid in ("c", "b"):
        write_step(pg, Step(step_id=sid, parent_id="a", kind="tool_call",
                            started_at=now, ended_at=now + timedelta(seconds=1), **common))
    steps = steps_for_request(pg, "r1")
    assert [s.step_id for s in steps] == ["a", "c", "b"]
    assert steps[0].input == {"q": 1}
    assert steps[1].ended_at - steps[1].started_at == timedelta(seconds=1)
    with pytest.raises(ValueError):
        write_step(pg, Step(step_id="d", parent_id="zz", kind="tool_call",
                            started_at=now, ended_at=now, **common))
    with pytest.raises(ValueError):
        write_step(pg, Step(step_id="a", parent_id=None, kind="question",
                            started_at=now, ended_at=now, **common))


@needs_pg
def test_router_log_round_trip(pg):
    init_router_db(pg)
    row = {"time": "2026-12-06T12:00:00Z", "request_id": "r1", "model_alias": "haiku",
               "model": "anthropic/claude-haiku-5-5", "input_tokens": 10, "output_tokens": 2,
               "seconds": 0.5, "cost_usd": 0.000002, "status": "ok", "error_type": None}
    _write_row(pg, row)
    _write_row(pg, {**row, "status": "error", "error_type": "Timeout"})
    rows = calls_for_request(pg, "r1")
    assert [r["status"] for r in rows] == ["ok", "error"]
    assert rows[0]["input_tokens"] == 10


@needs_pg
def test_readings_table_exists_and_is_append_only(pg):
    with connect(pg) as conn:
        conn.execute(
            "INSERT INTO readings (patient_id, kind, value, unit, entered_by, entered_at)"
            " VALUES ('p1', 'pulse', '72', 'bpm', 's03', now())"
        )
        conn.commit()
        with pytest.raises(Exception, match="cannot"):
            conn.execute("UPDATE readings SET value = '80'")


@needs_pg
def test_rule6_a_new_database_starts_stopped_and_the_switch_works(pg):
    assert read_run_state(pg) == "stop"
    assert is_running(pg) is False
    set_run_state(pg, "run")
    assert is_running(pg) is True
    set_run_state(pg, "stop")
    assert is_running(pg) is False
    with pytest.raises(ValueError):
        set_run_state(pg, "maybe")


@needs_pg
def test_rule7_two_pods_can_initialize_at_once(pg):
    errors: list[BaseException] = []

    def init() -> None:
        try:
            init_postgres(pg)
        except BaseException as error:  # noqa: BLE001 - collected for the assert
            errors.append(error)

    threads = [threading.Thread(target=init) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


@needs_pg
def test_rule8_the_probe_reads_without_blocking_a_write(pg):
    with connect(pg) as holder:
        holder.execute("BEGIN")
        assert probe(pg, "audit") is True  # probe runs while another transaction is open
        holder.execute("ROLLBACK")
    write_record(pg, entry())
    assert probe(pg, "no_such_table") is False
