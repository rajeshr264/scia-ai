# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Read config/rules.yaml and answer the guard's three questions (R4, PRD section 4).

May this role call this tool? Which patients may it see? Which fields may it get?
Anything the file does not list is denied.

Spec: docs/specs/rules.md
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

TOP_LEVEL_KEYS = {"tools", "roles"}
ROLE_KEYS = {"patients", "categories"}
PATIENT_SCOPES = {"assigned", "all"}


class RulesError(Exception):
    """The rules file is missing, is not valid YAML, or breaks the shape in the spec."""


@dataclass(frozen=True)
class RoleRule:
    patients: str                  # "assigned" or "all"
    categories: frozenset[str]


@dataclass(frozen=True)
class Rules:
    tools: dict[str, dict[str, frozenset[str]]]   # tool -> category -> fields
    roles: dict[str, RoleRule]


def load_rules(path: Path) -> Rules:
    """Read and check the rules file. Raise RulesError if it is bad."""
    # --- 1. Read the file ---
    # 1a. Read with safe_load; a missing file or bad YAML becomes RulesError.
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as error:
        raise RulesError(f"Cannot read rules file {path}: {error}") from error
    # 1b. The top level must be a mapping with exactly the keys tools and roles.
    if not isinstance(data, dict) or set(data) != TOP_LEVEL_KEYS:
        raise RulesError(f"{path}: the top level must have exactly the keys tools and roles")

    # --- 2. Build the tools section: tool -> category -> fields ---
    tools: dict[str, dict[str, frozenset[str]]] = {}
    known_categories: set[str] = set()
    for tool_name, categories in data["tools"].items():
        # 2a. category -> frozenset of field names, for this tool
        tools[tool_name] = {}
        for category, fields in categories.items():
            if not isinstance(fields, list):
                raise RulesError(f"{path}: {tool_name}.{category} must be a list of field names")
            tools[tool_name][category] = frozenset(fields)
        # 2b. Remember every category name, for the typo check in 3c
        known_categories.update(categories)

    # --- 3. Build the roles section: role -> RoleRule ---
    roles: dict[str, RoleRule] = {}
    for role_name, rule in data["roles"].items():
        # 3a. Exactly the keys patients and categories
        if not isinstance(rule, dict) or set(rule) != ROLE_KEYS:
            raise RulesError(
                f"{path}: role {role_name} must have exactly the keys patients and categories"
            )
        # 3b. patients is "assigned" or "all"
        if rule["patients"] not in PATIENT_SCOPES:
            raise RulesError(f"{path}: role {role_name}: patients must be assigned or all")
        # 3c. Every category is one the tools section names
        categories = rule["categories"]
        if not isinstance(categories, list):
            raise RulesError(f"{path}: role {role_name}: categories must be a list")
        unknown = set(categories) - known_categories
        if unknown:
            raise RulesError(
                f"{path}: role {role_name} names unknown categories: {sorted(unknown)}"
            )
        # 3d. Store the checked rule
        roles[role_name] = RoleRule(patients=rule["patients"], categories=frozenset(categories))

    # --- 4. Done ---
    # 4a. Return Rules(tools=..., roles=...).
    return Rules(tools=tools, roles=roles)

def allowed_fields(rules: Rules, role: str, tool: str) -> frozenset[str]:
    """Fields this role may get from this tool. Empty if role or tool is unknown."""
    # 5a. Deny by default
    role_rule = rules.roles.get(role)
    tool_categories = rules.tools.get(tool)
    if role_rule is None or tool_categories is None:
        return frozenset()
    # 5b. Gather the fields of every category the role has
    allowed: set[str] = set()
    for category, fields in tool_categories.items():
        if category in role_rule.categories:
            allowed |= fields
    # 5c.
    return frozenset(allowed)


def may_call(rules: Rules, role: str, tool: str) -> bool:
    """True if allowed_fields is not empty."""
    # 6a. An empty set is false and any other set is true, so bool(...) of
    return bool(allowed_fields(rules, role, tool))

def patient_scope(rules: Rules, role: str) -> str | None:
    """"assigned", "all", or None for an unknown role. The guard treats None as deny."""
    # 7a. Look up the role with .get(). Return None if it is missing,
    #     otherwise the RoleRule's patients.
    role_rule = rules.roles.get(role)
    return None if role_rule is None else role_rule.patients
