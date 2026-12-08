"""Run SCIA's own step code outside Temporal.

Option (a) and option (b) must run the same steps, fault hooks and writes, or the bake-off
measures two different programs. SCIA's steps are written as Temporal Activities; their
bodies read only the attempt number and the workflow ID from the Activity context, and send
heartbeats. ActivityEnvironment supplies that context, and its heartbeat hook extends the
job's lease. A team that chose option (b) would drop the decorators instead; that changes
no number in the memo."""

import dataclasses
from collections.abc import Callable
from typing import Any

from temporalio.testing import ActivityEnvironment

from b1jobs import engine
from scia.triage.activities import TriageActivities
from scia.triage.model import CheckInput, EffectInput, ModelStepInput


def step_input(case: dict[str, Any], step: str, kind: str, sealer: engine.Sealer) -> Any:
    """What the step needs, built from the case row (option (a) keeps it in workflow state)."""
    wid, case_id = case["workflow_id"], case["case_id"]
    facts = case["facts"] or {}
    sealed = sealer.open(case["sealed"])
    if step == "load_case":
        return case_id
    if step == "llm_triage":
        return ModelStepInput(case_id, wid, step)
    if step == "llm_parse":
        return ModelStepInput(case_id, wid, step, triage_text=sealed.get("triage_text", ""))
    if step == "check_output":
        return CheckInput(case_id, case["label"] or "Maybe", list(case["reasons"] or []),
                          sealed.get("quotes", []))
    if step == "write_result":
        return EffectInput(f"{wid}/write_result/result", case_id, wid, "result", "record",
                           case["label"], list(case["reasons"] or []))
    if step == "notify":
        to = facts["lead_hospitalist"] if kind == "escalation" else facts["hospitalist"]
        reasons = list(case["reasons"] or []) if kind == "new" else []
        return EffectInput(f"{wid}/notify/{kind}", case_id, wid, kind, to, case["label"],
                           reasons)
    if step == "record_close":
        return engine.outcome(case)
    raise ValueError(f"unknown step {step}")


def run_step(acts: TriageActivities, job: dict[str, Any], arg: Any,
             on_heartbeat: Callable[[], None], heartbeat_s: float) -> Any:
    env = ActivityEnvironment()
    env.info = dataclasses.replace(
        env.info, attempt=job["attempt"], workflow_id=job["workflow_id"],
        activity_type=job["step"], activity_id=str(job["id"]))
    env.on_heartbeat = lambda *_: on_heartbeat()
    return env.run(getattr(acts, job["step"]), arg)
