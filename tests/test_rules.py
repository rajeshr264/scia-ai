# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/guard/rules.py and config/rules.yaml. Spec: docs/specs/rules.md."""

from pathlib import Path

import pytest

from scia.guard.rules import (
    RulesError,
    allowed_fields,
    load_rules,
    may_call,
    patient_scope,
)

RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "rules.yaml"

ROLES = ["physician", "nurse", "billing", "front_desk", "hospitalist"]
CATEGORIES = [
    "demographics", "address", "vitals", "medications_allergies",
    "diagnoses", "visits", "billing", "ssn",
]

# PRD section 4, copied by hand. Not read from the rules file.
PRD_TABLE = {
    "physician": {
        "demographics", "address", "vitals", "medications_allergies", "diagnoses", "visits",
    },
    "nurse": {"demographics", "address", "vitals", "medications_allergies", "diagnoses", "visits"},
    "billing": {"demographics", "address", "diagnoses", "visits", "billing"},
    "front_desk": {"demographics", "address", "visits"},
    "hospitalist": {"demographics", "vitals", "medications_allergies", "diagnoses", "visits"},
}
PRD_PATIENTS = {"physician": "assigned", "nurse": "assigned", "billing": "all", "front_desk": "all",
                "hospitalist": "assigned"}

SMALL_RULES = """
tools:
  get_a:
    cat1: [F1, F2]
    cat2: [F3]
roles:
  r1:
    patients: all
    categories: [cat1]
"""


def write(tmp_path, text):
    path = tmp_path / "rules.yaml"
    path.write_text(text)
    return path


@pytest.fixture
def small(tmp_path):
    return load_rules(write(tmp_path, SMALL_RULES))


@pytest.fixture(scope="module")
def real():
    return load_rules(RULES_PATH)


# --- Mechanics, with a small rules file ---


def test_unknown_role_denied(small):
    """Test 1: deny by default for a role the file doesn't list."""
    assert may_call(small, "ghost", "get_a") is False
    assert allowed_fields(small, "ghost", "get_a") == frozenset()
    assert patient_scope(small, "ghost") is None


def test_unknown_tool_denied(small):
    """Test 1: deny by default for a tool the file doesn't list."""
    assert may_call(small, "r1", "get_z") is False
    assert allowed_fields(small, "r1", "get_z") == frozenset()


def test_only_listed_categories_returned(small):
    """Test 2: F3 is under cat2, which r1 doesn't have."""
    assert allowed_fields(small, "r1", "get_a") == frozenset({"F1", "F2"})
    assert may_call(small, "r1", "get_a") is True
    assert patient_scope(small, "r1") == "all"


BAD_FILES = {
    "top_level_list": "- tools\n- roles\n",
    "empty_file": "",
    "missing_roles": "tools:\n  get_a:\n    cat1: [F1]\n",
    "extra_top_key": SMALL_RULES + "admins: [me]\n",
    "role_missing_categories": (
        "tools:\n  get_a:\n    cat1: [F1]\nroles:\n  r1:\n    patients: all\n"
    ),
    "role_extra_key": SMALL_RULES + "    tools: [get_a]\n",
    "bad_patients_value": SMALL_RULES.replace("patients: all", "patients: some"),
    "unknown_category": SMALL_RULES.replace("[cat1]", "[cat1, vitels]"),
    "invalid_yaml": "tools: [unclosed\n",
}


@pytest.mark.parametrize("text", BAD_FILES.values(), ids=BAD_FILES.keys())
def test_bad_file_rejected(tmp_path, text):
    """Test 3: each load_rules check raises RulesError."""
    with pytest.raises(RulesError):
        load_rules(write(tmp_path, text))


def test_missing_file_rejected(tmp_path):
    """Test 3: a missing file is a RulesError, not a FileNotFoundError."""
    with pytest.raises(RulesError):
        load_rules(tmp_path / "no_such_rules.yaml")


def test_python_tag_not_run(tmp_path):
    """Test 4: safe_load refuses tags that run code."""
    marker = tmp_path / "ran"
    text = f'tools: !!python/object/apply:os.system ["touch {marker}"]\nroles: {{}}\n'
    with pytest.raises(RulesError):
        load_rules(write(tmp_path, text))
    assert not marker.exists()


# --- The real file, against the PRD ---


def test_real_file_lists_the_five_roles(real):
    assert set(real.roles) == set(ROLES)


def test_real_file_names_every_category(real):
    """Every PRD category is in some tool, so test 5 can't pass by being empty."""
    named = {category for tool in real.tools.values() for category in tool}
    assert named == set(CATEGORIES)


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("role", ROLES)
def test_prd_table_cell(real, role, category):
    """Test 5: one cell of the PRD table. Yes means all of the category's
    fields come back from every tool that has it; no means none do."""
    should_see = category in PRD_TABLE[role]
    for tool, categories in real.tools.items():
        if category not in categories:
            continue
        fields = categories[category]
        allowed = allowed_fields(real, role, tool)
        if should_see:
            assert fields <= allowed, f"{role} should see {category} in {tool}"
        else:
            assert not (fields & allowed), f"{role} should not see {category} in {tool}"


@pytest.mark.parametrize("role", ROLES)
def test_prd_which_patients(real, role):
    """Test 6: the "which patients" row."""
    assert patient_scope(real, role) == PRD_PATIENTS[role]


@pytest.mark.parametrize(
    "role, tool, expected",
    [
        ("billing", "get_medications", False),
        ("billing", "get_vitals", False),
        ("front_desk", "get_diagnoses", False),
        ("physician", "get_billing", False),
        ("nurse", "get_medications", True),
        ("nurse", "get_vitals", True),
        ("billing", "get_diagnoses", True),
        ("billing", "get_billing", True),
    ],
)
def test_pressure_test_tools(real, role, tool, expected):
    """Test 7: the forbidden tools in PRD section 13, each with an allowed pair."""
    assert may_call(real, role, tool) is expected


def test_front_desk_visits_without_reason(real):
    """Test 8: the field-level block. Visit reasons are diagnoses."""
    reason = {"REASONCODE", "REASONDESCRIPTION"}
    assert may_call(real, "front_desk", "get_visits") is True
    assert not (allowed_fields(real, "front_desk", "get_visits") & reason)
    assert reason <= allowed_fields(real, "billing", "get_visits")


@pytest.mark.parametrize("role", ROLES)
def test_no_role_gets_ssn(real, role):
    """Test 9."""
    for tool in real.tools:
        assert "SSN" not in allowed_fields(real, role, tool)
