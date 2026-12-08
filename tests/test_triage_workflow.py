"""P04 triage workflows on Temporal's time-skipping test server, with the fake model.

Spec: docs/specs/scm-triage-workflow.md (rule numbers below). The test server binary is
downloaded once by the Temporal SDK; without a network the tests are skipped."""

import asyncio
import sqlite3
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest
from temporalio.client import Client, WorkflowHandle, WorkflowHistory, WorkflowUpdateFailedError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Replayer, Worker

from scia.router.router import load_router_config
from scia.triage.activities import TriageActivities, load_cases
from scia.triage.codec import data_converter
from scia.triage.fake import fake_parse_completion, fake_triage_completion
from scia.triage.model import (
    CLINICAL_QUEUE,
    LLM_QUEUE,
    CaseInput,
    CaseSettings,
    NightlyInput,
    ReviewInput,
)
from scia.triage.store import init_triage_store
from scia.triage.workflows import WORKFLOWS, CaseTriageWorkflow, NightlyTriageWorkflow

ROOT = Path(__file__).resolve().parent.parent
CASES = load_cases(ROOT / "data" / "eval" / "scm_cases.jsonl")
RULE_CASE = next(c for c in CASES.values() if c["rule"])["case_id"]
MODEL_CASES = [c["case_id"] for c in CASES.values() if not c["rule"]]
SAVED_HISTORY = ROOT / "tests" / "data" / "triage_case_history.json"
FAST = CaseSettings(reminder_after_s=60, escalate_after_s=120, deadline_after_s=180)


@dataclass
class Rig:
    env: WorkflowEnvironment
    client: Client
    store: Path
    router_log: Path

    def rows(self, sql: str) -> list[tuple]:
        return sqlite3.connect(self.store).execute(sql).fetchall()

    def model_calls(self) -> int:
        return sqlite3.connect(self.router_log).execute("SELECT COUNT(*) FROM calls").fetchone()[0]


async def _rig(tmp_path: Path, converter=None, spend=None, rules=None, faults=None,
               llm_override=None) -> AsyncIterator[Rig]:
    try:
        kwargs = {"data_converter": converter} if converter else {}
        env = await WorkflowEnvironment.start_time_skipping(**kwargs)
    except (OSError, RuntimeError) as exc:  # no network to fetch the test server
        pytest.skip(f"Temporal test server not available: {exc}")
    store, router_log = tmp_path / "triage.db", tmp_path / "router.db"
    init_triage_store(store)
    acts = TriageActivities(
        store=store, cases_path=ROOT / "data" / "eval" / "scm_cases.jsonl",
        router_config=load_router_config(ROOT / "config" / "models.yaml"),
        router_log=router_log,
        complete_triage=fake_triage_completion, complete_parse=fake_parse_completion,
        spend=spend, rules=rules, faults=faults,
    )
    pool = ThreadPoolExecutor(8)
    clinical = Worker(env.client, task_queue=CLINICAL_QUEUE, workflows=WORKFLOWS,
                      activities=acts.clinical(), activity_executor=pool)
    llm_acts = llm_override(acts) if llm_override else acts.llm()
    llm = Worker(env.client, task_queue=LLM_QUEUE, activities=llm_acts,
                 activity_executor=pool)
    async with clinical, llm:
        yield Rig(env, env.client, store, router_log)
    await env.shutdown()


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    async for r in _rig(tmp_path):
        yield r


DEFAULT = CaseSettings()


async def start_case(rig: Rig, case_id: str, settings: CaseSettings = DEFAULT
                     ) -> WorkflowHandle:
    return await rig.client.start_workflow(
        CaseTriageWorkflow.run, CaseInput(case_id, "2026-12-07", settings),
        id=f"triage-{case_id}-{uuid.uuid4().hex[:6]}", task_queue=CLINICAL_QUEUE)


async def raw_history(handle: WorkflowHandle) -> bytes:
    """Every event's protobuf bytes. Payload data sits there as is; the JSON form would
    base64 it, and a search of that would find nothing even with no encryption at all."""
    history = await handle.fetch_history()
    return b"".join(event.SerializeToString() for event in history.events)


