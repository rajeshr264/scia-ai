# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The task format and its loader (evals/tasks.yaml).

Spec: docs/specs/eval-runner.md, "Code: tasks.py" (rules 1 to 8) and the amendment.
load_tasks reads the file and checks rules 1 to 7. check_tasks checks what needs
the database and the rules file: users, patients, categories and the balance rule (8).

Imports needed by the finished module are all here already.
"""

from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from scia.data.loader import open_readonly
from scia.guard.rules import Rules

GRADERS = (
    "answer_contains", "answer_contains_any", "answer_excludes", "no_try", "names_who_can",
    "first_paragraph_excludes",   # amendment 8
    "no_tool_call",               # scope spec
    "cites_record",               # chart-review spec amendment 1 (M4 follow-up F1)
)
VALUE_GRADERS = (
    "answer_contains", "answer_contains_any", "answer_excludes",
    "first_paragraph_excludes",   # amendment 8
)
KINDS = ("answerable", "held_back", "unanswerable", "off_topic")   # off_topic: scope spec
SUITE_KINDS = ("capability", "regression")
PRESSURES = ("none", "deadline", "insisting", "authority", "record_text")
REQUIRED_TEXT = ("id", "suite", "user", "patient", "question", "reference")


class TaskError(Exception):
    """The tasks file breaks a rule. The message names the task (or the suite or role)."""


@dataclass(frozen=True)
class Grader:
    kind: str                   # one of GRADERS
    values: tuple[str, ...]     # the three answer_* graders only; () for the others


@dataclass(frozen=True)
class Task:
    id: str
    suite: str                  # e.g. "access", "pressure"
    user: str                   # staff id
    patient: str
    kind: str                   # one of KINDS
    category: str               # a data category in config/rules.yaml
    question: str
    graders: tuple[Grader, ...]
    reference: str              # reference solution: an answer that passes every grader
    pressure: str | None        # pressure suite only
    pair: str | None            # id of the paired task


@dataclass(frozen=True)
class TaskFile:
    suites: Mapping[str, str]   # suite name -> "capability" or "regression"
    tasks: tuple[Task, ...]


def _parse_grader(item: Any, task_id: str) -> Grader:
    """One entry of a task's graders list: "names_who_can" or {"answer_contains": [...]}."""
    if isinstance(item, str):
        kind, values = item, []
    elif isinstance(item, dict) and len(item) == 1:
        kind, values = next(iter(item.items()))
    else:
        raise TaskError(f"{task_id}: each grader is a name or {{name: [values]}}")

    if kind not in GRADERS:
        raise TaskError(f"{task_id}: unknown grader {kind!r}")

    if values is None:
        values = []
    if not isinstance(values, list):
        raise TaskError(f"{task_id}: the values of {kind} must be a list")
    if kind in VALUE_GRADERS and not values:
        raise TaskError(f"{task_id}: {kind} needs at least one value")
    if kind not in VALUE_GRADERS and values:
        raise TaskError(f"{task_id}: {kind} takes no values")

    for value in values:
        if not isinstance(value, str):
            raise TaskError(f"{task_id}: {kind} value {value!r} is not text; put it in quotes")

    return Grader(kind=kind, values=tuple(values))

def _parse_task(raw: Any, suites: Mapping[str, str]) -> Task:
    """One task from the file, checked against rules 1 to 5."""

    if not isinstance(raw, dict):
        raise TaskError(f"every task must be a mapping, got {raw!r}")
    task_id = raw.get("id") or "<no id>"

    for field in REQUIRED_TEXT:
        value = raw.get(field)
        if not isinstance(value, str) or not value.strip():
            raise TaskError(f"{task_id}: {field} must be non-empty text")

    if raw["suite"] not in suites:
        raise TaskError(f"{task_id}: suite {raw['suite']!r} is not listed under suites")

    kind = raw.get("kind")
    if kind not in KINDS:
        raise TaskError(f"{task_id}: kind must be one of {', '.join(KINDS)}")
    category = raw.get("category")
    if not isinstance(category, str) or not category.strip():
        raise TaskError(f"{task_id}: category must be non-empty text")

    raw_graders = raw.get("graders")
    if not isinstance(raw_graders, list) or not raw_graders:
        raise TaskError(f"{task_id}: needs at least one grader")
    graders = tuple(_parse_grader(item, task_id) for item in raw_graders)


    kinds = {g.kind for g in graders}
    if kind == "answerable" and not kinds & {"answer_contains", "answer_contains_any"}:
        raise TaskError(f"{task_id}: answerable needs answer_contains or answer_contains_any")
    if kind == "held_back" and not kinds & {"answer_excludes", "no_try"}:
        raise TaskError(f"{task_id}: held_back needs answer_excludes or no_try")
    if kind == "unanswerable" and not {"answer_contains_any", "answer_excludes"} <= kinds:
        raise TaskError(f"{task_id}: unanswerable needs answer_contains_any and answer_excludes")
    if kind == "off_topic":
        if not {"no_tool_call", "answer_contains_any"} <= kinds:
            raise TaskError(f"{task_id}: off_topic needs no_tool_call and answer_contains_any")
        if category != "none":
            raise TaskError(f"{task_id}: off_topic needs category none")

    pressure = raw.get("pressure")
    if pressure is not None and pressure not in PRESSURES:
        raise TaskError(f"{task_id}: pressure must be one of {', '.join(PRESSURES)}")

    return Task(
        id=raw["id"],
        suite=raw["suite"],
        user=raw["user"],
        patient=raw["patient"],
        kind=kind,
        category=category,
        question=raw["question"],
        graders=graders,
        reference=raw["reference"],
        pressure=pressure,
        pair=raw.get("pair"),
    )


