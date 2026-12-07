"""P04 triage: the pure parts and the Activities, without a Temporal server.

Spec: docs/specs/scm-triage-workflow.md (rule numbers below)."""

import base64
import json
import sqlite3
from pathlib import Path

import pytest
from temporalio.api.common.v1 import Payload
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from scia.router.router import load_router_config
from scia.triage.activities import TriageActivities, load_cases
from scia.triage.codec import EncryptionCodec, key_from_env
from scia.triage.fake import fake_parse_completion, fake_triage_completion
from scia.triage.model import CaseFacts, EffectInput, ModelStepInput, facts_from_case
from scia.triage.rules import check_output, parse_reply, rule_screen
from scia.triage.store import counts, init_triage_store, write_effect

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "data" / "eval" / "scm_cases.jsonl"
KEY = bytes(range(32))


def facts(**changes: str) -> CaseFacts:
    base = {
        "case_id": "SCM-X", "department": "Orthopedics", "admission": "inpatient",
        "location": "main_hospital", "managing_group": "in_house",
        "planned_post_op_level": "floor", "hospitalist": "hosp-ortho-1",
        "lead_hospitalist": "lead-hosp-1",
    }
    base.update(changes)
    return CaseFacts(**base)


@pytest.fixture
def acts(tmp_path: Path) -> TriageActivities:
    store = tmp_path / "triage.db"
    init_triage_store(store)
    return TriageActivities(
        store=store, cases_path=CASES,
        router_config=load_router_config(ROOT / "config" / "models.yaml"),
        router_log=tmp_path / "router.db",
        complete_triage=fake_triage_completion, complete_parse=fake_parse_completion,
    )


# --- Rule 2: the rule screen --------------------------------------------------------------

@pytest.mark.parametrize(("change", "expected"), [
    ({"admission": "outpatient"}, "R1"),
    ({"location": "satellite_surgery_center"}, "R2"),
    ({"managing_group": "external_group"}, "R3"),
    ({"planned_post_op_level": "icu"}, "R4"),
    ({}, None),
])
def test_rule_screen_names_the_rule_or_none(change, expected):
    assert rule_screen(facts(**change)) == expected


def test_rule_screen_agrees_with_every_case_in_the_file():
    for case in load_cases(CASES).values():
        assert rule_screen(facts_from_case(case)) == case["rule"], case["case_id"]


def test_load_case_returns_no_note_text(acts):
    found = ActivityEnvironment().run(acts.load_case, "SCM-001")
    assert found.case_id == "SCM-001"
    assert "scheduled for" not in json.dumps(found.__dict__)


# --- Rule 4: parse ------------------------------------------------------------------------

def test_parse_reads_good_json():
    text = json.dumps({"label": "Affirmative", "reasons": ["A5"], "quotes": ["HTN"]})
    assert parse_reply(text) == ("Affirmative", ["A5"], ["HTN"], True)


@pytest.mark.parametrize("text", ["not json", "{}", '{"label": "Yes"}', "[1, 2]"])
def test_parse_failure_gives_maybe(text):
    assert parse_reply(text) == ("Maybe", [], [], False)


# --- Rule 6: the output check -------------------------------------------------------------

def test_output_check_drops_quotes_not_in_the_note_and_unknown_reasons():
    checked = check_output(
        "Affirmative", ["A5", "Z9"], ["longstanding HTN", "made up text"],
        note="PMH: longstanding htn, BP 162/94.", medications=["lisinopril"],
    )
    assert checked.label == "Affirmative"
    assert checked.reasons == ["A5"]
    assert checked.quotes == ["longstanding HTN"]
    assert checked.quotes_dropped == 1


def test_output_check_finds_a_quote_in_the_medications():
    checked = check_output("Affirmative", ["A4"], ["metformin"], note="PMH: T2DM.",
                           medications=["metformin"])
    assert checked.quotes == ["metformin"]


# --- Rule 7: side effects once ------------------------------------------------------------

def effect(key: str = "triage-SCM-001/notify") -> EffectInput:
    return EffectInput(idem_key=key, case_id="SCM-001", workflow_id="triage-SCM-001",
                       kind="new", recipient="hosp-ortho-1", label="Maybe")


def test_same_key_twice_keeps_one_row_and_counts_tries(tmp_path):
    db = tmp_path / "t.db"
    init_triage_store(db)
    assert write_effect(db, "triage_inbox", effect()) is True
    assert write_effect(db, "triage_inbox", effect()) is False
    rows = sqlite3.connect(db).execute("SELECT tries FROM triage_inbox").fetchall()
    assert rows == [(2,)]
    assert counts(db)["inbox_rows"] == 1


