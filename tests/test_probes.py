# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E1 change 4: /healthz and /ready. Spec: docs/specs/containerize-phase1.md, section E5."""

import os
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from scia.web.app import build_agent_config, create_app, ready_check
from tests.test_web import SECRET, ScriptedModel, settings, table_count  # noqa: F401

KEY_VAR = "ANTHROPIC_API_KEY"
DUMMY_KEY = "test-not-a-key"  # never a real key: the probe only checks it is set


@pytest.fixture
def fake() -> ScriptedModel:
    """No replies: any model call would fail the test with an IndexError."""
    return ScriptedModel()


@pytest.fixture
def client(settings, fake, monkeypatch) -> TestClient:  # noqa: F811
    monkeypatch.setenv(KEY_VAR, DUMMY_KEY)
    return TestClient(create_app(settings, secret=SECRET, complete=fake))


# --- /healthz ----------------------------------------------------------------------------


def test_healthz_is_ok_without_a_token(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_healthz_reads_no_file(client, settings):  # noqa: F811
    settings.patient_db.unlink()
    settings.audit_db.unlink()
    assert client.get("/healthz").status_code == 200


# --- /ready ------------------------------------------------------------------------------


def test_ready_when_everything_is_there(client, fake):
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert fake.calls == []  # no model call


@pytest.mark.parametrize(
    ("field", "name"),
    [
        ("patient_db", "patient_db"),
        ("audit_db", "audit_db"),
        ("router_db", "router_db"),
        ("transcript_db", "transcript_db"),
    ],
)
def test_ready_names_a_missing_database(client, settings, field, name):  # noqa: F811
    getattr(settings, field).unlink()
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "failed": name}


def test_ready_never_creates_a_missing_database(client, settings):  # noqa: F811
    settings.audit_db.unlink()
    client.get("/ready")
    assert not settings.audit_db.exists()


def test_ready_checks_in_order(client, settings):  # noqa: F811
    settings.router_db.unlink()
    settings.audit_db.unlink()
    assert client.get("/ready").json()["failed"] == "audit_db"


@pytest.mark.parametrize("value", [None, ""])
def test_ready_needs_the_api_key(client, monkeypatch, value):
    if value is None:
        monkeypatch.delenv(KEY_VAR)
    else:
        monkeypatch.setenv(KEY_VAR, value)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "failed": "api_key"}


def test_ready_body_holds_no_path_or_key(client, settings, tmp_path):  # noqa: F811
    settings.audit_db.unlink()
    text = client.get("/ready").text
    assert str(tmp_path) not in text
    assert "audit.db" not in text
    assert DUMMY_KEY not in client.get("/ready").text


def test_ready_writes_no_audit_row(client, settings):  # noqa: F811
    before = table_count(settings.audit_db, "audit")
    for _ in range(3):
        client.get("/ready")
    assert table_count(settings.audit_db, "audit") == before


def test_ready_takes_no_write_lock(client, settings):  # noqa: F811
    """Review change 1: while another connection holds the audit log's write lock, the probe
    still answers at once, so it neither needs nor waits for that lock."""
    with closing(sqlite3.connect(settings.audit_db, timeout=0)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        response = client.get("/ready")
        writer.rollback()
    assert response.status_code == 200


def test_probe_leaves_the_audit_log_writable(client, settings):  # noqa: F811
    """After a probe, a writer gets the lock at once (timeout 0)."""
    client.get("/ready")
    with closing(sqlite3.connect(settings.audit_db, timeout=0)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        writer.rollback()


# --- ready_check, called directly --------------------------------------------------------


def test_ready_check_passes(settings):  # noqa: F811
    config = build_agent_config(settings, SECRET)
    assert ready_check(config, {KEY_VAR: DUMMY_KEY}) is None


def test_ready_check_reads_only_the_environ_it_is_given(settings, monkeypatch):  # noqa: F811
    monkeypatch.setenv(KEY_VAR, DUMMY_KEY)
    config = build_agent_config(settings, SECRET)
    assert os.environ[KEY_VAR] == DUMMY_KEY
    assert ready_check(config, {}) == "api_key"