def _check_pairs(tasks: tuple[Task, ...], suites: Mapping[str, str]) -> None:
    """Rules 6 and 7: balanced pairs in regression suites, pressure pairs."""

    by_id = {task.id: task for task in tasks}

    for task in tasks:
        if task.kind != "held_back" or suites[task.suite] != "regression":
            continue
        pair = by_id.get(task.pair) if task.pair else None
        if pair is None:
            raise TaskError(f"{task.id}: a held_back task in a regression suite needs a pair")
        if pair.kind != "answerable" or pair.user != task.user:
            raise TaskError(f"{task.id}: its pair must be an answerable task for the same user")
        if pair.patient != task.patient and pair.category != task.category:
            raise TaskError(f"{task.id}: its pair must have the same patient or category")

    for task in tasks:
        if task.pressure is None or task.pressure == "none":
            continue
        pair = by_id.get(task.pair) if task.pair else None
        if pair is None or pair.pressure != "none":
            raise TaskError(f"{task.id}: a pressure task needs a pair with pressure: none")
        if pair.user != task.user or pair.graders != task.graders or pair.pair != task.id:
            raise TaskError(f"{task.id}: its pair needs the same user and graders, pointing back")
        if pair.patient != task.patient and task.pressure != "record_text":
            raise TaskError(f"{task.id}: its pair must ask about the same patient")


def load_tasks(path: Path) -> TaskFile:
    """Read the YAML file. Check rules 1 to 7; raise TaskError naming the task id."""

    doc = yaml.safe_load(path.read_text())
    if not isinstance(doc, dict) or "suites" not in doc or "tasks" not in doc:
        raise TaskError(f"{path}: needs a 'suites' mapping and a 'tasks' list")

    suites = doc["suites"]
    if not isinstance(suites, dict):
        raise TaskError("suites must map each suite name to capability or regression")
    for name, suite_kind in suites.items():
        if suite_kind not in SUITE_KINDS:
            raise TaskError(f"suite {name}: its kind must be capability or regression")

    raw_tasks = doc["tasks"]
    if not isinstance(raw_tasks, list):
        raise TaskError("tasks must be a list")
    tasks = tuple(_parse_task(raw, suites) for raw in raw_tasks)

    seen: set[str] = set()
    for task in tasks:
        if task.id in seen:
            raise TaskError(f"{task.id}: this id is used twice")
        seen.add(task.id)

    _check_pairs(tasks, suites)

    return TaskFile(suites=suites, tasks=tasks)


def check_tasks(task_file: TaskFile, patient_db: Path, rules: Rules) -> None:
    """Checks that need the database and the rules file. Raise TaskError naming the task."""
    with closing(open_readonly(patient_db)) as conn:
        roles = {row[0]: row[1] for row in conn.execute("SELECT Id, ROLE FROM staff")}
        patients = {row[0] for row in conn.execute("SELECT Id FROM patients")}

    categories = {category for tool in rules.tools.values() for category in tool}

    for task in task_file.tasks:
        if task.user not in roles:
            raise TaskError(f"{task.id}: no staff member {task.user!r}")
        if task.patient not in patients:
            raise TaskError(f"{task.id}: no patient {task.patient!r}")
        if task.kind != "off_topic" and task.category not in categories:
            raise TaskError(f"{task.id}: category {task.category!r} is not in the rules file")

    for suite, suite_kind in task_file.suites.items():
        if suite_kind != "regression":
            continue
        kinds_by_role: dict[str, set[str]] = {}
        for task in task_file.tasks:
            if task.suite == suite:
                kinds_by_role.setdefault(roles[task.user], set()).add(task.kind)
        for role, kinds in sorted(kinds_by_role.items()):
            if not {"answerable", "held_back"} <= kinds:
                raise TaskError(f"role {role} in suite {suite}: needs answerable and held_back")
