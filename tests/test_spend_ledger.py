"""M4 T0: one spend ledger in Postgres for every caller.

Spec: docs/specs/cost-tracking.md rules 7 to 11. The Postgres tests run only when
SCIA_TEST_DATABASE_URL is set; each gets its own schema."""

import os
import threading
import uuid
from urllib.parse import quote

import litellm
import pytest

from scia.router.router import (
    ModelConfig,
    RouterConfig,
    call_model,
    cost_usd,
    estimate_usd,
    init_router_db,
)
from scia.router.spend import (
    PostgresSpendLedger,
    SpendCapReached,
    SpendLedger,
    caller_name,
    ledger_from_env,
)
from scia.store.db import connect

DAY = "2026-12-08"
TEST_URL = os.environ.get("SCIA_TEST_DATABASE_URL")
HAIKU = ModelConfig("haiku", "anthropic/claude-haiku-5-5", 0.10, 0.50, 1024)
ROUTER = RouterConfig(default="haiku", models={"haiku": HAIKU})
MESSAGES = [{"role": "user", "content": "Pre-op note: synthetic text " * 20}]
needs_pg = pytest.mark.skipif(TEST_URL is None, reason="SCIA_TEST_DATABASE_URL is not set")


def mock_complete(**kwargs):
    """A LiteLLM mock reply with set token counts (the mock's own counts are tiny)."""
    reply = litellm.completion(model=kwargs["model"], messages=kwargs["messages"],
                               mock_response="Label: Negative")
    reply.usage.prompt_tokens, reply.usage.completion_tokens = 300, 800
    return reply


# --- Rule 8: the worst case is known before the call ---------------------------------------

def test_rule8_estimate_is_never_below_the_cost_of_the_call(tmp_path):
    init_router_db(tmp_path / "router.db")
    reply = call_model(ROUTER, tmp_path / "router.db", "r1", MESSAGES, complete=mock_complete)
    assert estimate_usd(HAIKU, MESSAGES) >= reply.cost_usd > 0
    assert estimate_usd(HAIKU, MESSAGES) >= cost_usd(HAIKU, 0, HAIKU.max_tokens)


def test_file_ledger_keeps_its_old_rule_through_reserve_and_settle(tmp_path):
    ledger = SpendLedger(tmp_path / "spend.json", cap_usd=1.0)
    hold = ledger.reserve(DAY, "anthropic", 0.5)
    ledger.settle(hold, 0.75)
    ledger.release(ledger.reserve(DAY, "anthropic", 0.5))
    assert ledger.total(DAY) == pytest.approx(0.75)
    ledger.add(DAY, "anthropic", 0.25)
    with pytest.raises(SpendCapReached):
        ledger.reserve(DAY, "anthropic", 0.01)


# --- Rule 7: who spends, and which ledger ------------------------------------------------

def test_rule7_caller_names_a_pod_only_inside_kubernetes():
    assert caller_name("scia-llm", {"HOSTNAME": "laptop"}) == "scia-llm"
    k8s = {"HOSTNAME": "scia-llm-5b7-x", "KUBERNETES_SERVICE_HOST": "10.0.0.1"}
    assert caller_name("scia-llm", k8s) == "scia-llm/scia-llm-5b7-x"


def test_rule7_ledger_from_env_picks_file_none_or_postgres(tmp_path, monkeypatch):
    assert isinstance(ledger_from_env({}, "eval-harness", tmp_path / "s.json"), SpendLedger)
    assert ledger_from_env({"SCIA_FAKE_MODEL": "on"}, "x", tmp_path / "s.json") is None
    made = []
    monkeypatch.setattr("scia.router.spend.init_spend_table", made.append)
    pg = ledger_from_env({"SCIA_DATABASE_URL": "postgresql://h/db", "SCIA_FAKE_MODEL": "on"},
                         "scia-web", tmp_path / "s.json")
    assert isinstance(pg, PostgresSpendLedger)
    assert (pg.caller, pg.real, made) == ("scia-web", False, ["postgresql://h/db"])


# --- With a Postgres ---------------------------------------------------------------------

@pytest.fixture
def pg():
    assert TEST_URL is not None
    schema = f"t_{uuid.uuid4().hex[:12]}"
    with connect(TEST_URL) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
        conn.commit()
    sep = "&" if "?" in TEST_URL else "?"
    yield f"{TEST_URL}{sep}options={quote(f'-csearch_path={schema}')}"
    with connect(TEST_URL) as conn:
        conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
        conn.commit()


@needs_pg
def test_rule9_reservation_counts_until_settled_or_released(pg):
    ledger = PostgresSpendLedger(pg, "scia-llm/a", cap_usd=1.0)
    hold = ledger.reserve(DAY, "anthropic", 0.6, request_id="w/triage/1", model="m")
    assert ledger.total(DAY) == pytest.approx(0.6)
    with pytest.raises(SpendCapReached, match="pass the cap"):
        ledger.reserve(DAY, "anthropic", 0.5)
    ledger.settle(hold, 0.1)
    assert ledger.total(DAY) == pytest.approx(0.1)
    ledger.release(ledger.reserve(DAY, "anthropic", 0.5))
    assert ledger.total(DAY) == pytest.approx(0.1)
    assert [r["status"] for r in ledger.rows(DAY)] == ["spent", "released"]


@needs_pg
def test_rule10_fake_rows_are_written_but_never_count(pg):
    fake = PostgresSpendLedger(pg, "eval-harness", real=False, cap_usd=0.01)
    for _ in range(3):
        fake.settle(fake.reserve(DAY, "anthropic", 1.0), 0.5)
    assert fake.total(DAY) == 0.0
    assert [r["real"] for r in fake.rows(DAY)] == [False] * 3


@needs_pg
def test_rule11_two_workers_and_the_harness_spending_at_once_stop_at_the_cap(pg, tmp_path):
    """The proof for M4 T0: three callers, each in its own thread with its own ledger
    object, call the model through call_model until the cap refuses them."""
    cap = 0.02
    callers = ["scia-llm/worker-1", "scia-llm/worker-2", "eval-harness"]
    init_router_db(tmp_path / "router.db")
    refused: dict[str, int] = {}
    errors: list[BaseException] = []
    start = threading.Barrier(len(callers))

    def spend_until_refused(caller: str) -> None:
        ledger = PostgresSpendLedger(pg, caller, cap_usd=cap)
        start.wait()
        try:
            for n in range(500):
                try:
                    call_model(ROUTER, tmp_path / "router.db", f"{caller}/{n}", MESSAGES,
                               complete=mock_complete, spend=ledger)
                except SpendCapReached:
                    refused[caller] = n
                    return
        except BaseException as err:  # noqa: BLE001 - surfaced by the assert below
            errors.append(err)

    threads = [threading.Thread(target=spend_until_refused, args=(c,)) for c in callers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    print(f"rule11: calls before refusal {refused}")
    rows = PostgresSpendLedger(pg, "reader", cap_usd=cap).rows(SpendLedger.today())
    spent = sum(r["usd"] for r in rows if r["status"] == "spent")
    assert set(refused) == set(callers)                      # every caller was stopped
    assert {r["caller"] for r in rows} == set(callers)        # and each one spent first
    assert all(r["status"] == "spent" for r in rows)          # nothing left in flight
    print(f"rule11: spent ${spent:.6f} of cap ${cap:.2f}; rows {len(rows)}")
    assert spent <= cap                                       # the cap held for all of them
    assert spent + estimate_usd(HAIKU, MESSAGES) > cap        # and stopped only near it
