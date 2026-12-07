"""P07 worker-side pieces: fault hooks, the hospitalist role guard, heartbeats on model
Activities, and failure messages kept out of history.

Spec: docs/specs/simulation.md (rule numbers below). Time-skipping test server, fake model,
SQLite stores."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from temporalio import activity
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from scia.guard.rules import load_rules
from scia.router.router import load_router_config
from scia.sim.faults import Faults, init_sim_tables, startup_line
from scia.triage import activities as acts_module
from scia.triage.codec import data_converter
from scia.triage.fake import (
    BAD_OUTPUT,
    fake_parse_completion,
    fake_triage_completion,
    mock_reply,
)
from scia.triage.model import (
    CLINICAL_QUEUE,
    CaseInput,
    CaseSettings,
    ModelStepInput,
    ParseResult,
)
from scia.triage.rules import check_output, guard_quotes
from scia.triage.workflows import CaseTriageWorkflow
from tests.test_triage_workflow import CASES, FAST, _rig, raw_history, start_case

ROOT = Path(__file__).resolve().parent.parent
RULES = load_rules(ROOT / "config" / "rules.yaml")
CASE = CASES["SCM-001"]  # the fake quotes its note; one medication
QUOTE = "metastatic renal cell carcinoma"


def plan(db: Path, *rows: tuple) -> None:
    """Rows: (workflow_id, step, point, attempt, action, param)."""
    init_sim_tables(db)
    with sqlite3.connect(db) as conn:
        for row in rows:
            conn.execute("INSERT INTO sim_faults (fault_id, run_id, workflow_id, step, point,"
                         " attempt, action, param) VALUES (?, 't', ?, ?, ?, ?, ?, ?)",
                         (uuid.uuid4().hex, *row))


# --- Rule 7: the hospitalist role guard on model output -----------------------------------

def test_the_hospitalist_role_is_in_the_rules_file_without_billing():
    role = RULES.roles["hospitalist"]
    assert role.patients == "assigned"
    assert "billing" not in role.categories and "address" not in role.categories
    assert {"diagnoses", "medications_allergies"} <= role.categories


def test_a_quote_from_the_insurance_field_is_blocked_and_one_from_the_note_is_not():
    assert guard_quotes(RULES, [CASE["insurance_member_id"]], CASE) == 1
    assert guard_quotes(RULES, [QUOTE], CASE) == 0
    assert guard_quotes(RULES, ["not in the record at all"], CASE) == 0  # the code check's job


def test_an_unknown_role_may_see_no_field():
    assert guard_quotes(RULES, [QUOTE], CASE, role="nobody") == 1


def test_a_blocked_output_keeps_nothing_of_the_model_reply():
    checked = check_output("Affirmative", ["A5"], [CASE["insurance_member_id"]],
                           CASE["pre_op_note"], CASE["medications"], guard_blocked=1)
    assert (checked.label, checked.reasons, checked.quotes) == ("Maybe", [], [])
    assert checked.guard_blocked == 1


# --- Rule 3: hooks are off by default and fire once on their event ------------------------

def test_disabled_hooks_do_nothing_and_create_no_table(tmp_path):
    db = tmp_path / "s.db"
    faults = Faults(db, enabled=False)
    assert faults.at("model_call", "w", "llm_triage", 1) is None
    faults.event("w", "llm_triage", 1, "start")
    assert not db.exists()


def test_the_worker_says_at_start_whether_hooks_are_on():
    assert startup_line({}) == "fault hooks off"
    assert startup_line({"SCIA_FAULTS": "1"}).startswith("fault hooks ON")
    assert startup_line({"SCIA_FAULTS": "true"}) == "fault hooks off"  # exactly "1"


def test_a_one_shot_fault_fires_once_and_only_for_its_attempt(tmp_path):
    db = tmp_path / "s.db"
    plan(db, ("w1", "llm_triage", "model_call", 1, "rate_limit", ""))
    faults = Faults(db, enabled=True, pod="pod-a")
    assert faults.at("model_call", "w1", "llm_triage", 2) is None
    assert faults.at("model_call", "w1", "llm_parse", 1) is None
    assert faults.at("model_call", "w1", "llm_triage", 1).action == "rate_limit"
    assert faults.at("model_call", "w1", "llm_triage", 1) is None
    armed_by = sqlite3.connect(db).execute("SELECT armed_by FROM sim_faults").fetchone()
    assert armed_by == ("pod-a",)


def test_an_outage_row_hits_every_call_until_the_simulator_closes_it(tmp_path):
    db = tmp_path / "s.db"
    plan(db, ("*", "*", "model_call", 0, "outage", ""))
    faults = Faults(db, enabled=True)
    assert faults.at("model_call", "w1", "llm_triage", 1).action == "outage"
    assert faults.at("model_call", "w2", "llm_parse", 3).action == "outage"
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE sim_faults SET done_at = 'x'")
    assert faults.at("model_call", "w1", "llm_triage", 1) is None


def test_a_kill_fault_waits_until_released(tmp_path, monkeypatch):
    db = tmp_path / "s.db"
    plan(db, ("w1", "write_result", "after_write", 1, "kill", ""))
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE sim_faults SET released_at = 'now'")  # as if the kill missed
    assert Faults(db, enabled=True).at("after_write", "w1", "write_result", 1) is None


def test_an_unreadable_fault_table_means_no_fault(tmp_path):
    faults = Faults(tmp_path / "s.db", enabled=True)
    faults.target = tmp_path / "missing" / "x.db"
    assert faults.at("model_call", "w", "llm_triage", 1) is None


# --- Rule 4: drill replies, end to end through the workflow -------------------------------

async def test_guard_rejects_sends_the_case_to_review_with_nothing_of_the_reply(tmp_path):
    db = tmp_path / "triage.db"
    async for rig in _rig(tmp_path, rules=RULES, faults=Faults(db, enabled=True)):
        wid = f"triage-SCM-001-{uuid.uuid4().hex[:6]}"
        plan(db, (wid, "llm_triage", "model_call", 1, "quote_field", "insurance_member_id"))
        outcome = await _run(rig, wid, "SCM-001")
        assert (outcome.model_label, outcome.stop_reason) == ("Maybe", "guard_blocked")
        assert outcome.review_status == "not_reviewed"  # it waited for a person
        reasons = rig.rows("SELECT label, reasons FROM triage_inbox WHERE kind = 'new'")
        assert reasons == [("Maybe", "")]


async def test_bad_model_output_gives_maybe_with_parse_ok_false(tmp_path):
    db = tmp_path / "triage.db"
    async for rig in _rig(tmp_path, faults=Faults(db, enabled=True)):
        wid = f"triage-SCM-013-{uuid.uuid4().hex[:6]}"
        plan(db, (wid, "llm_parse", "model_call", 1, "bad_output", ""))
        outcome = await _run(rig, wid, "SCM-013")
        assert (outcome.model_label, outcome.parse_ok) == ("Maybe", False)
        assert outcome.failed_step is None  # the step worked; its reply was unusable
        assert rig.rows("SELECT parse_ok FROM triage_cases") == [(0,)]


async def test_rate_limits_are_retried_with_backoff_and_logged_as_errors(tmp_path):
    db = tmp_path / "triage.db"
    async for rig in _rig(tmp_path, faults=Faults(db, enabled=True)):
        wid = f"triage-SCM-013-{uuid.uuid4().hex[:6]}"
        plan(db, (wid, "llm_triage", "model_call", 1, "rate_limit", ""),
             (wid, "llm_triage", "model_call", 2, "rate_limit", ""))
        outcome = await _run(rig, wid, "SCM-013")
        assert outcome.model_label == "Affirmative" and outcome.failed_step is None
        errors = sqlite3.connect(rig.router_log).execute(
            "SELECT request_id, error_type FROM calls WHERE status = 'error' ORDER BY request_id"
        ).fetchall()
        assert errors == [(f"{wid}/llm_triage/1", "RateLimitError"),
                          (f"{wid}/llm_triage/2", "RateLimitError")]
        events = sqlite3.connect(db).execute(
            "SELECT attempt, event FROM sim_events WHERE step = 'llm_triage'"
            " ORDER BY at").fetchall()
        assert events == [(1, "start"), (1, "end"), (2, "start"), (2, "end"),
                          (3, "start"), (3, "end")]


async def test_a_model_outage_sends_the_case_to_review_as_model_unavailable(tmp_path):
    db = tmp_path / "triage.db"
    async for rig in _rig(tmp_path, faults=Faults(db, enabled=True)):
        plan(db, ("*", "*", "model_call", 0, "outage", ""))
        wid = f"triage-SCM-013-{uuid.uuid4().hex[:6]}"
        outcome = await _run(rig, wid, "SCM-013")
        assert (outcome.stop_reason, outcome.failed_step) == ("model_unavailable", "llm_triage")
        assert outcome.model_label == "Maybe"
        assert rig.rows("SELECT kind FROM triage_inbox WHERE kind = 'new'") == [("new",)]


# --- Rule 8 (T0c): model Activities heartbeat while the call runs -------------------------
# The time-skipping server skips past a heartbeat timeout while an Activity sleeps, so the
# beats are counted here with the SDK's ActivityEnvironment; the k3s drill
# llm-worker-dies-mid-call shows the timeout itself at work.

def _beats(tmp_path: Path, monkeypatch, every_s: float) -> int:
    monkeypatch.setenv("SCIA_FAKE_MODEL_DELAY_S", "1.0")
    monkeypatch.setattr(acts_module, "HEARTBEAT_EVERY_S", every_s)
    acts = acts_module.TriageActivities(
        store=tmp_path / "t.db", cases_path=ROOT / "data" / "eval" / "scm_cases.jsonl",
        router_config=load_router_config(ROOT / "config" / "models.yaml"),
        router_log=tmp_path / "r.db", complete_triage=fake_triage_completion,
        complete_parse=fake_parse_completion)
    env = ActivityEnvironment()
    beats: list[tuple] = []
    env.on_heartbeat = lambda *details: beats.append(details)
    result = env.run(acts.llm_triage, ModelStepInput("SCM-013", "w-hb", "llm_triage"))
    assert result.text.startswith("Label:")
    return len(beats)


def test_a_slow_model_call_heartbeats_while_it_runs(tmp_path, monkeypatch):
    assert _beats(tmp_path, monkeypatch, every_s=0.2) >= 3


def test_with_a_long_beat_interval_a_one_second_call_sends_none(tmp_path, monkeypatch):
    # The control: the beats above come from the side thread, not from anything else.
    assert _beats(tmp_path, monkeypatch, every_s=100.0) == 0


def test_model_steps_carry_a_heartbeat_timeout():
    assert CaseSettings().llm_heartbeat_s == 10.0
    assert acts_module.HEARTBEAT_EVERY_S < CaseSettings().llm_heartbeat_s / 2


# --- Rule 13 (T0d): failure messages, note text, medications and quotes stay out of history -

def _careless_parse(acts):
    """A parse step whose error message holds patient text, as careless code might."""
    @activity.defn(name="llm_parse")
    def llm_parse(step: ModelStepInput) -> ParseResult:
        case = acts.cases[step.case_id]
        raise ApplicationError(f"cannot parse for {case['pre_op_note'][:60]}; meds "
                               f"{', '.join(case['medications'])}", non_retryable=True)
    return [acts.llm_triage, llm_parse]


SECRETS = (CASE["pre_op_note"][:40], CASE["medications"][0], QUOTE, "Label:")


async def _failed_history(rig) -> bytes:
    handle = await start_case(rig, "SCM-001", FAST)
    outcome = await handle.result()
    assert outcome.failed_step == "llm_parse"
    return await raw_history(handle)


async def test_with_the_codec_no_patient_text_is_in_history_even_in_failures(tmp_path):
    async for rig in _rig(tmp_path, data_converter(bytes(range(32)), "k1"),
                          llm_override=_careless_parse):
        history = await _failed_history(rig)
        for text in SECRETS:
            assert text.encode() not in history, text


async def test_without_the_codec_the_same_run_shows_all_of_it(tmp_path):
    # The control: the search finds each piece when nothing is encrypted.
    async for rig in _rig(tmp_path, llm_override=_careless_parse):
        history = await _failed_history(rig)
        for text in SECRETS:
            assert text.encode() in history, text


# --- helpers ------------------------------------------------------------------------------

async def _run(rig, wid: str, case_id: str):
    handle = await rig.client.start_workflow(
        CaseTriageWorkflow.run, CaseInput(case_id, "2026-12-07", FAST), id=wid,
        task_queue=CLINICAL_QUEUE)
    return await handle.result()


def test_bad_output_is_not_json():
    reply = mock_reply(BAD_OUTPUT)(model="anthropic/claude-haiku-5-5",
                                   messages=[{"role": "user", "content": "x"}])
    assert reply.choices[0].message.content == BAD_OUTPUT


@pytest.fixture(autouse=True)
def _no_faults_env(monkeypatch):
    monkeypatch.delenv("SCIA_FAULTS", raising=False)