async def wait_for_review(handle: WorkflowHandle) -> dict:
    for _ in range(200):
        status = await handle.query(CaseTriageWorkflow.status)
        if status["review_status"] == "awaiting_review":
            return status
        await asyncio.sleep(0.05)
    raise AssertionError("never reached awaiting_review")


# --- Rule 2 -------------------------------------------------------------------------------

async def test_rule_case_ends_negative_with_no_model_call_and_no_notify(rig):
    outcome = await (await start_case(rig, RULE_CASE)).result()
    assert outcome.route.startswith("rule:R")
    assert outcome.final_label == "Negative"
    assert outcome.review_status == "closed_by_rule"
    assert rig.model_calls() == 0
    assert rig.rows("SELECT COUNT(*) FROM triage_results") == [(1,)]
    assert rig.rows("SELECT COUNT(*) FROM triage_inbox") == [(0,)]


# --- Rules 3, 7, 8, 10 --------------------------------------------------------------------

async def test_confirm_closes_the_case_with_the_model_label(rig):
    handle = await start_case(rig, MODEL_CASES[0])
    status = await wait_for_review(handle)
    await handle.execute_update(CaseTriageWorkflow.review,
                                ReviewInput(status["hospitalist"], "confirm"))
    outcome = await handle.result()
    assert outcome.review_status == "reviewed"
    assert outcome.final_label == outcome.model_label
    assert outcome.model_calls == 2
    assert outcome.escalation_level == 0
    assert rig.model_calls() == 2
    assert rig.rows("SELECT kind FROM triage_inbox") == [("new",)]
    assert rig.rows("SELECT COUNT(*) FROM triage_cases") == [(1,)]


async def test_review_validator_rejects_bad_reviews_then_accepts_an_override(rig):
    handle = await start_case(rig, MODEL_CASES[1])
    status = await wait_for_review(handle)
    for bad in (ReviewInput("someone-else", "confirm"),
                ReviewInput(status["hospitalist"], "override", "Negative", None),
                ReviewInput(status["hospitalist"], "maybe-later")):
        with pytest.raises(WorkflowUpdateFailedError):
            await handle.execute_update(CaseTriageWorkflow.review, bad)
    await handle.execute_update(
        CaseTriageWorkflow.review,
        ReviewInput(status["lead_hospitalist"], "override", "Negative", "outside the rubric"))
    outcome = await handle.result()
    assert (outcome.final_label, outcome.reviewer) == ("Negative", status["lead_hospitalist"])


# --- Rule 9: timers, with time skipping ---------------------------------------------------

async def test_no_review_reminds_then_escalates_then_records_not_reviewed(rig):
    outcome = await (await start_case(rig, MODEL_CASES[2])).result()
    assert outcome.review_status == "not_reviewed"
    assert outcome.escalation_level == 1
    kinds = [k for (k,) in rig.rows("SELECT kind FROM triage_inbox ORDER BY created_at")]
    assert kinds == ["new", "reminder", "escalation"]
    recipients = {r for (r,) in rig.rows("SELECT recipient FROM triage_inbox")}
    assert len(recipients) == 2  # the hospitalist, then the lead


async def test_review_after_escalation_is_still_accepted(rig):
    handle = await start_case(rig, MODEL_CASES[3], FAST)
    await wait_for_review(handle)
    await rig.env.sleep(130)  # past the reminder (60 s) and the escalation (120 s)
    status = await handle.query(CaseTriageWorkflow.status)
    assert status["escalation_level"] == 1
    await handle.execute_update(CaseTriageWorkflow.review,
                                ReviewInput(status["lead_hospitalist"], "confirm"))
    outcome = await handle.result()
    assert (outcome.review_status, outcome.escalation_level) == ("reviewed", 1)


# --- Rule 4: a model step that fails after its retries ------------------------------------

async def test_a_failed_parse_step_gives_maybe_and_still_goes_to_review(rig):
    settings = CaseSettings(fail_step="llm_parse", deadline_after_s=180,
                            reminder_after_s=60, escalate_after_s=120)
    outcome = await (await start_case(rig, MODEL_CASES[4], settings)).result()
    assert outcome.model_label == "Maybe"
    assert (outcome.failed_step, outcome.failed_attempts) == ("llm_parse", 3)
    assert rig.model_calls() == 1 + 3  # triage once, parse three times (each attempt paid)
    assert outcome.review_status == "not_reviewed"


