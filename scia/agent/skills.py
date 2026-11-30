# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Load skills from skills/<name>/SKILL.md (R14).

Spec: docs/specs/agent-loop.md. A skill holds steps and judgment calls, never permissions.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

SKILL_FILE = "SKILL.md"
FRONT_MATTER = "---"


class SkillError(Exception):
    """A SKILL.md is missing, has no front matter, or breaks a rule below."""


@dataclass(frozen=True)
class Skill:
    """One skill: the name and description the model always sees, and the steps it loads."""

    name: str
    description: str
    steps: str


def _read_skill(folder: Path) -> Skill:
    """Read and check one folder's SKILL.md. Raise SkillError if it breaks a rule."""
    # --- 1. One skill ---
    # 1a. Rule 1. path = folder / SKILL_FILE. If not path.is_file(), raise SkillError.
    path = folder / SKILL_FILE
    if not path.is_file():
        raise SkillError(f"{folder.name}: no {SKILL_FILE}")
    # 1b. Read the text. Split it in three with text.split(FRONT_MATTER, 2):
    #     ["", front matter, steps]. Fewer than three parts, or a first part that
    #     isn't empty after .strip(), means no front matter: raise SkillError.
    text = path.read_text(encoding="utf-8")
    parts = text.split(FRONT_MATTER, 2)
    if len(parts) < 3 or parts[0].strip():
        raise SkillError(f"{folder.name}: {SKILL_FILE} has no front matter")
    _, front, steps = parts
    # 1c. Read the front matter with yaml.safe_load inside try. On yaml.YAMLError,
    #     raise SkillError from the error. If the result isn't a dict, raise SkillError.
    try:
        meta = yaml.safe_load(front)
    except yaml.YAMLError as error:
        raise SkillError(f"{folder.name}: front matter is not valid YAML") from error
    if not isinstance(meta, dict):
        raise SkillError(f"{folder.name}: front matter is not a mapping")
    # 1d. Rule 2. name and description come from the dict with .get(). Each must be
    #     a str and not empty after .strip(). Otherwise raise SkillError.
    name = meta.get("name")
    description = meta.get("description")
    if not isinstance(name, str) or not name.strip():
        raise SkillError(f"{folder.name}: front matter needs a name")
    if not isinstance(description, str) or not description.strip():
        raise SkillError(f"{folder.name}: front matter needs a description")
    # 1e. Rule 3. If name != folder.name, raise SkillError.
    if name != folder.name:
        raise SkillError(f"{folder.name}: name is {name!r}, not the folder name")

    # 1f. Rule 4. If the steps part is empty after .strip(), raise SkillError.
    steps = steps.strip()
    if not steps:
        raise SkillError(f"{folder.name}: {SKILL_FILE} has no steps")
    # 1g. Return Skill(name, description, the steps part stripped).
    return Skill(name, description, steps)


def load_skills(skills_dir: Path) -> dict[str, Skill]:
    """Read skills_dir/<name>/SKILL.md for each folder. {} if skills_dir is missing."""
    # --- 2. Every skill ---
    # 2a. If skills_dir is not a directory, return {}.
    # 2b. Go through sorted(skills_dir.iterdir()). Skip anything that isn't a
    #     directory (a README beside the folders). For each folder, _read_skill,
    #     then store it under skill.name.
    # 2c. Return the dict.
    if not skills_dir.is_dir():
        return {}
    skills: dict[str, Skill] = {}
    for folder in sorted(skills_dir.iterdir()):
        if not folder.is_dir():
            continue
        skill = _read_skill(folder)
        skills[skill.name] = skill
    return skills
