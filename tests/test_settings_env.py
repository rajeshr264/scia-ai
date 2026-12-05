# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E1 change 1: paths from the environment. Spec: docs/specs/containerize-phase1.md."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from scia.audit.log import init_audit_db
from scia.data.loader import build_db
from scia.web.app import create_app, default_settings, settings_from_env
from tests.test_web import CSV_DIR, MODELS_PATH, RULES_PATH, SECRET, STAFF_DIR, ScriptedModel

ROOT = Path("/repo")
PATH_VARS = (
    "SCIA_DATA_DIR", "SCIA_CONFIG_DIR", "SCIA_RUN_STATE", "SCIA_PATIENT_DB", "SCIA_SKILLS_DIR",
)


# --- settings_from_env -----------------------------------------------------------------


def test_no_variables_give_the_default_settings():
    assert settings_from_env(ROOT, {}) == default_settings(ROOT)


def test_empty_variables_count_as_unset():
    environ = dict.fromkeys(PATH_VARS, "")
    assert settings_from_env(ROOT, environ) == default_settings(ROOT)


def test_data_dir_moves_the_three_log_databases_only():
    s = settings_from_env(ROOT, {"SCIA_DATA_DIR": "/app/state"})
    assert s.audit_db == Path("/app/state/audit.db")
    assert s.router_db == Path("/app/state/router.db")
    assert s.transcript_db == Path("/app/state/transcript.db")
    assert s.patient_db == ROOT / "data" / "scia.db"


def test_config_dir_moves_rules_and_models_only():
    s = settings_from_env(ROOT, {"SCIA_CONFIG_DIR": "/app/config"})
    assert s.rules_path == Path("/app/config/rules.yaml")
    assert s.models_path == Path("/app/config/models.yaml")
    assert s.run_state == ROOT / "config" / "run_state"


def test_run_state_is_its_own_file():
    s = settings_from_env(ROOT, {"SCIA_RUN_STATE": "/app/run/run_state"})
    assert s.run_state == Path("/app/run/run_state")


def test_patient_db_is_its_own_file():
    s = settings_from_env(ROOT, {"SCIA_PATIENT_DB": "/app/patients/scia.db"})
    assert s.patient_db == Path("/app/patients/scia.db")
    assert s.audit_db == ROOT / "data" / "audit.db"


def test_skills_dir_moves():
    s = settings_from_env(ROOT, {"SCIA_SKILLS_DIR": "/app/skills"})
    assert s.skills_dir == Path("/app/skills")


def test_every_variable_at_once():
    s = settings_from_env(ROOT, {
        "SCIA_DATA_DIR": "/s", "SCIA_CONFIG_DIR": "/c", "SCIA_RUN_STATE": "/r/run_state",
        "SCIA_PATIENT_DB": "/p/scia.db", "SCIA_SKILLS_DIR": "/k",
    })
    assert s.patient_db == Path("/p/scia.db")
    assert s.audit_db == Path("/s/audit.db")
    assert s.rules_path == Path("/c/rules.yaml")
    assert s.run_state == Path("/r/run_state")
    assert s.skills_dir == Path("/k")


def test_other_variables_are_ignored():
    environ = {"HOME": "/elsewhere", "SCIA_GUARD": "on", "SCIA_DATA": "/typo"}
    assert settings_from_env(ROOT, environ) == default_settings(ROOT)


# --- create_app reads the environment when no settings are passed -------------------------


@pytest.fixture
def env_layout(tmp_path, monkeypatch) -> Path:
    """A container-like layout in tmp_path, pointed at by the five variables."""
    patients = tmp_path / "patients" / "scia.db"
    patients.parent.mkdir()
    build_db(CSV_DIR, patients, STAFF_DIR)
    config = tmp_path / "config"
    config.mkdir()
    (config / "rules.yaml").write_text(RULES_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    (config / "models.yaml").write_text(MODELS_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    run_state = tmp_path / "run" / "run_state"
    run_state.parent.mkdir()
    run_state.write_text("run\n", encoding="utf-8")
    monkeypatch.setenv("SCIA_PATIENT_DB", str(patients))
    monkeypatch.setenv("SCIA_CONFIG_DIR", str(config))
    monkeypatch.setenv("SCIA_RUN_STATE", str(run_state))
    monkeypatch.setenv("SCIA_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("SCIA_SKILLS_DIR", str(tmp_path / "skills"))
    return tmp_path


def test_create_app_uses_the_environment(env_layout):
    app = create_app(secret=SECRET, complete=ScriptedModel())
    config = app.state.config
    assert config.guard.patient_db == env_layout / "patients" / "scia.db"
    assert config.guard.audit_db == env_layout / "state" / "audit.db"
    assert config.guard.run_state == env_layout / "run" / "run_state"
    assert config.router_db == env_layout / "state" / "router.db"
    assert config.transcript_db == env_layout / "state" / "transcript.db"


def test_create_app_makes_the_state_folder(env_layout):
    create_app(secret=SECRET, complete=ScriptedModel())
    for name in ("audit.db", "router.db", "transcript.db"):
        assert (env_layout / "state" / name).is_file()


# --- init_audit_db makes its parent folder (C7) ------------------------------------------


def test_init_audit_db_makes_the_parent_folder(tmp_path):
    db = tmp_path / "new" / "deeper" / "audit.db"
    init_audit_db(db)
    with closing(sqlite3.connect(db)) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
    assert "audit" in tables