# --- Rule 1: nightly, one child per case, a rerun duplicates nothing ----------------------

async def test_nightly_starts_one_child_per_case_and_a_rerun_starts_none(rig):
    ids = [RULE_CASE, *MODEL_CASES[5:7]]
    run_date = f"2026-12-{uuid.uuid4().int % 28 + 1:02d}-{uuid.uuid4().hex[:4]}"
    nightly = NightlyInput(run_date, ids, FAST, id_prefix=f"t{uuid.uuid4().hex[:6]}-")
    first = await rig.client.execute_workflow(
        NightlyTriageWorkflow.run, nightly, id=f"nightly-{run_date}", task_queue=CLINICAL_QUEUE)
    assert (first.started, first.already_started, first.closed) == (3, 0, 3)
    again = await rig.client.execute_workflow(
        NightlyTriageWorkflow.run, nightly, id=f"nightly-{run_date}-rerun",
        task_queue=CLINICAL_QUEUE)
    assert (again.started, again.already_started) == (0, 3)
    assert rig.rows("SELECT COUNT(*) FROM triage_results") == [(3,)]
    assert rig.rows("SELECT COUNT(*) FROM triage_cases") == [(3,)]


# --- Rule 12: no readable patient text in history -----------------------------------------

async def test_history_holds_no_note_text_with_the_codec(tmp_path):
    async for rig in _rig(tmp_path, data_converter(bytes(range(32)), "k1")):
        handle = await start_case(rig, MODEL_CASES[0], FAST)
        await handle.result()
        history = await raw_history(handle)
        note = CASES[MODEL_CASES[0]]["pre_op_note"]
        for fragment in (note[:30], "scheduled for", "Label:"):
            assert fragment.encode() not in history


async def test_without_the_codec_the_note_text_would_be_in_history(rig):
    # The control for the test above: proves the search would find the text if it were there.
    handle = await start_case(rig, MODEL_CASES[0], FAST)
    await handle.result()
    history = await raw_history(handle)
    assert b"Label:" in history
    assert MODEL_CASES[0].encode() in history


# --- Replay: today's code must replay a saved history -------------------------------------

async def test_saved_history_replays_with_todays_workflow_code():
    history = WorkflowHistory.from_json("triage-saved", SAVED_HISTORY.read_text())
    await Replayer(workflows=WORKFLOWS).replay_workflow(history)


async def test_a_fresh_history_replays(rig):
    handle = await start_case(rig, MODEL_CASES[0], FAST)
    await handle.result()
    await Replayer(workflows=WORKFLOWS).replay_workflow(await handle.fetch_history())


# --- P05 (docs/specs/cost-tracking.md rules 2 and 4) ----------------------------------------

async def test_per_case_cost_limit_stops_model_calls_and_sends_to_review(rig):
    settings = CaseSettings(cost_limit_usd=0.000001, reminder_after_s=60,
                            escalate_after_s=120, deadline_after_s=180)
    handle = await start_case(rig, MODEL_CASES[0], settings)
    status = await wait_for_review(handle)
    await handle.execute_update(CaseTriageWorkflow.review,
                                ReviewInput(status["hospitalist"], "confirm"))
    outcome = await handle.result()
    assert (outcome.stop_reason, outcome.model_calls, outcome.model_label) == (
        "cost_limit", 1, "Maybe")
    assert rig.model_calls() == 1  # the parse call was never made
    assert outcome.review_status == "reviewed"


async def test_spend_cap_sends_the_case_to_review_with_no_model_call(tmp_path):
    from scia.router.spend import SpendLedger
    ledger = SpendLedger(tmp_path / "spend.json", cap_usd=5.0)
    ledger.add(ledger.today(), "anthropic", 5.0)
    async for rig in _rig(tmp_path, spend=ledger):
        outcome = await (await start_case(rig, MODEL_CASES[0], FAST)).result()
        assert (outcome.stop_reason, outcome.model_calls) == ("spend_cap", 0)
        assert (outcome.failed_step, outcome.model_label) == ("llm_triage", "Maybe")
        assert rig.model_calls() == 0
