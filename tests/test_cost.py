"""P05: the spend ledger, the router's cap, and the cost report.

Spec: docs/specs/cost-tracking.md (rule numbers below)."""

import json
import threading

import pytest

from scia.router.router import ModelConfig, RouterConfig, call_model, init_router_db
from scia.router.spend import SpendCapReached, SpendLedger
from scia.triage.cost import cost_report, format_report

DAY = "2026-12-07"


# --- Rule 3: the ledger --------------------------------------------------------------------

def test_ledger_adds_per_day_and_provider(tmp_path):
    ledger = SpendLedger(tmp_path / "spend.json")
    ledger.add(DAY, "anthropic", 1.25)
    ledger.add(DAY, "openrouter", 0.5)
    ledger.add("2026-12-08", "anthropic", 9.0)
    assert ledger.total(DAY) == pytest.approx(1.75)
    assert json.loads((tmp_path / "spend.json").read_text())[DAY]["anthropic"] == 1.25


def test_ledger_refuses_at_the_cap(tmp_path):
    ledger = SpendLedger(tmp_path / "spend.json", cap_usd=5.0)
    ledger.add(DAY, "anthropic", 4.99)
    ledger.check(DAY)
    ledger.add(DAY, "anthropic", 0.01)
    with pytest.raises(SpendCapReached, match="5.00"):
        ledger.check(DAY)


def test_ledger_survives_writers_in_parallel(tmp_path):
    ledger = SpendLedger(tmp_path / "spend.json")
    threads = [threading.Thread(target=ledger.add, args=(DAY, "anthropic", 0.01))
               for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert ledger.total(DAY) == pytest.approx(0.50)


# --- Rule 3: the router keeps the cap -------------------------------------------------------

CONFIG = RouterConfig(default="m", models={"m": ModelConfig(
    alias="m", litellm_name="anthropic/claude-haiku-5-5", input_per_million=1_000_000.0,
    output_per_million=0.0, max_tokens=10)})


def fake_complete(**kwargs):
    import litellm
    return litellm.completion(model=kwargs["model"], messages=kwargs["messages"],
                              mock_response="ok")


def test_router_adds_each_call_and_refuses_once_capped(tmp_path):
    init_router_db(tmp_path / "r.db")
    ledger = SpendLedger(tmp_path / "spend.json", cap_usd=20.0)  # two calls reach it
    msgs = [{"role": "user", "content": "hi"}]
    reply = call_model(CONFIG, tmp_path / "r.db", "req-1", msgs, complete=fake_complete,
                       spend=ledger)
    assert ledger.total(ledger.today()) == pytest.approx(reply.cost_usd)  # 10 tokens: $10
    call_model(CONFIG, tmp_path / "r.db", "req-2", msgs, complete=fake_complete, spend=ledger)
    called = []
    with pytest.raises(SpendCapReached):
        call_model(CONFIG, tmp_path / "r.db", "req-3", msgs, spend=ledger,
                   complete=lambda **kw: called.append(1))
    assert called == []


def test_router_without_a_ledger_is_unchanged(tmp_path):
    init_router_db(tmp_path / "r.db")
    reply = call_model(CONFIG, tmp_path / "r.db", "req-1", [{"role": "user", "content": "x"}],
                       complete=fake_complete)
    assert reply.cost_usd > 0
    assert not (tmp_path / "spend.json").exists()


# --- Rules 5 and 6: the report ---------------------------------------------------------------

def row(wid: str, step: str, attempt: int, cost: float) -> dict:
    return {"request_id": f"{wid}/{step}/{attempt}", "cost_usd": cost,
            "input_tokens": 10, "output_tokens": 20}


def case(wid: str, cost: float, failed_step: str | None = None) -> dict:
    return {"workflow_id": wid, "cost_usd": cost, "failed_step": failed_step}


CALLS = [
    row("t-A", "llm_triage", 1, 0.01), row("t-A", "llm_parse", 1, 0.02),   # clean
    row("t-B", "llm_triage", 2, 0.01), row("t-B", "llm_parse", 1, 0.02),   # attempt 1 cut off
    row("t-C", "llm_triage", 1, 0.01), row("t-C", "llm_parse", 1, 0.02),   # parse failed 3x
    row("t-C", "llm_parse", 2, 0.02), row("t-C", "llm_parse", 3, 0.02),
]
CASES = [case("t-A", 0.03), case("t-B", 0.03), case("t-C", 0.01, "llm_parse"),
         case("t-D", 0.0)]  # t-D: closed by rule, no calls


def test_report_totals_per_case_step_and_run():
    r = cost_report(CALLS, CASES)
    assert r.total_cost == pytest.approx(0.13)
    assert r.per_case["t-C"]["cost"] == pytest.approx(0.07)
    assert r.per_case["t-D"]["cost"] == 0
    assert r.per_step["llm_parse"]["calls"] == 5
    assert r.calls == 8


def test_report_counts_retry_cost_and_unlogged_attempts():
    r = cost_report(CALLS, CASES)
    assert r.retry_cost == pytest.approx(0.04)  # t-C's two extra parse rows
    assert r.unlogged_attempts == 1  # t-B triage attempt 1
    assert r.uncounted_cost == pytest.approx(0.06)  # t-C's three failed parse attempts


def test_every_check_passes_when_the_numbers_agree_and_fails_when_not():
    assert all(ok for _, ok in cost_report(CALLS, CASES).checks)
    wrong = [*CASES[:3], case("t-D", 0.5)]
    assert not all(ok for _, ok in cost_report(CALLS, wrong).checks)


def test_format_report_prints_the_checks():
    text = format_report(cost_report(CALLS, CASES))
    assert "ok  per-case sum = run total" in text
    assert "unlogged attempts: 1" in text


def test_a_cut_off_attempt_gets_an_estimated_cost_outside_the_total():
    # P07: attempt 1 was cut off (no row); attempt 2 cost 0.00001. The estimate is labeled.
    calls = [{"request_id": "w1/llm_triage/2", "cost_usd": 0.00001},
             {"request_id": "w1/llm_parse/1", "cost_usd": 0.00001}]
    cases = [{"workflow_id": "w1", "cost_usd": 0.00002, "failed_step": None}]
    report = cost_report(calls, cases)
    assert report.unlogged_attempts == 1
    assert report.estimated_cost == pytest.approx(0.00001)
    assert report.total_cost == pytest.approx(0.00002)
    assert report.per_case["w1"]["estimated_cost"] == pytest.approx(0.00001)
    assert "estimated" in format_report(report)
    assert all(ok for _, ok in report.checks)


def test_refused_attempts_before_a_paid_one_are_not_extra_cost():
    # P07: attempts 1 and 2 got a 429 (no cost); attempt 3 was paid once. Nothing extra.
    calls = [{"request_id": "w1/llm_triage/1", "cost_usd": 0.0},
             {"request_id": "w1/llm_triage/2", "cost_usd": 0.0},
             {"request_id": "w1/llm_triage/3", "cost_usd": 0.00001}]
    report = cost_report(calls, [{"workflow_id": "w1", "cost_usd": 0.00001,
                                  "failed_step": None}])
    assert report.retry_cost == 0.0
    assert all(ok for _, ok in report.checks)
