"""Data passed between the triage workflows and Activities. Plain dataclasses only: the
workflow sandbox imports this module, so it must stay free of I/O."""

from dataclasses import dataclass, field
from typing import Any

CLINICAL_QUEUE = "scia-clinical"
LLM_QUEUE = "scia-llm"
LABELS = ("Affirmative", "Maybe", "Negative")
REASON_IDS = frozenset([f"A{n}" for n in range(1, 11)] + [f"M{n}" for n in range(11, 15)])
# Synthetic staff IDs: one hospitalist per department, one lead.
HOSPITALISTS = {"Orthopedics": "hosp-ortho-1", "Neurosurgery": "hosp-neuro-1",
                "Otolaryngology": "hosp-ent-1"}
LEAD_HOSPITALIST = "lead-hosp-1"
HOSPITALIST_ROLE = "hospitalist"  # P07: the role in config/rules.yaml
# P07: names for the web login list. Synthetic, like the IDs.
TRIAGE_STAFF = {"hosp-ortho-1": "Hospitalist, Orthopedics (synthetic)",
                "hosp-neuro-1": "Hospitalist, Neurosurgery (synthetic)",
                "hosp-ent-1": "Hospitalist, Otolaryngology (synthetic)",
                "lead-hosp-1": "Lead hospitalist (synthetic)"}


@dataclass
class CaseSettings:
    reminder_after_s: float = 4 * 3600
    escalate_after_s: float = 8 * 3600
    deadline_after_s: float = 14 * 3600  # surgery time, counted from the nightly start
    cost_limit_usd: float = 0.05  # P05: past this, no more model calls; a person decides
    search_attributes: bool = False  # on in k3s, where they are registered
    fail_step: str | None = None  # drills only: the model step that fails on every attempt
    llm_heartbeat_s: float = 10.0  # P07 T0c: a dead model worker is noticed this fast


@dataclass
class CaseInput:
    case_id: str
    run_date: str
    settings: CaseSettings


@dataclass
class NightlyInput:
    run_date: str
    case_ids: list[str]
    settings: CaseSettings
    fail_cases: dict[str, str] = field(default_factory=dict)  # case ID -> step (drills)
    id_prefix: str = ""  # tests only, so runs never share workflow IDs


@dataclass
class NightlySummary:
    run_date: str
    started: int
    already_started: int
    closed: int
    by_status: dict[str, int]


@dataclass
class CaseFacts:
    """The structured fields only: what the rule screen needs. No note text."""

    case_id: str
    department: str
    admission: str
    location: str
    managing_group: str
    planned_post_op_level: str
    hospitalist: str
    lead_hospitalist: str


def facts_from_case(case: dict[str, Any]) -> CaseFacts:
    return CaseFacts(
        case_id=case["case_id"], department=case["department"], admission=case["admission"],
        location=case["location"], managing_group=case["managing_group"],
        planned_post_op_level=case["planned_post_op_level"],
        hospitalist=HOSPITALISTS.get(case["department"], "hosp-general-1"),
        lead_hospitalist=LEAD_HOSPITALIST,
    )


@dataclass
class ModelStepInput:
    case_id: str
    workflow_id: str
    step: str
    fail: bool = False
    triage_text: str | None = None


@dataclass
class ModelStepResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    attempt: int


@dataclass
class ParseResult:
    label: str
    reasons: list[str]
    quotes: list[str]
    parse_ok: bool
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    attempt: int


@dataclass
class CheckInput:
    case_id: str
    label: str
    reasons: list[str]
    quotes: list[str]


@dataclass
class CheckedResult:
    label: str
    reasons: list[str]
    quotes: list[str]
    quotes_dropped: int
    guard_blocked: int = 0  # P07: quotes from a field the hospitalist role may not see


@dataclass
class EffectInput:
    idem_key: str
    case_id: str
    workflow_id: str
    kind: str  # result | new | reminder | escalation
    recipient: str
    label: str
    reasons: list[str] = field(default_factory=list)


@dataclass
class ReviewInput:
    reviewer: str
    decision: str  # confirm | override
    label: str | None = None
    reason: str | None = None


@dataclass
class CaseOutcome:
    case_id: str
    workflow_id: str
    run_date: str
    route: str  # rule:<id> | model
    model_label: str
    final_label: str
    review_status: str  # closed_by_rule | reviewed | not_reviewed
    reviewer: str | None
    escalation_level: int
    model_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    seconds_to_review: float | None
    failed_step: str | None
    failed_attempts: int
    stop_reason: str | None = None  # cost_limit | spend_cap | model_unavailable | guard_blocked
    parse_ok: bool | None = None  # P07: False when the parse step's reply was unusable
