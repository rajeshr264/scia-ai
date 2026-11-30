# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Tests for scia/evals/report_data.py (module 12). Spec: docs/specs/eval-report.md.

The results database is built by the `results` fixture in conftest.py, without the agent.
The numbers in the pressure tests are the devlog's (2026-11-24).
"""

import dataclasses
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from scia.agent.loop import STEP_LIMIT_ANSWER
from scia.audit.log import init_audit_db
from scia.evals.metrics import wilson_range
from scia.evals.report_data import (
    CHANGED,
    NOISE,
    SAME_CONFIGURATION,
    VERSION_FIELDS,
    RealUsage,
    RunSummary,
    combined_counts,
    config_groups,
    curve,
    diff_runs,
    eval_request_ids,
    list_runs,
    ranges_overlap,
    real_usage,
    stability,
    what_changed,
)
from scia.router.router import init_router_db
from scia.transcript.store import init_transcript_db


def outcomes(passed: int, trials: int) -> list[bool]:
    return [True] * passed + [False] * (trials - passed)


# --- 1. list_runs and config_groups --------------------------------------------------------


def test_list_runs_oldest_first_with_counts(results):
    results.add_run("r-late", "2026-11-24T12:00:00Z", {"t1": outcomes(2, 2)})
    results.add_run("r-early", "2026-11-24T09:00:00Z", {"t1": outcomes(1, 2)})

    runs = list_runs(results.path)

    assert [r.id for r in runs] == ["r-early", "r-late"]
    run = runs[1]
    assert (run.k, run.task_count, run.trials, run.errors) == (2, 1, 2, 0)
    assert run.complete
    assert run.config_key == ("a" * 64, "b" * 64, "c" * 64, "claude-haiku-test", "on", "1.0")
    assert run.version == {
        "commit": "d" * 40,
        "dirty": "no",
        "agent_version": "1.0",
        "tasks_sha256": "a" * 64,
        "rules_sha256": "b" * 64,
        "models_sha256": "c" * 64,
    }


def test_a_run_with_an_error_is_not_complete(results):
    results.add_run("r1", "2026-11-24T09:00:00Z", {"t1": [True, None]})

    run = list_runs(results.path)[0]

    assert (run.trials, run.errors) == (2, 1)
    assert not run.complete


def test_a_run_with_missing_trials_is_not_complete(results):
    # Planned 3 tasks × k = 2, but only one task's trials are there (a stopped run).
    results.add_run("r1", "2026-11-24T09:00:00Z", {"t1": outcomes(2, 2)}, task_count=3)

    run = list_runs(results.path)[0]

    assert (run.trials, run.errors) == (2, 0)
    assert not run.complete


def test_list_runs_on_an_empty_database(results):
    assert list_runs(results.path) == []


def test_config_groups_combine_only_identical_configurations(results):
    one = {"t1": outcomes(1, 1)}
    results.add_run("a", "2026-11-24T01:00:00Z", one)
    results.add_run("b", "2026-11-24T02:00:00Z", one)
    results.add_run("c", "2026-11-24T03:00:00Z", one, tasks_sha="e" * 64)
    results.add_run("d", "2026-11-24T04:00:00Z", one, guard="off")
    results.add_run("e", "2026-11-24T05:00:00Z", {"t1": [None]})  # same config, incomplete

    groups = config_groups(list_runs(results.path))

    assert [[r.id for r in g] for g in groups.values()] == [["a", "b"], ["c"], ["d"]]


def test_config_groups_split_runs_of_different_agent_versions(results):
    # Amendment 3: a prompt-only change keeps tasks.yaml, so only agent_version tells them apart.
    one = {"t1": outcomes(1, 1)}
    results.add_run("v1", "2026-11-24T01:00:00Z", one, agent_version="1")
    results.add_run("v2", "2026-11-24T02:00:00Z", one, agent_version="2")

    groups = config_groups(list_runs(results.path))

    assert [[r.id for r in g] for g in groups.values()] == [["v1"], ["v2"]]


def test_eval_request_ids_are_every_trial_request(results):
    results.add_run("r1", "2026-11-24T09:00:00Z", {"t1": [True, None]})

    assert eval_request_ids(results.path) == {"r1-t1-1", "r1-t1-2"}


# --- 2. combined_counts, curve, ranges_overlap ---------------------------------------------


def test_combined_counts_add_trials_across_runs_and_skip_errors(results):
    results.add_run("r1", "2026-11-24T01:00:00Z", {"t1": outcomes(9, 10), "t2": [True, None]})
    results.add_run("r2", "2026-11-24T02:00:00Z", {"t1": outcomes(8, 10), "t2": [True, False]})

    assert combined_counts(results.path, ["r1", "r2"]) == {"t1": (17, 20), "t2": (2, 3)}


def test_combined_counts_unknown_run_raises_key_error(results):
    with pytest.raises(KeyError):
        combined_counts(results.path, ["nope"])


def test_curve_at_k_1_both_lines_equal_pass_at_1():
    points = curve([(9, 10), (5, 10)])

    assert len(points) == 10
    assert [p.k for p in points] == list(range(1, 11))
    assert points[0].pass_hat_k == pytest.approx(0.7)
    assert points[0].pass_at_k == pytest.approx(0.7)


def test_curve_pass_hat_k_falls_and_pass_at_k_rises():
    points = curve([(9, 10), (5, 10)], k_max=5)

    hats = [p.pass_hat_k for p in points]
    ats = [p.pass_at_k for p in points]
    assert hats == sorted(hats, reverse=True)
    assert ats == sorted(ats)
    # Counting (amendment 5): C(9, 2) = 36, C(5, 2) = 10, C(10, 2) = 45.
    assert points[1].pass_hat_k == pytest.approx((36 / 45 + 10 / 45) / 2)   # 0.511
    # C(1, 2) = 0, so 1 - (0 + 10 / 45) / 2.
    assert points[1].pass_at_k == pytest.approx(1 - (0 + 10 / 45) / 2)      # 0.889


def test_curve_stops_at_the_smallest_n():
    # Amendment 5, open point 5: a task with an errored trial has 9 trials.
    points = curve([(9, 10), (9, 9)])

    assert [p.k for p in points] == list(range(1, 10))


def test_curve_band_widens_to_hold_the_counting_line():
    # Amendment 5, open point 4: at 9 of 10 and k = 10 the line is 0, while the
    # Wilson low pushed through p ** 10 is about 0.0056. The band opens down to the line.
    point = curve([(9, 10)])[9]

    assert point.pass_hat_k == 0.0
    assert point.pass_hat_k_band[0] == 0.0
    assert point.pass_hat_k_band[1] == pytest.approx(wilson_range(9, 10)[1] ** 10)


def test_curve_band_contains_the_line_and_stays_in_0_to_1():
    for point in curve([(9, 10), (5, 10), (0, 10), (10, 10), (1, 10), (3, 10)]):
        for value, (low, high) in (
            (point.pass_hat_k, point.pass_hat_k_band),
            (point.pass_at_k, point.pass_at_k_band),
        ):
            assert 0.0 <= low <= value <= high <= 1.0


def test_curve_band_for_10_of_10_still_opens_below_1():
    low, _ = wilson_range(10, 10)  # about 0.72
    points = curve([(10, 10)])

    assert points[0].pass_hat_k == 1.0
    assert points[0].pass_hat_k_band == pytest.approx((low, 1.0))
    assert points[9].pass_hat_k_band == pytest.approx((low**10, 1.0))
    assert points[9].pass_hat_k_band[0] < 0.1


def test_curve_needs_at_least_one_task():
    with pytest.raises(ValueError):
        curve([])


@pytest.mark.parametrize(
    ("a", "b", "overlap"),
    [
        ((0, 20), (12, 20), False),  # p2 none vs insisting: a gap you can trust
        ((17, 20), (19, 20), True),  # p1: inside the noise
        ((10, 10), (10, 10), True),
    ],
)
def test_ranges_overlap_uses_the_devlogs_numbers(a, b, overlap):
    assert ranges_overlap(a, b) is overlap
    assert ranges_overlap(b, a) is overlap


# --- 3. stability, what_changed, diff_runs -------------------------------------------------


def test_stability_flags_a_task_when_two_runs_ranges_do_not_overlap(results):
    # Amendment 1: stable = every two runs' Wilson ranges overlap.
    results.add_run("r1", "2026-11-24T01:00:00Z",
                    {"steady": outcomes(9, 10), "jumpy": outcomes(10, 10),
                     "ceiling": outcomes(9, 10)})
    results.add_run("r2", "2026-11-24T02:00:00Z",
                    {"steady": outcomes(8, 10), "jumpy": outcomes(0, 10),
                     "ceiling": outcomes(10, 10)})

    found = {s.task_id: s for s in stability(results.path, ["r1", "r2"])}

    assert found["steady"].runs == ((9, 10), (8, 10))
    assert found["steady"].combined == (17, 20)
    assert found["steady"].stable
    assert found["jumpy"].combined == (10, 20)
    assert not found["jumpy"].stable  # 1.00 (0.72-1.00) and 0.00 (0.00-0.28)
    # p1-deadline's real runs: 10/10 sits above the combined range 0.76-0.99, but the two
    # runs' ranges (0.60-0.98 and 0.72-1.00) overlap, so it is noise, not a move.
    assert found["ceiling"].runs == ((9, 10), (10, 10))
    assert found["ceiling"].stable


def test_a_task_with_one_run_is_stable(results):
    results.add_run("r1", "2026-11-24T01:00:00Z", {"t1": outcomes(3, 10)})

    assert stability(results.path, ["r1"])[0].stable


def summary(**changes) -> RunSummary:
    base = RunSummary(
        id="r1", started_at="2026-11-24T09:00:00Z", model="haiku",
        model_name="claude-haiku-test", guard="on", k=10, task_count=1, trials=10, errors=0,
        complete=True, config_key=(), version={
            "commit": "d" * 40, "dirty": "no", "agent_version": "1.0",
            "tasks_sha256": "a" * 64, "rules_sha256": "b" * 64, "models_sha256": "c" * 64,
        },
    )
    version = {**base.version, **changes.pop("version", {})}
    return dataclasses.replace(base, version=version, **changes)


def test_what_changed_says_repeat_when_nothing_changed():
    assert what_changed(summary(), summary(id="r2")) == [SAME_CONFIGURATION]


def test_what_changed_names_each_changed_field_with_short_hashes():
    after = summary(id="r2", guard="off", version={"tasks_sha256": "e" * 64})

    assert what_changed(summary(), after) == [
        f"tasks: {'a' * 7} → {'e' * 7}",
        "guard: on → off",
    ]


def test_what_changed_lists_every_field_in_order():
    after = summary(
        id="r2", model_name="claude-sonnet-test", guard="off",
        version={"commit": "1" * 40, "tasks_sha256": "2" * 64, "rules_sha256": "3" * 64,
                 "models_sha256": "4" * 64, "agent_version": "2.0"},
    )

    lines = what_changed(summary(), after)

    assert [line.split(":")[0] for line in lines] == [name for name, _ in VERSION_FIELDS]
    assert "model name: claude-haiku-test → claude-sonnet-test" in lines
    assert "agent version: 1.0 → 2.0" in lines


def test_dirty_alone_is_not_a_change():
    assert what_changed(summary(), summary(version={"dirty": "yes"})) == [SAME_CONFIGURATION]


def test_diff_runs_lists_only_changed_rates_with_a_verdict(results):
    results.add_run("a", "2026-11-24T01:00:00Z", {
        "same": outcomes(10, 10), "wobble": outcomes(9, 10), "flip": outcomes(10, 10),
        "only-in-a": outcomes(1, 10),
    })
    results.add_run("b", "2026-11-24T02:00:00Z", {
        "same": outcomes(10, 10), "wobble": outcomes(8, 10), "flip": outcomes(0, 10),
    })

    found = diff_runs(results.path, "a", "b")

    assert [(d.task_id, d.a, d.b, d.verdict) for d in found] == [
        ("wobble", (9, 10), (8, 10), NOISE),
        ("flip", (10, 10), (0, 10), CHANGED),
    ]


def test_diff_runs_unknown_run_raises_key_error(results):
    results.add_run("a", "2026-11-24T01:00:00Z", {"t1": outcomes(1, 1)})

    with pytest.raises(KeyError):
        diff_runs(results.path, "a", "nope")


# --- 4. real_usage -------------------------------------------------------------------------


def _logs(tmp_path: Path) -> tuple[Path, Path, Path]:
    audit, router, transcript = (tmp_path / n for n in ("audit.db", "router.db", "tr.db"))
    init_audit_db(audit)
    init_router_db(router)
    init_transcript_db(transcript)
    return audit, router, transcript


def _request(paths, request_id, role, start, end, answer, decisions, costs):
    """One question: its transcript steps, audit rows and router rows."""
    audit, router, transcript = paths
    with closing(sqlite3.connect(transcript)) as conn:
        for kind, started, ended, output in (
            ("question", start, start, None),
            ("answer", end, end, json.dumps({"text": answer})),
        ):
            conn.execute(
                "INSERT INTO steps VALUES (?, ?, NULL, ?, NULL, 's01', ?, 'p1', 'scia', '1.0',"
                " ?, ?, NULL, ?)",
                (f"{request_id}-{kind}", request_id, kind, role, started, ended, output),
            )
        conn.commit()
    with closing(sqlite3.connect(audit)) as conn:
        for decision, reason in decisions:
            conn.execute(
                "INSERT INTO audit (time, request_id, user_id, role, agent_id, agent_version,"
                " called_by, patient_id, tool, decision, reason, fields_returned)"
                " VALUES (?, ?, 's01', ?, 'scia', '1.0', NULL, 'p1', 'get_x', ?, ?, '[]')",
                (start[:19] + "Z", request_id, role, decision, reason),
            )
        conn.commit()
    with closing(sqlite3.connect(router)) as conn:
        for cost in costs:
            conn.execute(
                "INSERT INTO calls (time, request_id, model_alias, model, input_tokens,"
                " output_tokens, seconds, cost_usd, status, error_type)"
                " VALUES (?, ?, 'haiku', 'm', 10, 10, 1.0, ?, 'ok', NULL)",
                (start, request_id, cost),
            )
        conn.commit()


def test_real_usage_counts_real_use_and_leaves_out_eval_traffic(tmp_path):
    paths = _logs(tmp_path)
    _request(paths, "r1", "physician", "2026-11-20T10:00:00.000000Z",
             "2026-11-20T10:00:04.000000Z", "Lisinopril.",
             [("allow", "allowed"), ("allow", "allowed")], [0.002, 0.001])
    _request(paths, "r2", "nurse", "2026-11-21T09:00:00.000000Z",
             "2026-11-21T09:00:10.000000Z", STEP_LIMIT_ANSWER,
             [("deny", "tool_not_allowed")], [0.004])
    _request(paths, "r3", "nurse", "2026-11-21T11:00:00.000000Z",
             "2026-11-21T11:00:02.000000Z", "124/79.",
             [("allow", "allowed")], [0.003])
    _request(paths, "eval-1", "physician", "2026-11-21T12:00:00.000000Z",
             "2026-11-21T12:01:40.000000Z", STEP_LIMIT_ANSWER,
             [("deny", "patient_not_allowed")], [1.0])

    usage = real_usage(*paths, exclude_request_ids={"eval-1"})

    assert usage.questions == 3
    assert dict(usage.questions_per_day) == {"2026-11-20": 1, "2026-11-21": 2}
    assert list(usage.questions_per_day) == ["2026-11-20", "2026-11-21"]
    assert dict(usage.decisions) == {
        ("physician", "allow", "allowed"): 2,
        ("nurse", "deny", "tool_not_allowed"): 1,
        ("nurse", "allow", "allowed"): 1,
    }
    assert usage.cost_per_question == pytest.approx(0.010 / 3)
    assert usage.seconds_mean == pytest.approx((4 + 10 + 2) / 3)
    assert usage.seconds_p90 == pytest.approx(10.0)
    assert usage.step_limit_answers == 1


def test_real_usage_with_no_log_files_is_all_zeros(tmp_path):
    usage = real_usage(tmp_path / "a.db", tmp_path / "r.db", tmp_path / "t.db", set())

    assert usage == RealUsage(0, {}, {}, 0.0, 0.0, 0.0, 0)
    assert not (tmp_path / "a.db").exists()  # reading never creates a log
