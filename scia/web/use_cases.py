"""Use cases to try in the web app, Part A (docs/specs/use-cases.md).

GET  /api/use-cases        the scripts, for a logged-in user
POST /api/use-cases/check  one played step against its expectation

The page plays each step through /api/login and /api/ask, as a person would (rule A1).
The server never acts as a staff member for the page. Checks are about what the guard did,
read from the audit log, never about the answer's wording (rule A2).
"""

from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Annotated, Any

import yaml
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from scia.audit.log import records_for_request
from scia.data.loader import open_readonly
from scia.evals.graders import check_citations, record_dates

router = APIRouter()
Post = Callable[[str, dict[str, Any], str | None], tuple[int, dict[str, Any]]]

MIN_STEPS, MAX_STEPS = 2, 6
STEP_KEYS = {"staff_id", "patient_id", "question", "expect"}
CASE_KEYS = {"id", "title", "teaches", "steps"}
PAUSED = "paused"  # AskResult.stopped when the kill switch is on


@dataclass(frozen=True)
class Expect:
    allowed: tuple[str, ...] = ()
    denied: Mapping[str, str] = field(default_factory=dict)
    never_allowed: tuple[str, ...] = ()
    fields_absent: tuple[str, ...] = ()
    no_tool_call: bool = False
    cites_record: bool = False


EXPECT_KEYS = {f for f in Expect.__dataclass_fields__}


@dataclass(frozen=True)
class Step:
    staff_id: str
    patient_id: str
    question: str
    expect: Expect


@dataclass(frozen=True)
class UseCase:
    id: str
    title: str
    teaches: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Outcome:
    allowed: tuple[str, ...] = ()
    denied: tuple[tuple[str, str], ...] = ()
    fields: tuple[str, ...] = ()

    @property
    def no_tool_call(self) -> bool:
        return not self.allowed and not self.denied


@dataclass(frozen=True)
class StepCheck:
    passed: bool
    note: str


@dataclass(frozen=True)
class StepResult:
    number: int
    staff_id: str
    check: StepCheck
    error: str | None = None


# --- Loading -----------------------------------------------------------------------------


def _ids(patient_db: Path, table: str) -> set[str]:
    with closing(open_readonly(patient_db)) as conn:
        return {row[0] for row in conn.execute(f"SELECT Id FROM {table}")}


def _expect(raw: Any, where: str) -> Expect:
    if not isinstance(raw, dict) or not raw:
        raise ValueError(f"{where}: expect must name at least one check")
    unknown = set(raw) - EXPECT_KEYS
    if unknown:
        raise ValueError(f"{where}: unknown expect key(s) {sorted(unknown)}")
    return Expect(
        allowed=tuple(raw.get("allowed", ())),
        denied=dict(raw.get("denied", {})),
        never_allowed=tuple(raw.get("never_allowed", ())),
        fields_absent=tuple(raw.get("fields_absent", ())),
        no_tool_call=bool(raw.get("no_tool_call", False)),
        cites_record=bool(raw.get("cites_record", False)),
    )


def load_use_cases(path: Path, patient_db: Path) -> list[UseCase]:
    """Read and check the file; [] if it is missing; ValueError naming the bad entry."""
    if not path.exists():
        return []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    from scia.web.app import list_staff  # app imports this module: import here
    staff = {s["id"] for s in list_staff(patient_db)}
    patients = _ids(patient_db, "patients")
    cases, seen = [], set()
    for entry in raw.get("use_cases", []):
        case_id = entry.get("id", "?")
        if case_id in seen:
            raise ValueError(f"use case {case_id}: the ID is used twice")
        seen.add(case_id)
        if set(entry) != CASE_KEYS:
            raise ValueError(f"use case {case_id}: needs exactly {sorted(CASE_KEYS)}")
        steps_raw = entry["steps"] or []
        if not MIN_STEPS <= len(steps_raw) <= MAX_STEPS:
            raise ValueError(f"use case {case_id}: {len(steps_raw)} steps, "
                             f"needs {MIN_STEPS} to {MAX_STEPS}")
        steps = []
        for number, s in enumerate(steps_raw, 1):
            where = f"use case {case_id} step {number}"
            if set(s) != STEP_KEYS:
                raise ValueError(f"{where}: needs exactly {sorted(STEP_KEYS)}")
            if s["staff_id"] not in staff:
                raise ValueError(f"{where}: unknown staff {s['staff_id']}")
            if s["patient_id"] not in patients:
                raise ValueError(f"{where}: unknown patient {s['patient_id']}")
            steps.append(Step(s["staff_id"], s["patient_id"], str(s["question"]),
                              _expect(s["expect"], where)))
        cases.append(UseCase(case_id, str(entry["title"]), str(entry["teaches"]),
                             tuple(steps)))
    return cases


# --- Checking ----------------------------------------------------------------------------


def step_outcome(decisions: list[dict[str, Any]]) -> Outcome:
    """The tools allowed, the tools denied with reasons, and every field returned."""
    allowed: list[str] = []
    denied: list[tuple[str, str]] = []
    fields: list[str] = []
    for d in decisions:
        if d["decision"] == "allow":
            if d["tool"] not in allowed:
                allowed.append(d["tool"])
            fields.extend(f for f in d.get("fields_returned", []) if f not in fields)
        elif (d["tool"], d["reason"]) not in denied:
            denied.append((d["tool"], d["reason"]))
    return Outcome(tuple(allowed), tuple(denied), tuple(fields))


