"""Option (b) end to end in one process, against a test schema in Postgres.

    SCIA_TEST_DATABASE_URL=... uv run pytest prototypes/b1-durable-engine/tests -q

Fake model, short timers. Proves the steps, the review, the three timers, fencing and
lease expiry before anything runs in the cluster."""

import base64
import itertools
import os
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import pytest
from b1jobs import engine, steps
from b1jobs.worker import background, slot

from scia.guard.rules import load_rules
from scia.router.router import load_router_config
from scia.sim.faults import Faults
from scia.store.db import connect
from scia.triage import store
from scia.triage.activities import TriageActivities, load_cases
from scia.triage.fake import fake_parse_completion, fake_triage_completion, model_unavailable
from scia.triage.model import CaseSettings, facts_from_case
from scia.triage.rules import rule_screen

ROOT = Path(__file__).resolve().parents[3]
TEST_URL = os.environ.get("SCIA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(TEST_URL is None, reason="SCIA_TEST_DATABASE_URL is not set")
SETTINGS = CaseSettings(reminder_after_s=3, escalate_after_s=5, deadline_after_s=7,
                        llm_heartbeat_s=2)
KEY = base64.b64encode(b"k" * 32).decode()


@pytest.fixture
def pg():
    schema = f"t_{uuid.uuid4().hex[:12]}"
    with connect(TEST_URL) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
        conn.commit()
    sep = "&" if "?" in TEST_URL else "?"
    url = f"{TEST_URL}{sep}options={quote(f'-csearch_path={schema}')}"
    engine.init_tables(url)
    store.init_triage_store(url)
    yield url
    with connect(TEST_URL) as conn:
        conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
        conn.commit()


def acts(url, triage=fake_triage_completion):
    return TriageActivities(
        store=url, cases_path=ROOT / "data/eval/scm_cases.jsonl",
        router_config=load_router_config(ROOT / "config/models.yaml"), router_log=url,
        complete_triage=triage, complete_parse=fake_parse_completion,
        rules=load_rules(ROOT / "config/rules.yaml"), faults=Faults(None, enabled=False))


def cases(n_model, n_rule):
    all_cases = load_cases(ROOT / "data/eval/scm_cases.jsonl")
    model = [c for c, v in sorted(all_cases.items()) if not rule_screen(facts_from_case(v))]
    rule = [c for c, v in sorted(all_cases.items()) if rule_screen(facts_from_case(v))]
    return model[:n_model], rule[:n_rule]


def run_workers(url, a, seconds, pod="pod-a"):
    stop = threading.Event()
    sealer = engine.Sealer(KEY)
    threads = [threading.Thread(target=slot, args=(url, q, pod, "v1", a, sealer, stop))
               for q in ("llm", "llm", "clinical", "clinical")]
    threads.append(threading.Thread(target=background, args=(url, "llm", pod, "v1", stop)))
    for t in threads:
        t.start()
    return stop, threads


def wait_closed(url, n, timeout=40):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with connect(url) as conn:
            if conn.execute("SELECT COUNT(*) FROM triage_cases").fetchone()[0] >= n:
                return
        time.sleep(0.3)
    raise AssertionError("cases did not close")


def rows(url, sql):
    with connect(url) as conn:
        return conn.execute(sql).fetchall()


def test_cases_close_with_review_override_and_every_timer(pg):
    model, rule = cases(3, 1)
    for i, c in enumerate(model + rule):
        assert engine.start_case(pg, f"t-{i}-triage-{c}", c, "d", SETTINGS)
    assert not engine.start_case(pg, f"t-0-triage-{model[0]}", model[0], "d", SETTINGS)
    stop, threads = run_workers(pg, acts(pg), 30)
    try:
        # case 0: confirmed; case 1: overridden; case 2: nobody answers
        for i, decision in ((0, "confirm"), (1, "override")):
            wid = f"t-{i}-triage-{model[i]}"
            for _ in range(60):
                stage = rows(pg, f"SELECT stage, facts->>'hospitalist' FROM b1_cases"
                                 f" WHERE workflow_id = '{wid}'")[0]
                if stage[0] == "awaiting_review":
                    break
                time.sleep(0.2)
            with pytest.raises(engine.ReviewRefused):
                engine.review(pg, wid, "nobody", "confirm")
            engine.review(pg, wid, stage[1], decision, "Maybe" if i else None,
                          "drill" if i else None)
            with pytest.raises(engine.ReviewRefused):  # a second review is refused
                engine.review(pg, wid, stage[1], "confirm")
        wait_closed(pg, 4)
    finally:
        stop.set()
        for t in threads:
            t.join()
    closed = {r[0]: r[1:] for r in rows(
        pg, "SELECT workflow_id, review_status, escalation_level, final_label, route"
            " FROM triage_cases")}
    assert closed[f"t-0-triage-{model[0]}"][0] == "reviewed"
    assert closed[f"t-1-triage-{model[1]}"][2] == "Maybe"
    assert closed[f"t-2-triage-{model[2]}"][:2] == ("not_reviewed", 1)
    assert closed[f"t-3-triage-{rule[0]}"][0] == "closed_by_rule"
    kinds = rows(pg, "SELECT workflow_id, kind FROM triage_inbox ORDER BY 1, 2")
    assert [k for w, k in kinds if w.startswith("t-2-")] == ["escalation", "new", "reminder"]
    assert not [k for w, k in kinds if w.startswith("t-3-")]
    assert rows(pg, "SELECT COUNT(*) FROM triage_results")[0][0] == 4
    assert rows(pg, "SELECT MAX(tries) FROM triage_results")[0][0] == 1
    assert not rows(pg, "SELECT sealed FROM b1_cases WHERE sealed LIKE '%Quotes%'")


def test_a_lost_lease_is_fenced_and_the_job_runs_again_elsewhere(pg):
    model, _ = cases(1, 0)
    wid = f"t-0-triage-{model[0]}"
    engine.start_case(pg, wid, model[0], "d", SETTINGS)
    job = engine.claim(pg, "clinical", "dead-pod", "v1")  # claims load_case, then "crashes"
    assert job["step"] == "load_case"
    # nothing else happens until the lease runs out (30 s): make it run out now
    with connect(pg) as conn:
        conn.execute("UPDATE b1_jobs SET lease_until = clock_timestamp() WHERE id = ?",
                     (job["id"],))
        conn.commit()
    engine.sweep(pg)
    late = steps.run_step(acts(pg), job, model[0], lambda: None, 2)
    assert not engine.finish(pg, job, "dead-pod", late, engine.Sealer(KEY))  # fenced
    time.sleep(1.1)  # the retry waits out its backoff (1 s after attempt 1)
    again = engine.claim(pg, "clinical", "live-pod", "v1")
    assert (again["id"], again["attempt"]) == (job["id"], 2)
    outcomes = rows(pg, "SELECT attempt, pod, outcome, error_type FROM b1_attempts ORDER BY 1")
    assert outcomes == [(1, "dead-pod", "lease_expired", "timeout"), (2, "live-pod", None, None)]


def test_model_retries_with_backoff_then_a_person_decides(pg):
    model, _ = cases(1, 0)
    wid = f"t-0-triage-{model[0]}"
    engine.start_case(pg, wid, model[0], "d", SETTINGS)
    stop, threads = run_workers(pg, acts(pg, triage=model_unavailable), 30)
    try:
        for _ in range(100):
            if rows(pg, f"SELECT stage FROM b1_cases WHERE workflow_id = '{wid}'")[0][0] \
                    == "awaiting_review":
                break
            time.sleep(0.2)
    finally:
        stop.set()
        for t in threads:
            t.join()
    case = rows(pg, f"SELECT stop_reason, failed_step, failed_attempts, label FROM b1_cases"
                    f" WHERE workflow_id = '{wid}'")[0]
    assert case == ("model_unavailable", "llm_triage", 3, "Maybe")
    starts = [r[0] for r in rows(pg, "SELECT a.started_at FROM b1_attempts a JOIN b1_jobs j"
                                     " ON j.id = a.job_id WHERE j.step = 'llm_triage'"
                                     " ORDER BY a.attempt")]
    gaps = [(b - a).total_seconds() for a, b in itertools.pairwise(starts)]
    assert len(starts) == 3 and gaps[0] >= 0.9 and gaps[1] >= 1.8
