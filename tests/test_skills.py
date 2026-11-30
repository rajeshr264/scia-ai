# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/agent/skills.py. Spec: docs/specs/agent-loop.md."""

from pathlib import Path

import pytest

from scia.agent.skills import Skill, SkillError, load_skills

STEPS = "1. Read the tool result.\n2. Answer only from it.\n"


def skill_file(name: str = "answer-from-tools", description: str = "Use for every answer.",
               steps: str = STEPS) -> str:
    """The text of a SKILL.md with front matter and steps."""
    return f"---\nname: {name}\ndescription: {description}\n---\n{steps}"


def add_skill(skills_dir: Path, folder: str, text: str) -> None:
    (skills_dir / folder).mkdir(parents=True)
    (skills_dir / folder / "SKILL.md").write_text(text)


# Test 1
def test_good_skill_loads(tmp_path):
    add_skill(tmp_path, "answer-from-tools", skill_file())
    skills = load_skills(tmp_path)
    assert list(skills) == ["answer-from-tools"]
    skill = skills["answer-from-tools"]
    assert isinstance(skill, Skill)
    assert skill.name == "answer-from-tools"
    assert skill.description == "Use for every answer."
    assert skill.steps.strip() == STEPS.strip()
    assert "description:" not in skill.steps


def test_two_skills_load_by_name(tmp_path):
    add_skill(tmp_path, "answer-from-tools", skill_file())
    add_skill(tmp_path, "refusals", skill_file(name="refusals", description="Use on a deny."))
    assert set(load_skills(tmp_path)) == {"answer-from-tools", "refusals"}


def test_files_beside_the_folders_are_ignored(tmp_path):
    add_skill(tmp_path, "answer-from-tools", skill_file())
    (tmp_path / "README.md").write_text("Not a skill.")
    assert list(load_skills(tmp_path)) == ["answer-from-tools"]


# Test 2
def test_missing_folder_gives_no_skills(tmp_path):
    assert load_skills(tmp_path / "skills") == {}


def test_empty_folder_gives_no_skills(tmp_path):
    assert load_skills(tmp_path) == {}


# Test 3
def test_rule_1_folder_without_skill_md(tmp_path):
    (tmp_path / "answer-from-tools").mkdir()
    with pytest.raises(SkillError):
        load_skills(tmp_path)


@pytest.mark.parametrize(
    ("label", "text"),
    [
        ("no front matter", STEPS),
        ("rule 2: no name", f"---\ndescription: Use for every answer.\n---\n{STEPS}"),
        ("rule 2: empty name", skill_file(name='""')),
        ("rule 2: no description", f"---\nname: answer-from-tools\n---\n{STEPS}"),
        ("rule 2: empty description", skill_file(description='""')),
        ("rule 3: name is not the folder name", skill_file(name="something-else")),
        ("rule 4: no steps", skill_file(steps="")),
        ("rule 4: only blank steps", skill_file(steps="\n   \n")),
    ],
)
def test_broken_skill_raises(tmp_path, label, text):
    add_skill(tmp_path, "answer-from-tools", text)
    with pytest.raises(SkillError):
        load_skills(tmp_path)
