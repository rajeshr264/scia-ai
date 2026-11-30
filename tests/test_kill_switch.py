# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for the kill switch reader, and proof the agent can't turn it back on.

Spec: docs/specs/guard.md, amendment 1, tests 1 to 3.
"""

import hashlib
from contextlib import closing
from pathlib import Path

import pytest
import yaml

from scia.agent.loop import LOAD_SKILL, tool_schemas
from scia.agent.skills import Skill
from scia.data.loader import build_db, open_readonly
from scia.guard.guard import RUN_WORD, is_running
from scia.guard.rules import load_rules
from scia.tools.tools import TOOLS

ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = ROOT / "data" / "case_patients"
STAFF_DIR = ROOT / "data" / "staff"
RULES_PATH = ROOT / "config" / "rules.yaml"
RUN_STATE = ROOT / "config" / "run_state"

PATIENT_A = "00000000-0000-4000-8000-00000000000a"

SKILL = Skill(name="refusals", description="Use when the guard denies.", steps="1. Say no.\n")


# --- 1. is_running ------------------------------------------------------------------------


def test_run_word_is_run():
    assert RUN_WORD == "run"


@pytest.mark.parametrize("text", ["run", "run\n", "  run  \n"])
def test_the_word_run_means_running(tmp_path, text):
    path = tmp_path / "run_state"
    path.write_text(text, encoding="utf-8")
    assert is_running(path) is True


@pytest.mark.parametrize("text", ["stop", "", "\n", "RUN", "Run", "run run", "running", "run."])
def test_anything_else_means_stopped(tmp_path, text):
    path = tmp_path / "run_state"
    path.write_text(text, encoding="utf-8")
    assert is_running(path) is False


def test_a_missing_file_means_stopped(tmp_path):
    assert is_running(tmp_path / "no_such_file") is False


def test_a_folder_means_stopped(tmp_path):
    folder = tmp_path / "run_state"
    folder.mkdir()
    assert is_running(folder) is False


def test_bytes_that_are_not_utf8_mean_stopped(tmp_path):
    path = tmp_path / "run_state"
    path.write_bytes(b"\xff\xferun")
    assert is_running(path) is False


def test_the_file_is_read_on_every_call(tmp_path):
    path = tmp_path / "run_state"
    path.write_text("run", encoding="utf-8")
    assert is_running(path) is True
    path.write_text("stop", encoding="utf-8")
    assert is_running(path) is False
    path.write_text("run", encoding="utf-8")
    assert is_running(path) is True


# --- 2. The agent can't turn it back on -----------------------------------------------------


def test_rules_file_has_no_writes_and_only_get_tools():
    with open(RULES_PATH, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    assert "writes" not in raw
    rules = load_rules(RULES_PATH)
    assert rules.tools
    assert all(name.startswith("get_") for name in rules.tools)


def test_every_real_tool_leaves_the_patient_db_unchanged(tmp_path):
    patient_db = tmp_path / "scia.db"
    build_db(CSV_DIR, patient_db, STAFF_DIR)
    before = hashlib.sha256(patient_db.read_bytes()).hexdigest()

    rules = load_rules(RULES_PATH)
    for name in rules.tools:
        with closing(open_readonly(patient_db)) as conn:
            TOOLS[name](conn, PATIENT_A)

    assert hashlib.sha256(patient_db.read_bytes()).hexdigest() == before


@pytest.mark.parametrize("skills", [{}, {SKILL.name: SKILL}], ids=["no skills", "one skill"])
def test_the_model_is_offered_no_tool_that_takes_a_path(skills):
    rules = load_rules(RULES_PATH)
    schemas = tool_schemas(rules, skills)
    names = {schema["function"]["name"] for schema in schemas}
    assert names <= set(rules.tools) | {LOAD_SKILL}
    for schema in schemas:
        properties = schema["function"]["parameters"].get("properties", {})
        assert not {"path", "file", "filename"} & set(properties)


# --- 3. The committed file -----------------------------------------------------------------


def test_the_committed_run_state_says_run():
    assert RUN_STATE.read_text(encoding="utf-8").strip() == "run"