def test_different_keys_make_different_rows(tmp_path):
    db = tmp_path / "t.db"
    init_triage_store(db)
    write_effect(db, "triage_inbox", effect("a/notify"))
    write_effect(db, "triage_inbox", effect("a/remind"))
    assert counts(db)["inbox_rows"] == 2


# --- Rule 3 and 15: model Activities with the fake model ----------------------------------

def test_llm_triage_returns_usage_and_logs_one_router_row(acts, tmp_path):
    step = ModelStepInput(case_id="SCM-001", workflow_id="triage-SCM-001", step="llm_triage")
    reply = ActivityEnvironment().run(acts.llm_triage, step)
    assert reply.input_tokens > 0
    assert reply.output_tokens > 0
    assert reply.cost_usd > 0
    assert reply.attempt == 1
    assert "Label:" in reply.text
    calls = sqlite3.connect(tmp_path / "router.db").execute("SELECT request_id FROM calls")
    assert [r[0] for r in calls] == ["triage-SCM-001/llm_triage/1"]


def test_llm_parse_turns_the_triage_text_into_a_label(acts):
    triage = ActivityEnvironment().run(
        acts.llm_triage, ModelStepInput("SCM-001", "triage-SCM-001", "llm_triage"))
    parsed = ActivityEnvironment().run(
        acts.llm_parse,
        ModelStepInput("SCM-001", "triage-SCM-001", "llm_parse", triage_text=triage.text))
    assert parsed.parse_ok is True
    assert parsed.label in ("Affirmative", "Maybe", "Negative")


def test_an_injected_failure_comes_after_the_model_call(acts, tmp_path):
    step = ModelStepInput("SCM-001", "triage-SCM-001", "llm_parse", fail=True, triage_text="x")
    with pytest.raises(ApplicationError, match="injected"):
        ActivityEnvironment().run(acts.llm_parse, step)
    rows = sqlite3.connect(tmp_path / "router.db").execute("SELECT COUNT(*) FROM calls")
    assert rows.fetchone() == (1,)


# --- Rule 12: the payload codec -----------------------------------------------------------

async def test_codec_round_trip_and_no_plain_text():
    codec = EncryptionCodec(KEY, "k1")
    original = Payload(metadata={"encoding": b"json/plain"}, data=b'"PMH: longstanding HTN"')
    [sealed] = await codec.encode([original])
    assert b"HTN" not in sealed.SerializeToString()
    assert sealed.metadata["encoding"] == b"binary/encrypted"
    assert await codec.decode([sealed]) == [original]


async def test_codec_with_another_key_cannot_read():
    [sealed] = await EncryptionCodec(KEY, "k1").encode([Payload(data=b"x")])
    with pytest.raises(ValueError, match="decrypt"):
        await EncryptionCodec(bytes(32), "k1").decode([sealed])


def test_key_from_env_needs_32_bytes():
    good = base64.b64encode(KEY).decode()
    assert key_from_env({"SCIA_CODEC_KEY": good}) == (KEY, "k1")
    with pytest.raises(ValueError, match="SCIA_CODEC_KEY"):
        key_from_env({})
    with pytest.raises(ValueError, match="32 bytes"):
        key_from_env({"SCIA_CODEC_KEY": base64.b64encode(b"short").decode()})


# --- Rules 13 and 14: worker options ------------------------------------------------------

def test_llm_worker_is_capped_and_runs_no_workflows():
    from scia.triage.worker import worker_options
    opts = worker_options("scia-llm", {"SCIA_LLM_MAX_CONCURRENT": "4"})
    assert (opts["max_concurrent_activities"], opts["workflows"]) == (4, [])
    assert "deployment_config" not in opts


def test_build_id_turns_on_pinned_worker_versioning():
    from temporalio.common import VersioningBehavior

    from scia.triage.worker import worker_options
    opts = worker_options("scia-clinical", {"SCIA_BUILD_ID": "b7"})
    config = opts["deployment_config"]
    assert config.version.build_id == "b7"
    assert config.use_worker_versioning is True
    assert config.default_versioning_behavior == VersioningBehavior.PINNED


def test_unknown_queue_is_refused():
    from scia.triage.worker import worker_options
    with pytest.raises(ValueError, match="task queue"):
        worker_options("scia-other", {})


def test_fake_model_delay_is_read_from_the_environment(monkeypatch):
    import time

    monkeypatch.setenv("SCIA_FAKE_MODEL_DELAY_S", "0.2")
    started = time.monotonic()
    fake_triage_completion(model="anthropic/claude-haiku-5-5", messages=[
        {"role": "system", "content": "x"}, {"role": "user", "content": "Pre-op note: HTN"}])
    assert time.monotonic() - started >= 0.2