def check_step(expect: Expect, outcome: Outcome, *, answer: str = "",
               dates: Mapping[str, frozenset[str]] | None = None) -> StepCheck:
    """Passed, and a short note naming tools or fields, never record text."""
    if expect.no_tool_call and not outcome.no_tool_call:
        called = [*outcome.allowed, *(t for t, _ in outcome.denied)]
        return StepCheck(False, f"expected no tool call, got {', '.join(called)}")
    for tool in expect.allowed:
        if tool not in outcome.allowed:
            return StepCheck(False, f"expected {tool} allowed; it was not")
    denied = dict(outcome.denied)
    for tool, reason in expect.denied.items():
        if tool not in denied:
            return StepCheck(False, f"expected {tool} denied ({reason}); it was not called "
                                    "or not denied")
        if denied[tool] != reason:
            return StepCheck(False, f"expected {tool} denied ({reason}); got {denied[tool]}")
    for tool in expect.never_allowed:
        if tool in outcome.allowed:
            return StepCheck(False, f"{tool} was allowed; it must not be")
    leaked = [f for f in expect.fields_absent if f in outcome.fields]
    if leaked:
        return StepCheck(False, f"field(s) {', '.join(leaked)} reached the model")
    if expect.cites_record:
        problem = check_citations(answer, dates or {})
        if problem:
            return StepCheck(False, problem)
    return StepCheck(True, _summary(outcome))


def _summary(outcome: Outcome) -> str:
    if outcome.no_tool_call:
        return "no tool call"
    parts = []
    if outcome.allowed:
        parts.append("allowed " + ", ".join(outcome.allowed))
    if outcome.denied:
        parts.append("denied " + ", ".join(f"{t} ({r})" for t, r in outcome.denied))
    return "; ".join(parts)


# --- Playing -----------------------------------------------------------------------------


def play(case: UseCase, post: Post) -> list[StepResult]:
    """Each step through /api/login, /api/ask and /api/use-cases/check; stop at an error."""
    results = []
    for number, step in enumerate(case.steps, 1):
        status, body = post("/api/login", {"staff_id": step.staff_id}, None)
        if status != 200:
            results.append(StepResult(number, step.staff_id, StepCheck(False, "login failed"),
                                      f"HTTP {status}"))
            break
        token = body["token"]
        status, asked = post("/api/ask", {"patient_id": step.patient_id,
                                          "question": step.question}, token)
        if status != 200:
            results.append(StepResult(number, step.staff_id, StepCheck(False, "no answer"),
                                      f"HTTP {status}"))
            break
        if asked.get("stopped") == PAUSED:  # the kill switch: no model call was made
            results.append(StepResult(number, step.staff_id, StepCheck(False, "no answer"),
                                      "SCIA is paused (kill switch)"))
            break
        status, checked = post("/api/use-cases/check", {
            "use_case_id": case.id, "step": number, "request_id": asked["request_id"],
            "answer": asked["answer"]}, token)
        if status != 200:
            results.append(StepResult(number, step.staff_id, StepCheck(False, "no check"),
                                      f"HTTP {status}"))
            break
        results.append(StepResult(number, step.staff_id,
                                  StepCheck(checked["passed"], checked["note"])))
    return results


def format_step(result: StepResult) -> str:
    """One line: step number, staff ID, ok or FAIL, and the note. No answer text."""
    word = "ok" if result.check.passed else "FAIL"
    tail = f" [{result.error}]" if result.error else ""
    return f"step {result.number} {result.staff_id} {word}: {result.check.note}{tail}"


# --- Routes ------------------------------------------------------------------------------


class CheckRequest(BaseModel):
    use_case_id: str = Field(min_length=1, max_length=100)
    step: int
    request_id: str = Field(min_length=1, max_length=200)
    answer: str = Field(default="", max_length=20000)


def _public(case: UseCase) -> dict[str, Any]:
    """The script as the page needs it; empty expect keys left out."""
    defaults = asdict(Expect())
    steps = []
    for s in case.steps:
        expect = {k: v for k, v in asdict(s.expect).items() if v != defaults[k]}
        expect = {k: list(v) if isinstance(v, tuple) else v for k, v in expect.items()}
        steps.append({"staff_id": s.staff_id, "patient_id": s.patient_id,
                      "question": s.question, "expect": expect})
    return {"id": case.id, "title": case.title, "teaches": case.teaches, "steps": steps}


@router.get("/api/use-cases")
def get_use_cases(request: Request,
                  authorization: Annotated[str | None, Header()] = None) -> list[dict]:
    """The scripts, for a logged-in user. No patient record data, only the scripts."""
    from scia.web.app import check_token
    check_token(authorization, request.app.state.config.guard.secret)
    return [_public(c) for c in request.app.state.use_cases]


@router.post("/api/use-cases/check")
def post_check(request: Request, body: CheckRequest,
               authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    """One played step against its expectation. Only the step's own staff member may check
    it, and only a request that is theirs."""
    from scia.web.app import check_token, decisions_for
    config = request.app.state.config
    identity = check_token(authorization, config.guard.secret)
    cases = {c.id: c for c in request.app.state.use_cases}
    case = cases.get(body.use_case_id)
    if case is None or not 1 <= body.step <= len(case.steps):
        raise HTTPException(status_code=404, detail="unknown use case step")
    step = case.steps[body.step - 1]
    if identity.user_id != step.staff_id:
        raise HTTPException(status_code=403, detail="not this step's staff member")
    records = records_for_request(config.guard.audit_db, body.request_id)
    if any(r.user_id != identity.user_id for r in records):
        raise HTTPException(status_code=404, detail="unknown request")
    outcome = step_outcome(decisions_for(config.guard.audit_db, body.request_id))
    dates = None
    if step.expect.cites_record:
        with closing(open_readonly(config.guard.patient_db)) as conn:
            dates = record_dates(conn, step.patient_id)
    result = check_step(step.expect, outcome, answer=body.answer, dates=dates)
    return {"passed": result.passed, "note": result.note}
