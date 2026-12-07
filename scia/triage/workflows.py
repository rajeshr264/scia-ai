"""The triage workflows (spec rules 1 to 11). Deterministic code only: no I/O, no clock but
workflow.now(), no randomness. Activities are called by name, so this module never imports
the Activity code."""

import asyncio
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy, SearchAttributeKey, WorkflowIDReusePolicy
from temporalio.exceptions import (
    ActivityError,
    ApplicationError,
    WorkflowAlreadyStartedError,
)

with workflow.unsafe.imports_passed_through():
    from opentelemetry import trace  # replay-safe provider in workers (P06 rule 2)

    from scia.triage.model import (
        CLINICAL_QUEUE,
        LABELS,
        LLM_QUEUE,
        CaseFacts,
        CaseInput,
        CaseOutcome,
        CaseSettings,
        CheckedResult,
        CheckInput,
        EffectInput,
        ModelStepInput,
        ModelStepResult,
        NightlyInput,
        NightlySummary,
        ParseResult,
        ReviewInput,
    )
    from scia.triage.rules import rule_screen

LLM_ATTEMPTS = 3  # rule 5: Temporal owns retries (D6)
LLM_RETRY = RetryPolicy(initial_interval=timedelta(seconds=1), backoff_coefficient=2.0,
                        maximum_attempts=LLM_ATTEMPTS)
CLINICAL_RETRY = RetryPolicy(initial_interval=timedelta(seconds=1),
                             maximum_interval=timedelta(seconds=30), maximum_attempts=20)
SA_CASE = SearchAttributeKey.for_keyword("CaseId")
SA_DEPARTMENT = SearchAttributeKey.for_keyword("Department")
SA_LABEL = SearchAttributeKey.for_keyword("TriageLabel")
SA_REVIEW = SearchAttributeKey.for_keyword("ReviewStatus")
SA_ESCALATION = SearchAttributeKey.for_int("EscalationLevel")


