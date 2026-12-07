"""Fixed code around the model: the rule screen (spec rule 2), the parse of the model's
JSON (rule 4) and the output check (rule 6). Pure functions; the workflow may import them."""

import json

from scia.triage.model import LABELS, REASON_IDS, CaseFacts, CheckedResult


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


def check_output(label: str, reasons: list[str], quotes: list[str], note: str,
                 medications: list[str]) -> CheckedResult:
    """Keep only rubric reason IDs, and only quotes found word for word in the record."""
    source = " ".join([note, *medications]).lower()
    kept = [q for q in quotes if q.strip() and q.lower() in source]
    return CheckedResult(
        label=label if label in LABELS else "Maybe",
        reasons=[r for r in reasons if r in REASON_IDS],
        quotes=kept,
        quotes_dropped=len(quotes) - len(kept),
    )
