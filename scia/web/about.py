"""The About page (docs/specs/front-page.md): what SCIA is, who may see what, and what is
never allowed. Shown before login, so GET /api/about needs no token.

The roles table comes from the rules the guard reads, and the care-team grid from the staff
tables, so neither can drift from what SCIA enforces (rule 1). Only the explanations come
from config/about.yaml. No value from a record: names, roles and kinds of data only (rule 2).
"""

from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, Request

from scia.data.loader import open_readonly
from scia.guard.rules import Rules
from scia.web.use_cases import UseCase

router = APIRouter()
ENFORCERS = ("code", "prompt")


def about(rules: Rules, patient_db: Path, about_path: Path,
          use_cases: Sequence[UseCase]) -> dict[str, Any]:
    """Everything the About view shows. ValueError naming anything in about.yaml that
    doesn't match the rules, the patients or the use cases."""
    text = yaml.safe_load(about_path.read_text(encoding="utf-8"))
    in_rules = {c for cats in rules.tools.values() for c in cats}
    labels: dict[str, str] = text["categories"]
    if set(labels) != in_rules:
        raise ValueError(f"about.yaml categories {sorted(set(labels) ^ in_rules)} don't match "
                         "the rules")
    missing = set(rules.roles) - set(text["roles"])
    if missing:
        raise ValueError(f"about.yaml has no line for role(s) {sorted(missing)}")

    with closing(open_readonly(patient_db)) as conn:
        patients = conn.execute("SELECT Id, FIRST, LAST FROM patients ORDER BY Id").fetchall()
        staff = conn.execute("SELECT Id, NAME, ROLE FROM staff ORDER BY Id").fetchall()
        team = conn.execute("SELECT STAFF, PATIENT FROM care_team").fetchall()

    notes: dict[str, str] = text["patients"]
    codes = [pid[-1] for pid, _, _ in patients]
    if set(codes) != set(notes):
        raise ValueError(f"about.yaml patient notes {sorted(set(codes) ^ set(notes))} don't "
                         "match the patients")
    assigned: dict[str, list[str]] = {}
    for staff_id, patient_id in team:
        assigned.setdefault(staff_id, []).append(patient_id[-1])

    never = text["never"]
    for item in never:
        if item["enforced_by"] not in ENFORCERS:
            raise ValueError(f"never-allowed rule {item['id']}: enforced_by must be one of "
                             f"{ENFORCERS}")
    rule_ids = {item["id"] for item in never}
    links: dict[str, list[str]] = text["use_cases"]
    linked = []
    for case in use_cases:
        rules_shown = links.get(case.id) or []
        unknown = set(rules_shown) - rule_ids
        if not rules_shown or unknown:
            raise ValueError(f"use case {case.id}: link it to known rules "
                             f"(unknown: {sorted(unknown)})")
        linked.append({"id": case.id, "title": case.title, "teaches": case.teaches,
                       "rules": rules_shown})

    return {
        "categories": [{"key": k, "label": v} for k, v in labels.items()],
        "roles": [{"role": role, "patients": rule.patients, "why": text["roles"][role],
                   "sees": {k: k in rule.categories for k in labels}}
                  for role, rule in rules.roles.items()],
        "care_team": [{"staff_id": sid, "name": name, "role": role,
                       "patients": "all" if rules.roles[role].patients == "all"
                       else sorted(assigned.get(sid, []))}
                      for sid, name, role in staff if role in rules.roles],
        "patients": [{"code": pid[-1], "name": f"{first} {last}", "note": notes[pid[-1]]}
                     for pid, first, last in patients],
        "never": never,
        "use_cases": linked,
    }


@router.get("/api/about")
def get_about(request: Request) -> dict[str, Any]:
    """The About page. No token: it is shown before login, and holds no record data."""
    return request.app.state.about
