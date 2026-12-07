"""Fixed code around the model: the rule screen (spec rule 2), the parse of the model's
JSON (rule 4) and the output check (rule 6). Pure functions; the workflow may import them."""

import json
from typing import Any

from scia.guard.rules import Rules
from scia.triage.model import HOSPITALIST_ROLE, LABELS, REASON_IDS, CaseFacts, CheckedResult

# P07 role guard: which rules.yaml category each case field belongs to. The grant itself
# (which categories the hospitalist has) lives in config/rules.yaml, as data.
CASE_FIELD_CATEGORY = {"pre_op_note": "diagnoses", "medications": "medications_allergies",
                       "insurance_member_id": "billing"}


def rule_screen(facts: CaseFacts) -> str | None:
    """R1 to R4 from the paper's appendix, plus SCIA's R4 (planned ICU). None: no rule."""
    if facts.admission == "outpatient":
        return "R1"
    if facts.location != "main_hospital":
        return "R2"
    if facts.managing_group == "external_group":
        return "R3"
    if facts.planned_post_op_level == "icu":
        return "R4"
    return None


def parse_reply(text: str) -> tuple[str, list[str], list[str], bool]:
    """The parse step's JSON -> (label, reasons, quotes, ok). Anything wrong gives Maybe."""
    failed = ("Maybe", [], [], False)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return failed
    if not isinstance(data, dict) or data.get("label") not in LABELS:
        return failed
    reasons = [str(r) for r in data.get("reasons") or []]
    quotes = [str(q) for q in data.get("quotes") or []]
    return data["label"], reasons, quotes, True


def _field_text(value: Any) -> str:
    return " ".join(value) if isinstance(value, list) else str(value or "")


def guard_quotes(rules: Rules, quotes: list[str], case: dict[str, Any],
                 role: str = HOSPITALIST_ROLE) -> int:
    """The role guard on model output: how many quotes come only from fields the role may
    not see. A quote also found in a field it may see is not counted. Unknown role: all."""
    rule = rules.roles.get(role)
    granted = rule.categories if rule else frozenset()
    blocked = 0
    for quote in (q.lower() for q in quotes if q.strip()):
        found = [name for name in CASE_FIELD_CATEGORY
                 if quote in _field_text(case.get(name)).lower()]
        if found and not any(CASE_FIELD_CATEGORY[name] in granted for name in found):
            blocked += 1
    return blocked


def check_output(label: str, reasons: list[str], quotes: list[str], note: str,
                 medications: list[str], guard_blocked: int = 0) -> CheckedResult:
    """Keep only rubric reason IDs, and only quotes found word for word in the record.
    If the role guard blocked any quote, nothing of the model's output is kept: Maybe,
    no reasons, no quotes, and a person decides (P07)."""
    if guard_blocked:
        return CheckedResult(label="Maybe", reasons=[], quotes=[],
                             quotes_dropped=len(quotes), guard_blocked=guard_blocked)
    source = " ".join([note, *medications]).lower()
    kept = [q for q in quotes if q.strip() and q.lower() in source]
    return CheckedResult(
        label=label if label in LABELS else "Maybe",
        reasons=[r for r in reasons if r in REASON_IDS],
        quotes=kept,
        quotes_dropped=len(quotes) - len(kept),
    )
