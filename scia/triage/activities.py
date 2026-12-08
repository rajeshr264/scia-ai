"""The triage Activities (spec rules 3 to 7 and 10). Clinical ones run on scia-clinical,
model ones on scia-llm. Model Activities read the note by case ID, so the workflow's own
input never holds it; their replies still pass through history, which the codec encrypts."""

import contextvars
import json
import logging
import os
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import litellm
from temporalio import activity
from temporalio.exceptions import ApplicationError

from scia.guard.rules import Rules, load_rules
from scia.router.router import (
    RouterConfig,
    call_model,
    configure_litellm,
    init_router_db,
    load_router_config,
)
from scia.router.spend import (
    PostgresSpendLedger,
    SpendCapReached,
    SpendLedger,
    ledger_from_env,
)
from scia.sim.faults import Faults
from scia.store.db import Target
from scia.triage import rules, store
from scia.triage.fake import (
    BAD_OUTPUT,
    fake_parse_completion,
    fake_triage_completion,
    mock_reply,
    model_unavailable,
    rate_limited,
)
from scia.triage.model import (
    CaseFacts,
    CaseOutcome,
    CheckedResult,
    CheckInput,
    EffectInput,
    ModelStepInput,
    ModelStepResult,
    ParseResult,
    facts_from_case,
)
from scia.triage.prompts import parse_messages, triage_messages
from scia.triage.telemetry import step_span

log = logging.getLogger("scia.triage.activities")
HEARTBEAT_EVERY_S = 2.0  # T0c: well inside the workflow's heartbeat timeout


@contextmanager
def heartbeating(every_s: float | None = None) -> Iterator[None]:
    """Heartbeat from a side thread while a blocking model call runs (P07 T0c), so a dead
    worker is noticed within the heartbeat timeout instead of the whole start-to-close."""
    every_s = HEARTBEAT_EVERY_S if every_s is None else every_s
    stop = threading.Event()
    ctx = contextvars.copy_context()  # carries the Activity context into the thread

    def beat() -> None:
        while not stop.wait(every_s):
            try:
                ctx.run(activity.heartbeat)
            except Exception:  # noqa: BLE001 - a missed beat is the timeout's job
                log.warning("heartbeat failed")
                return

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=1)


def load_cases(path: Path) -> dict[str, dict[str, Any]]:
    with path.open() as fh:
        return {c["case_id"]: c for c in map(json.loads, fh)}


