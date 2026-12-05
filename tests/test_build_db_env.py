# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E2 change 1: build_db.py takes its output path from SCIA_PATIENT_DB.

Spec: docs/specs/containerize-e2-dockerfile.md. Every test points DB_PATH into tmp_path,
so no test ever touches the real data/scia.db.
"""

import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
VAR = "SCIA_PATIENT_DB"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "build_db_script", ROOT / "scripts" / "build_db.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def script(tmp_path, monkeypatch) -> ModuleType:
    """The script, with its default path moved into tmp_path and the variable unset."""
    module = load_script()
    monkeypatch.setattr(module, "DB_PATH", tmp_path / "default" / "scia.db")
    monkeypatch.delenv(VAR, raising=False)
    return module


# --- db_path_from_env (rules 1 and 2) -----------------------------------------------------


def test_unset_variable_gives_the_repo_path(script):
    assert script.db_path_from_env({}) == script.DB_PATH


def test_empty_variable_gives_the_repo_path(script):
    assert script.db_path_from_env({VAR: ""}) == script.DB_PATH


def test_set_variable_gives_exactly_that_path(script):
    assert script.db_path_from_env({VAR: "/app/patients/scia.db"}) == Path(
        "/app/patients/scia.db"
    )


def test_other_variables_are_ignored(script):
    assert script.db_path_from_env({"SCIA_DATA_DIR": "/app/state"}) == script.DB_PATH


def test_the_real_default_is_under_data():
    assert load_script().DB_PATH == ROOT / "data" / "scia.db"


# --- main (rule 3) -------------------------------------------------------------------------


def test_main_writes_where_the_variable_says(script, tmp_path, monkeypatch, capsys):
    target = tmp_path / "patients" / "new" / "scia.db"  # parent folders don't exist yet
    monkeypatch.setenv(VAR, str(target))
    script.main()
    assert target.is_file()
    assert not script.DB_PATH.exists()
    assert str(target) in capsys.readouterr().out


def test_main_builds_every_table(script, tmp_path, monkeypatch):
    target = tmp_path / "scia.db"
    monkeypatch.setenv(VAR, str(target))
    script.main()
    with closing(sqlite3.connect(target)) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
        patients = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
    assert set(script.TABLES) <= tables
    assert patients > 0


def test_main_without_the_variable_uses_the_default(script, capsys):
    script.main()
    assert script.DB_PATH.is_file()
    assert str(script.DB_PATH) in capsys.readouterr().out
