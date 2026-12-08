"""P07 simulator, the pure parts. Spec: docs/specs/simulation.md (rules 1, 2, 11, 12)."""

from collections import Counter
from pathlib import Path

import pytest

from scia.sim.plan import (
    alert_fires,
    assign_profiles,
    compare,
    load_config,
    load_scenarios,
    max_concurrency,
    pick_cases,
    pick_targets,
)

ROOT = Path(__file__).resolve().parent.parent
SCENARIOS = load_scenarios(ROOT / "sim" / "scenarios")
POOL = [f"SCM-{n:03d}" for n in range(1, 101)]
REQUIRED = [
    "llm-worker-dies-mid-call", "worker-dies-after-model-reply",
    "clinical-worker-dies-after-write", "temporal-server-down", "postgres-down",
    "model-rate-limited", "model-outage", "bad-model-output", "guard-rejects", "no-reviewer",
    "deploy-mid-wait", "burst-20", "network-partition-worker",
]


def test_all_thirteen_scenarios_have_files_in_order():
    assert [s.name for s in SCENARIOS] == REQUIRED
    assert [s.number for s in SCENARIOS] == list(range(1, 14))
    assert all(s.checks and s.checks[0] == "all_closed" for s in SCENARIOS)


def test_drill_timers_come_from_config():
    config = load_config(ROOT / "config" / "simulation.yaml")
    assert (config.reminder_after_s, config.escalate_after_s, config.deadline_after_s) == (
        20, 40, 60)
    assert (config.target_open, config.burst, config.alert_above) == (10, 20, 20)


def test_the_same_seed_picks_the_same_cases_and_another_seed_does_not():
    assert pick_cases(7, "burst-20", 20, POOL) == pick_cases(7, "burst-20", 20, POOL)
    assert pick_cases(7, "burst-20", 20, POOL) != pick_cases(8, "burst-20", 20, POOL)
    assert pick_cases(7, "burst-20", 5, list(reversed(POOL))) == pick_cases(
        7, "burst-20", 5, POOL)  # file order does not matter


def test_scenarios_do_not_share_picks():
    assert pick_cases(7, "burst-20", 10, POOL) != pick_cases(7, "no-reviewer", 10, POOL)


def test_profiles_follow_the_mix_and_the_seed():
    cases = POOL[:10]
    mix = {"confirm": 0.4, "override": 0.2, "late": 0.2, "never": 0.2}
    profiles = assign_profiles(3, "x", cases, mix)
    assert Counter(profiles.values()) == {"confirm": 4, "override": 2, "late": 2, "never": 2}
    assert profiles == assign_profiles(3, "x", cases, mix)
    assert set(assign_profiles(3, "x", cases, {"never": 1.0}).values()) == {"never"}


def test_an_unknown_profile_is_refused():
    with pytest.raises(ValueError, match="unknown"):
        assign_profiles(1, "x", POOL[:3], {"sometimes": 1.0})


def test_fault_targets_are_seeded_and_among_the_cases():
    cases = POOL[:6]
    assert pick_targets(5, "bad-model-output", cases, 2) == pick_targets(
        5, "bad-model-output", cases, 2)
    assert set(pick_targets(5, "bad-model-output", cases, 2)) <= set(cases)


def test_max_concurrency_counts_overlapping_calls_and_skips_cut_off_ones():
    events = [
        ("w1", "llm_triage", 1, "start", "2026-12-07T00:00:00Z"),
        ("w2", "llm_triage", 1, "start", "2026-12-07T00:00:01Z"),
        ("w1", "llm_triage", 1, "end", "2026-12-07T00:00:02Z"),
        ("w3", "llm_triage", 1, "start", "2026-12-07T00:00:02Z"),
        ("w2", "llm_triage", 1, "end", "2026-12-07T00:00:03Z"),
        ("w3", "llm_triage", 1, "end", "2026-12-07T00:00:04Z"),
        ("w4", "llm_triage", 1, "start", "2026-12-07T00:00:01Z"),  # cut off: no end
    ]
    assert max_concurrency(events) == 2


def test_the_alert_is_silent_at_the_threshold_and_fires_above_it():
    assert alert_fires(20, above=20) is False
    assert alert_fires(21, above=20) is True


def _report(label: str, passed: bool = True) -> dict:
    case = {"model_label": label, "final_label": label, "review_status": "reviewed",
            "escalation_level": 0, "stop_reason": None, "writes": 1,
            "notifies": {"new": 1}, "attempts": 3, "seconds": 12.5}
    return {"scenarios": [{"name": "burst-20", "checks": [{"name": "cap_holds",
                                                            "passed": passed}],
                           "cases": {"SCM-001": case}}]}


def test_compare_ignores_timings_and_retries_but_not_end_states():
    a, b = _report("Maybe"), _report("Maybe")
    b["scenarios"][0]["cases"]["SCM-001"]["attempts"] = 4
    b["scenarios"][0]["cases"]["SCM-001"]["seconds"] = 99.0
    assert compare(a, b) == []
    diff = compare(a, _report("Affirmative"))
    assert len(diff) == 1 and diff[0].startswith("burst-20 cases SCM-001: ")
    assert compare(a, _report("Maybe", passed=False)) == [
        "burst-20 checks cap_holds: True != False"]