class TriageActivities:
    def __init__(self, store: Target, cases_path: Path, router_config: RouterConfig,
                 router_log: Target, complete_triage: Callable[..., Any],
                 complete_parse: Callable[..., Any],
                 spend: SpendLedger | PostgresSpendLedger | None = None,
                 rules: Rules | None = None, faults: Faults | None = None) -> None:
        self.store = store
        self.cases = load_cases(cases_path)
        self.router_config = router_config
        self.router_log = router_log
        self.complete_triage = complete_triage
        self.complete_parse = complete_parse
        self.spend = spend  # P05, M4 T0: the daily cap; fake rows are marked not real
        self.rules = rules  # P07: the hospitalist role guard on model output
        self.faults = faults or Faults(None, enabled=False)  # P07: drills only
        init_router_db(router_log)

    @classmethod
    def from_env(cls, environ: Mapping[str, str], root: Path) -> TriageActivities:
        """Postgres when SCIA_DATABASE_URL is set, else SQLite files in SCIA_DATA_DIR."""
        url = environ.get("SCIA_DATABASE_URL")
        data_dir = Path(environ.get("SCIA_DATA_DIR", root / "data"))
        config_dir = Path(environ.get("SCIA_CONFIG_DIR", root / "config"))
        fake = environ.get("SCIA_FAKE_MODEL") == "on"
        configure_litellm(environ)
        target_store: Target = url or data_dir / "triage.db"
        store.init_triage_store(target_store)
        return cls(
            store=target_store,
            cases_path=Path(environ.get("SCIA_TRIAGE_CASES",
                                        root / "data" / "eval" / "scm_cases.jsonl")),
            router_config=load_router_config(config_dir / "models.yaml"),
            router_log=url or data_dir / "router.db",
            complete_triage=fake_triage_completion if fake else litellm.completion,
            complete_parse=fake_parse_completion if fake else litellm.completion,
            spend=ledger_from_env(environ, "scia-llm", data_dir / "spend.json"),
            rules=load_rules(config_dir / "rules.yaml"),
            faults=Faults.from_env(target_store, environ),
        )

    def clinical(self) -> list[Callable[..., Any]]:
        return [self.load_case, self.check_output, self.write_result, self.notify,
                self.record_close]

    def llm(self) -> list[Callable[..., Any]]:
        return [self.llm_triage, self.llm_parse]

    def _case(self, case_id: str) -> dict[str, Any]:
        if case_id not in self.cases:
            raise ApplicationError(f"unknown case {case_id}", non_retryable=True)
        return self.cases[case_id]

    def _hooked(self, step: ModelStepInput, attempt: int, complete: Callable[..., Any],
                case: dict[str, Any] | None) -> Callable[..., Any]:
        """The completion function with this attempt's drill faults applied (P07)."""
        fault = self.faults.at("model_call", step.workflow_id, step.step, attempt)
        if fault is not None and fault.action == "rate_limit":
            complete = rate_limited
        elif fault is not None and fault.action == "outage":
            complete = model_unavailable
        elif fault is not None and fault.action == "bad_output":
            complete = mock_reply(BAD_OUTPUT)
        elif fault is not None and fault.action == "quote_field" and case is not None:
            complete = mock_reply("Label: Affirmative\nReasons: A5\nQuotes: "
                                  + str(case.get(fault.param, "")))
        faults, inner = self.faults, complete

        def call(**kwargs: Any) -> Any:
            faults.event(step.workflow_id, step.step, attempt, "start")
            try:
                faults.at("mid_call", step.workflow_id, step.step, attempt)  # kill waits here
                return inner(**kwargs)
            finally:
                faults.event(step.workflow_id, step.step, attempt, "end")
        return call

    def _call(self, step: ModelStepInput, messages: list[dict[str, str]],
              complete: Callable[..., Any],
              case: dict[str, Any] | None = None) -> tuple[Any, int]:
        attempt = activity.info().attempt
        with step_span(step.step, step.case_id, step.workflow_id, attempt) as span, \
                heartbeating():
            try:
                reply = call_model(
                    self.router_config, self.router_log,  # type: ignore[arg-type]
                    f"{step.workflow_id}/{step.step}/{attempt}", messages,
                    complete=self._hooked(step, attempt, complete, case), spend=self.spend)
            except SpendCapReached as err:  # cost spec rule 4: no retry can help today
                raise ApplicationError(str(err), type="SpendCapReached",
                                       non_retryable=True) from None
            span.set_attributes({  # P06 rule 3: what the attempt cost, even if it then fails
                "gen_ai.request.model": reply.model, "scia.input_tokens": reply.input_tokens,
                "scia.output_tokens": reply.output_tokens, "scia.cost_usd": reply.cost_usd})
            log.info("model step", extra={
                "step": step.step, "attempt": attempt, "workflow_id": step.workflow_id,
                "case_id": step.case_id, "cost_usd": reply.cost_usd,
                "outcome": "error" if step.fail else "ok"})
            # P07: the reply is logged and paid for; a kill here repeats a paid call.
            self.faults.at("after_reply", step.workflow_id, step.step, attempt)
            if step.fail:  # a drill: the call was made and paid for, then the step fails
                raise ApplicationError(f"injected failure in {step.step} (drill)",
                                       type="InjectedFailure")
        return reply, attempt

    def _clinical_span(self, step: str, case_id: str, workflow_id: str) -> Any:
        return step_span(step, case_id, workflow_id, activity.info().attempt)

    @activity.defn(name="load_case")
    def load_case(self, case_id: str) -> CaseFacts:
        with self._clinical_span("load_case", case_id, activity.info().workflow_id or ""):
            return facts_from_case(self._case(case_id))

    @activity.defn(name="llm_triage")
    def llm_triage(self, step: ModelStepInput) -> ModelStepResult:
        case = self._case(step.case_id)
        reply, attempt = self._call(
            step, triage_messages(case["pre_op_note"], case["medications"]),
            self.complete_triage, case)
        return ModelStepResult(reply.text or "", reply.model, reply.input_tokens,
                               reply.output_tokens, reply.cost_usd, attempt)

    @activity.defn(name="llm_parse")
    def llm_parse(self, step: ModelStepInput) -> ParseResult:
        reply, attempt = self._call(step, parse_messages(step.triage_text or ""),
                                    self.complete_parse)
        label, reasons, quotes, ok = rules.parse_reply(reply.text or "")
        return ParseResult(label, reasons, quotes, ok, reply.model, reply.input_tokens,
                           reply.output_tokens, reply.cost_usd, attempt)

    @activity.defn(name="check_output")
    def check_output(self, check: CheckInput) -> CheckedResult:
        case = self._case(check.case_id)
        with self._clinical_span("check_output", check.case_id,
                                 activity.info().workflow_id or "") as span:
            blocked = (rules.guard_quotes(self.rules, check.quotes, case)
                       if self.rules is not None else 0)
            checked = rules.check_output(check.label, check.reasons, check.quotes,
                                         case["pre_op_note"], case["medications"], blocked)
            span.set_attributes({"scia.quotes_dropped": checked.quotes_dropped,
                                 "scia.guard_blocked": checked.guard_blocked})  # counts only
            return checked

    @activity.defn(name="write_result")
    def write_result(self, effect: EffectInput) -> bool:
        # P07 postgres-down: the write waits here while the simulator stops Postgres.
        self.faults.at("before_write", effect.workflow_id, "write_result",
                       activity.info().attempt)
        with self._clinical_span("write_result", effect.case_id, effect.workflow_id) as span:
            wrote = store.write_effect(self.store, "triage_results", effect)
            span.set_attribute("scia.wrote", wrote)  # False: the key was seen before
            # P07: the row is committed; a kill here must not write it twice.
            self.faults.at("after_write", effect.workflow_id, "write_result",
                           activity.info().attempt)
            return wrote

    @activity.defn(name="notify")
    def notify(self, effect: EffectInput) -> bool:
        with self._clinical_span("notify", effect.case_id, effect.workflow_id) as span:
            span.set_attribute("scia.kind", effect.kind)
            wrote = store.write_effect(self.store, "triage_inbox", effect)
            span.set_attribute("scia.wrote", wrote)
            self.faults.at("after_notify", effect.workflow_id, f"notify:{effect.kind}",
                           activity.info().attempt)
            return wrote

    @activity.defn(name="record_close")
    def record_close(self, outcome: CaseOutcome) -> bool:
        with self._clinical_span("record_close", outcome.case_id, outcome.workflow_id):
            return store.record_close(self.store, outcome)


def repo_root() -> Path:
    return Path(os.environ.get("SCIA_APP_ROOT", Path(__file__).resolve().parents[2]))