@workflow.defn
class CaseTriageWorkflow:
    def __init__(self) -> None:
        self.facts: CaseFacts | None = None
        self.review_in: ReviewInput | None = None
        self.reviewed_at: datetime | None = None
        self.review_status = "starting"
        self.escalation_level = 0
        self.model_label: str | None = None
        self.search_attributes = False
        self.heartbeat = timedelta(seconds=CaseSettings().llm_heartbeat_s)

    # --- the steps ------------------------------------------------------------------------

    @workflow.run
    async def run(self, inp: CaseInput) -> CaseOutcome:
        s = inp.settings
        self.search_attributes = s.search_attributes
        self.heartbeat = timedelta(seconds=s.llm_heartbeat_s)
        wid = workflow.info().workflow_id
        start = workflow.now()
        facts = self.facts = await self._clinical("load_case", inp.case_id, CaseFacts)
        self._upsert(SA_CASE.value_set(inp.case_id), SA_DEPARTMENT.value_set(facts.department))
        usage = {"calls": 0, "in": 0, "out": 0, "cost": 0.0}
        failed_step, failed_attempts, stop_reason = None, 0, None
        notified_at = None
        parse_ok = None

        rule = rule_screen(facts)
        if rule:  # rule 2: no model call, no notify, no review
            route, label, reasons = f"rule:{rule}", "Negative", []
            await self._effect("write_result", wid, inp.case_id, "result", "record", label, [])
            self.review_status = "closed_by_rule"
        else:
            route, label, reasons, quotes = "model", "Maybe", [], []
            step = "llm_triage"
            try:
                triage = await self._llm(step, ModelStepInput(
                    inp.case_id, wid, step, fail=s.fail_step == step), ModelStepResult)
                self._add(usage, triage)
                if usage["cost"] >= s.cost_limit_usd:  # P05: no more model calls
                    stop_reason = "cost_limit"
                else:
                    step = "llm_parse"
                    parsed = await self._llm(step, ModelStepInput(
                        inp.case_id, wid, step, fail=s.fail_step == step,
                        triage_text=triage.text), ParseResult)
                    self._add(usage, parsed)
                    label, reasons, quotes = parsed.label, parsed.reasons, parsed.quotes
                    parse_ok = parsed.parse_ok
            except ActivityError as err:  # rule 4: retries used up; a person decides
                failed_step, failed_attempts = step, LLM_ATTEMPTS
                stop_reason = "model_unavailable"  # P07: the reason the reviewer sees
                cause = err.cause
                if isinstance(cause, ApplicationError) and cause.type == "SpendCapReached":
                    failed_attempts, stop_reason = 1, "spend_cap"  # P05 rule 4
                error_type = (cause.type if isinstance(cause, ApplicationError) and cause.type
                              else type(cause).__name__)
                self._span("scia.step_failed", wid, inp.case_id, {  # P06 rule 5
                    "scia.step": step, "scia.attempts": failed_attempts,
                    "error.type": error_type, "scia.cost_usd": float(usage["cost"])})
            checked = await self._clinical(
                "check_output", CheckInput(inp.case_id, label, reasons, quotes), CheckedResult)
            label, reasons = checked.label, checked.reasons
            if checked.guard_blocked:  # P07: the role guard kept the output from the inbox
                stop_reason = "guard_blocked"
            self.model_label = label
            await self._effect("write_result", wid, inp.case_id, "result", "record", label,
                               reasons)
            await self._effect("notify", wid, inp.case_id, "new", facts.hospitalist, label,
                               reasons)
            notified_at = workflow.now()
            self.review_status = "awaiting_review"
            self._upsert(SA_LABEL.value_set(label), SA_REVIEW.value_set(self.review_status))
            await self._wait_for_review(inp, wid, start, label)

        model_label = self.model_label or label
        final = model_label
        if self.review_in and self.review_in.decision == "override":
            final = self.review_in.label or model_label
        seconds = None
        if self.reviewed_at and notified_at:
            seconds = (self.reviewed_at - notified_at).total_seconds()
        self._upsert(SA_REVIEW.value_set(self.review_status))
        outcome = CaseOutcome(
            case_id=inp.case_id, workflow_id=wid, run_date=inp.run_date, route=route,
            model_label=model_label, final_label=final, review_status=self.review_status,
            reviewer=self.review_in.reviewer if self.review_in else None,
            escalation_level=self.escalation_level, model_calls=int(usage["calls"]),
            input_tokens=int(usage["in"]), output_tokens=int(usage["out"]),
            cost_usd=round(float(usage["cost"]), 8), seconds_to_review=seconds,
            failed_step=failed_step, failed_attempts=failed_attempts, stop_reason=stop_reason,
            parse_ok=parse_ok)
        self._span("scia.case_closed", wid, inp.case_id, {  # P06 rule 5
            "scia.route": route, "scia.review_status": outcome.review_status,
            "scia.model_label": outcome.model_label, "scia.final_label": outcome.final_label,
            "scia.escalation_level": outcome.escalation_level,
            "scia.model_calls": outcome.model_calls, "scia.input_tokens": outcome.input_tokens,
            "scia.output_tokens": outcome.output_tokens, "scia.cost_usd": outcome.cost_usd,
            "scia.failed_step": outcome.failed_step or "",
            "scia.failed_attempts": outcome.failed_attempts,
            "scia.stop_reason": outcome.stop_reason or ""})
        await self._clinical("record_close", outcome, bool)
        return outcome

    async def _wait_for_review(self, inp: CaseInput, wid: str, start: datetime,
                               label: str) -> None:
        """Rule 9: reminder, then escalation to the lead, then not_reviewed at the deadline."""
        s, facts = inp.settings, self.facts
        assert facts is not None
        if not await self._review_by(start, s.reminder_after_s):
            await self._effect("notify", wid, inp.case_id, "reminder", facts.hospitalist,
                               label, [])
            if not await self._review_by(start, s.escalate_after_s):
                self.escalation_level = 1
                self._upsert(SA_ESCALATION.value_set(1))
                await self._effect("notify", wid, inp.case_id, "escalation",
                                   facts.lead_hospitalist, label, [])
                if not await self._review_by(start, s.deadline_after_s):
                    self.review_status = "not_reviewed"
                    return
        self.review_status = "reviewed"

    async def _review_by(self, start: datetime, after_s: float) -> bool:
        if self.review_in is not None:
            return True
        left = after_s - (workflow.now() - start).total_seconds()
        if left <= 0:
            return False
        try:
            await workflow.wait_condition(lambda: self.review_in is not None,
                                          timeout=timedelta(seconds=left))
        except TimeoutError:
            return False
        return True

    # --- review: Update and Query ---------------------------------------------------------

    @workflow.update
    async def review(self, r: ReviewInput) -> str:
        self.review_in = r
        self.reviewed_at = workflow.now()
        return "recorded"

    @review.validator
    def check_review(self, r: ReviewInput) -> None:
        """Rule 8: rejected here, a bad review never enters history."""
        if self.review_status != "awaiting_review" or self.review_in is not None:
            raise ValueError(f"case is not awaiting review ({self.review_status})")
        assert self.facts is not None
        if r.reviewer not in (self.facts.hospitalist, self.facts.lead_hospitalist):
            raise ValueError("reviewer is not assigned to this case")
        if r.decision not in ("confirm", "override"):
            raise ValueError("decision must be confirm or override")
        if r.decision == "override" and (r.label not in LABELS or not r.reason):
            raise ValueError("an override needs a label and a reason")

    @workflow.query
    def status(self) -> dict[str, Any]:
        f = self.facts
        return {"review_status": self.review_status, "model_label": self.model_label,
                "escalation_level": self.escalation_level,
                "hospitalist": f.hospitalist if f else None,
                "lead_hospitalist": f.lead_hospitalist if f else None,
                "department": f.department if f else None}

    # --- helpers --------------------------------------------------------------------------

    @staticmethod
    def _span(name: str, wid: str, case_id: str, attributes: dict[str, Any]) -> None:
        """A finished span from workflow code. No-op without a tracer provider (tests)."""
        span = trace.get_tracer("scia.triage").start_span(name, attributes={
            "scia.workflow_id": wid, "scia.case_id": case_id, **attributes})
        if attributes.get("scia.failed_step") or name == "scia.step_failed":
            span.set_status(trace.StatusCode.ERROR)
        span.end()

    def _upsert(self, *updates: Any) -> None:
        if self.search_attributes:
            workflow.upsert_search_attributes(list(updates))

    @staticmethod
    def _add(usage: dict[str, float], reply: ModelStepResult | ParseResult) -> None:
        usage["calls"] += 1
        usage["in"] += reply.input_tokens
        usage["out"] += reply.output_tokens
        usage["cost"] += reply.cost_usd

    async def _clinical(self, name: str, arg: Any, result_type: type) -> Any:
        return await workflow.execute_activity(
            name, arg, task_queue=CLINICAL_QUEUE, result_type=result_type,
            start_to_close_timeout=timedelta(seconds=30), retry_policy=CLINICAL_RETRY)

    async def _llm(self, name: str, arg: ModelStepInput, result_type: type) -> Any:
        return await workflow.execute_activity(
            name, arg, task_queue=LLM_QUEUE, result_type=result_type,
            start_to_close_timeout=timedelta(seconds=60), heartbeat_timeout=self.heartbeat,
            retry_policy=LLM_RETRY)

    async def _effect(self, activity_name: str, wid: str, case_id: str, kind: str,
                      recipient: str, label: str, reasons: list[str]) -> None:
        """Rule 7: the key is the workflow ID plus the step, so a retry writes nothing new."""
        key = f"{wid}/{activity_name}/{kind}"
        await self._clinical(activity_name, EffectInput(key, case_id, wid, kind, recipient,
                                                        label, reasons), bool)


@workflow.defn
class NightlyTriageWorkflow:
    """Rule 1: one child per case; workflow ID from the case ID; a rerun starts none."""

    @workflow.run
    async def run(self, n: NightlyInput) -> NightlySummary:
        handles = []
        already = 0
        for case_id in n.case_ids:
            settings = replace(n.settings, fail_step=n.fail_cases.get(case_id))
            try:
                handles.append(await workflow.start_child_workflow(
                    CaseTriageWorkflow.run, CaseInput(case_id, n.run_date, settings),
                    id=f"{n.id_prefix}triage-{case_id}", task_queue=CLINICAL_QUEUE,
                    id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
                    parent_close_policy=workflow.ParentClosePolicy.ABANDON))
            except WorkflowAlreadyStartedError:
                already += 1
        results = await asyncio.gather(*handles, return_exceptions=True)
        closed = [r for r in results if isinstance(r, CaseOutcome)]
        return NightlySummary(
            run_date=n.run_date, started=len(handles), already_started=already,
            closed=len(closed), by_status=dict(Counter(r.review_status for r in closed)))


WORKFLOWS = [NightlyTriageWorkflow, CaseTriageWorkflow]
