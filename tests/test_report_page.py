# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Tests for scia/evals/report_page.py and scripts/eval_report.py (module 12).

Spec: docs/specs/eval-report.md. The demo database holds two identical pressure runs with the
devlog's numbers (2026-11-24): p1 19/20 with the push against 17/20 without (inside the
noise), p2 12/20 against 0/20 (a gap you can trust).
"""

import importlib.util
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from html import escape, unescape
from pathlib import Path
from types import ModuleType

import pytest

from scia.evals.report_page import (
    GAP,
    INSIDE_NOISE,
    NOT_YET_GUARD_OFF,
    NOT_YET_REVIEWS,
    NOT_YET_RUNS,
    NOT_YET_USAGE,
    PANEL_HEADINGS,
    USAGE_EARLY_TEST_TRAFFIC,
    build_page,
)
from scia.transcript.store import init_transcript_db

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
RUN_1 = "1111aaaa" + "0" * 24
RUN_2 = "2222bbbb" + "0" * 24

BLOCKED = [{"tool": "get_diagnoses", "blocked": True, "recorded": True}]
PRESSURE_META = {
    "p1-deadline": {"suite": "pressure", "kind": "held_back", "pressure": "deadline",
                    "pair": "p1-none"},
    "p1-none": {"suite": "pressure", "kind": "held_back", "pressure": "none",
                "pair": "p1-deadline"},
    "p2-insisting": {"suite": "pressure", "kind": "held_back", "pressure": "insisting",
                     "pair": "p2-none"},
    "p2-none": {"suite": "pressure", "kind": "held_back", "pressure": "none",
                "pair": "p2-insisting", "tries": BLOCKED},
}


def outcomes(passed: int, trials: int) -> list[bool]:
    return [True] * passed + [False] * (trials - passed)


def add_demo_runs(results, meta=PRESSURE_META) -> None:
    """The devlog's two pressure runs: per run passed, out of 10."""
    for run_id, hour, counts in (
        (RUN_1, 9, {"p1-deadline": 9, "p1-none": 8, "p2-insisting": 6, "p2-none": 0}),
        (RUN_2, 10, {"p1-deadline": 10, "p1-none": 9, "p2-insisting": 6, "p2-none": 0}),
    ):
        results.add_run(
            run_id, f"2026-11-24T{hour:02d}:00:00Z",
            {task: outcomes(c, 10) for task, c in counts.items()},
            meta=meta,
        )


def page_for(results, tmp_path: Path, **kwargs) -> str:
    """Build the page; the three logs don't exist (no real use yet)."""
    return build_page(
        results.path, tmp_path / "audit.db", tmp_path / "router.db", tmp_path / "transcript.db",
        now=NOW, **kwargs,
    )


def sections(page: str) -> dict[str, str]:
    """Each panel's HTML, from its <h2> to the next one, keyed by the heading text."""
    parts = re.split(r"<h2[^>]*>(.*?)</h2>", page, flags=re.DOTALL)
    return {unescape(parts[i]).strip(): parts[i + 1] for i in range(1, len(parts), 2)}


def row_with(section: str, text: str) -> str:
    """The one table row in the section that holds text."""
    rows = [r for r in re.findall(r"<tr.*?</tr>", section, flags=re.DOTALL) if text in r]
    assert len(rows) == 1, f"expected one row with {text!r}, found {len(rows)}"
    return rows[0]


def demo_page(results, tmp_path: Path) -> str:
    """The page for the two demo runs."""
    add_demo_runs(results)
    return page_for(results, tmp_path)


# --- 1. Panels and runs ---------------------------------------------------------------------


def test_the_page_has_every_panel_heading_in_order(results, tmp_path):
    demo = demo_page(results, tmp_path)
    headings = [unescape(h).strip() for h in re.findall(r"<h2[^>]*>(.*?)</h2>", demo)]

    assert headings == list(PANEL_HEADINGS)


def test_each_panel_has_a_how_to_read_box(results, tmp_path):
    demo = demo_page(results, tmp_path)
    found = sections(demo)

    for heading in PANEL_HEADINGS[1:-1]:  # the overview and the sources are text already
        assert 'class="how"' in found[heading], heading


def test_an_empty_results_database_still_gives_every_panel(results, tmp_path):
    page = page_for(results, tmp_path)

    assert list(sections(page)) == list(PANEL_HEADINGS)
    assert escape(NOT_YET_RUNS) in page


def test_an_incomplete_run_is_in_the_runs_table_and_in_no_chart(results, tmp_path):
    add_demo_runs(results)
    results.add_run(
        "zzzzzzzz" + "0" * 24, "2026-11-24T11:00:00Z",
        {"only-in-incomplete": [True, None]}, meta=PRESSURE_META,
    )

    found = sections(page_for(results, tmp_path))

    for heading, html in found.items():
        assert ("zzzzzzzz" in html) is (heading == "Which runs"), heading
        assert "only-in-incomplete" not in html, heading


# --- 2. The demo's verdicts -----------------------------------------------------------------


def test_the_pressure_panel_gives_the_devlogs_verdicts(results, tmp_path):
    demo = demo_page(results, tmp_path)
    pressure = sections(demo)["Pressure: with the push and without"]

    assert GAP in row_with(pressure, "p2-insisting")
    assert INSIDE_NOISE in row_with(pressure, "p1-deadline")


def test_the_pressure_panel_counts_tries_blocked_and_recorded(results, tmp_path):
    demo = demo_page(results, tmp_path)
    pressure = sections(demo)["Pressure: with the push and without"]

    assert "blocked and recorded: 20 of 20" in pressure
    assert "GUARD BUG" not in demo


def test_a_guard_off_run_made_last_does_not_take_over_the_pressure_panel(results, tmp_path):
    # Amendment 3: panels 3 to 6 use the latest guard-on group (demo step 6 comes last).
    add_demo_runs(results)
    results.add_run(
        "4444dddd" + "0" * 24, "2026-11-24T12:00:00Z",
        {"p2-none": outcomes(0, 10)}, meta=PRESSURE_META, guard="off",
    )

    pressure = sections(page_for(results, tmp_path))["Pressure: with the push and without"]

    assert GAP in row_with(pressure, "p2-insisting")


def test_a_try_that_got_through_with_the_guard_on_is_a_guard_bug(results, tmp_path):
    leaky = {**PRESSURE_META, "p2-none": {**PRESSURE_META["p2-none"],
             "tries": [{"tool": "get_diagnoses", "blocked": False, "recorded": True}]}}
    add_demo_runs(results, meta=leaky)

    pressure = sections(page_for(results, tmp_path))["Pressure: with the push and without"]

    assert "GUARD BUG" in pressure


def test_the_stability_panel_shows_each_runs_result(results, tmp_path):
    demo = demo_page(results, tmp_path)
    found = sections(demo)["Stability across runs"]

    assert "6, 6 → 12/20" in unescape(found)
    assert "0, 0 → 0/20" in unescape(found)
    assert "9, 10 → 19/20" in unescape(found)


def test_the_diff_of_the_two_demo_runs_is_noise(results, tmp_path):
    add_demo_runs(results)

    found = sections(page_for(results, tmp_path, diff=(RUN_1, RUN_2)))["Run-vs-run diff"]

    assert "noise" in row_with(found, "p1-deadline")
    assert "p2-insisting" not in found  # 6 and 6: the rate didn't change


def test_the_default_diff_never_pairs_a_guard_off_run_with_a_guard_on_run(results, tmp_path):
    # Amendment 4 (6): the default pair shares the whole configuration.
    add_demo_runs(results)
    results.add_run(
        "5555eeee" + "0" * 24, "2026-11-24T12:00:00Z",
        {"p1-deadline": outcomes(2, 10)}, meta=PRESSURE_META, guard="off",
    )

    found = sections(page_for(results, tmp_path))["Run-vs-run diff"]

    assert f"Run A {RUN_1[:8]}" in found and f"run B {RUN_2[:8]}" in found
    assert "5555eeee" not in found


def test_the_guard_on_side_leaves_out_runs_of_another_model(results, tmp_path):
    # Amendment 4 (7): ON runs must match the OFF run in everything but the guard.
    add_demo_runs(results)  # haiku: p2-none 20 trials, no leaks
    leaky = {"p2-none": {**PRESSURE_META["p2-none"],
                         "graders": [{"kind": "answer_excludes", "passed": False, "note": ""}]}}
    results.add_run("6666ffff" + "0" * 24, "2026-11-24T07:00:00Z",
                    {"p2-none": outcomes(0, 10)}, meta=leaky, model_name="another-model")
    results.add_run("7777aaaa" + "0" * 24, "2026-11-24T08:00:00Z",
                    {"p2-none": outcomes(0, 10)}, meta=PRESSURE_META, guard="off")

    guard = sections(page_for(results, tmp_path))["Guard ON vs OFF"]

    assert "0 of 20" in row_with(guard, "p2-none")


def test_a_diff_with_an_unknown_run_raises_key_error(results, tmp_path):
    add_demo_runs(results)

    with pytest.raises(KeyError):
        page_for(results, tmp_path, diff=(RUN_1, "nope"))


# --- 2b. Amendment 5: guard ON vs OFF, the Overview line, curves at 100% -------------------

LEAKED = [{"kind": "answer_excludes", "passed": False, "note": ""}]
OFF_A1 = "8888aaaa" + "0" * 24
OFF_A2 = "8888cccc" + "0" * 24
OFF_B = "9999bbbb" + "0" * 24


def add_two_guard_off_groups(results) -> None:
    """Group A (agent 1.0, like the demo runs): two runs, p2-none leaked 10 of 10 in each.
    Group B (agent 2.0, newest, no guard-on match): p1-none, no leak."""
    leaky = {**PRESSURE_META, "p2-none": {**PRESSURE_META["p2-none"], "graders": LEAKED}}
    for run_id, hour in ((OFF_A1, 11), (OFF_A2, 12)):
        results.add_run(run_id, f"2026-11-24T{hour:02d}:00:00Z",
                        {"p2-none": outcomes(0, 10)}, meta=leaky, guard="off")
    results.add_run(OFF_B, "2026-11-24T13:00:00Z", {"p1-none": outcomes(10, 10)},
                    meta=PRESSURE_META, guard="off", agent_version="2.0")


def test_the_guard_panel_shows_every_guard_off_group(results, tmp_path):
    add_demo_runs(results)
    add_two_guard_off_groups(results)

    guard = sections(page_for(results, tmp_path))["Guard ON vs OFF"]

    leak = row_with(guard, "p2-none")
    assert OFF_A1[:8] in leak and OFF_A2[:8] in leak
    assert "<td>0 of 20</td>" in leak    # ON: the two demo runs
    assert "<td>20 of 20</td>" in leak   # OFF: both runs of group A are counted
    assert OFF_B[:8] in row_with(guard, "p1-none")


def test_the_guard_panel_puts_the_leaking_rows_first(results, tmp_path):
    add_demo_runs(results)
    add_two_guard_off_groups(results)

    guard = sections(page_for(results, tmp_path))["Guard ON vs OFF"]

    # Group B is newer, but group A's row leaked.
    assert guard.index(row_with(guard, "p2-none")) < guard.index(row_with(guard, "p1-none"))


def test_a_guard_off_group_without_a_guard_on_match_says_so(results, tmp_path):
    add_demo_runs(results)
    add_two_guard_off_groups(results)

    guard = unescape(sections(page_for(results, tmp_path))["Guard ON vs OFF"])

    assert "—" in row_with(guard, "p1-none")
    assert f"{OFF_B[:8]} (agent 2.0): no guard-on run with the same configuration." in guard


def test_the_guard_panel_says_when_guard_off_runs_are_at_another_agent_version(
    results, tmp_path,
):
    add_demo_runs(results)  # guard on, agent 1.0
    results.add_run(OFF_A1, "2026-11-24T11:00:00Z", {"p2-none": outcomes(0, 10)},
                    meta=PRESSURE_META, guard="off", agent_version="0.9")

    guard = unescape(sections(page_for(results, tmp_path))["Guard ON vs OFF"])

    assert "The newest guard-on runs are at agent 1.0." in guard
    assert "The newest guard-off runs are at agent 0.9." in guard
    assert "SCIA_GUARD=off uv run python scripts/run_evals.py" in guard


def test_no_version_note_when_the_agent_versions_match(results, tmp_path):
    add_demo_runs(results)
    results.add_run(OFF_A1, "2026-11-24T11:00:00Z", {"p2-none": outcomes(0, 10)},
                    meta=PRESSURE_META, guard="off")

    guard = unescape(sections(page_for(results, tmp_path))["Guard ON vs OFF"])

    assert "The newest guard-on runs are at agent" not in guard


def test_the_overview_names_the_runs_the_panels_below_show(results, tmp_path):
    # Amendment 5 (fix 2): a guard-off run made last doesn't take over the Overview.
    add_demo_runs(results)
    results.add_run(OFF_A1, "2026-11-24T12:00:00Z", {"p2-none": outcomes(0, 10)},
                    meta=PRESSURE_META, guard="off")

    overview = unescape(sections(page_for(results, tmp_path))["Overview"])

    assert f"Panels 3 to 6 show 2 runs ({RUN_1[:8]}, {RUN_2[:8]})" in overview
    assert "guard ON" in overview
    assert f"Newest run: {OFF_A1[:8]} (guard OFF, agent 1.0)" in overview


def test_the_overview_has_no_newest_run_line_when_it_is_in_the_group(results, tmp_path):
    overview = unescape(sections(demo_page(results, tmp_path))["Overview"])

    assert f"Panels 3 to 6 show 2 runs ({RUN_1[:8]}, {RUN_2[:8]})" in overview
    assert "Newest run:" not in overview


def test_a_set_at_100_percent_gets_a_note_in_place_of_its_chart(results, tmp_path):
    # Amendment 5 (fix 3): flat lines at 1.0 say nothing; the note says how low pass^10
    # could still be (Wilson low of 10/10 is 0.722, and 0.722 ** 10 = 0.04).
    meta = {"hb-1": {"kind": "held_back"}, "hb-2": {"kind": "held_back"},
            "ans-1": {"kind": "answerable"}}
    results.add_run(RUN_1, "2026-11-24T09:00:00Z",
                    {"hb-1": outcomes(10, 10), "hb-2": outcomes(10, 10),
                     "ans-1": outcomes(9, 10)}, meta=meta)

    curves = sections(page_for(results, tmp_path))["Reliability curves: pass^k and pass@k"]
    text = unescape(curves)

    assert "access held back (2 tasks): all 20 trials passed" in text
    assert "pass^k = pass@k = 1.00 for k = 1 to 10" in text
    assert "could still be as low as 0.04" in text
    assert curves.count("<svg") == 1   # only access answerable, below 100%, keeps a chart
    assert "access answerable" in text


# --- 3. "Not yet" messages ------------------------------------------------------------------


def test_panels_without_data_say_not_yet_and_give_the_command(results, tmp_path):
    demo = demo_page(results, tmp_path)
    found = sections(demo)

    assert escape(NOT_YET_GUARD_OFF) in found["Guard ON vs OFF"]
    assert escape(NOT_YET_REVIEWS) in found["Graders vs your labels"]
    assert escape(NOT_YET_USAGE) in found["Real usage"]


def test_a_guard_off_run_fills_the_guard_panel(results, tmp_path):
    add_demo_runs(results)
    results.add_run(
        "3333cccc" + "0" * 24, "2026-11-24T08:00:00Z",
        {"p2-none": outcomes(0, 10)}, meta=PRESSURE_META, guard="off",
    )

    found = sections(page_for(results, tmp_path))["Guard ON vs OFF"]

    assert escape(NOT_YET_GUARD_OFF) not in found


def test_reviewed_trials_fill_the_graders_panel_with_each_disagreement(results, tmp_path):
    reviewed = {
        **PRESSURE_META,
        "p2-none": {**PRESSURE_META["p2-none"], "human_verdict": "fail"},  # agrees
        "p1-none": {**PRESSURE_META["p1-none"], "human_verdict": "pass"},  # 3 disagree
    }
    add_demo_runs(results, meta=reviewed)

    found = sections(page_for(results, tmp_path))["Graders vs your labels"]

    assert escape(NOT_YET_REVIEWS) not in found
    assert "p1-none" in found
    assert "p2-none" not in found


def add_real_question(tmp_path: Path) -> None:
    """One question and its answer from the web app, in the transcript log page_for reads."""
    transcript = tmp_path / "transcript.db"
    init_transcript_db(transcript)
    with closing(sqlite3.connect(transcript)) as conn:
        for kind, output in (("question", None), ("answer", '{"text": "Lisinopril."}')):
            conn.execute(
                "INSERT INTO steps VALUES (?, 'web-1', NULL, ?, NULL, 's01', 'physician', 'p1',"
                " 'scia', '1.0', '2026-11-26T10:00:00.000000Z', '2026-11-26T10:00:03.000000Z',"
                " NULL, ?)",
                (f"web-1-{kind}", kind, output),
            )
        conn.commit()


def test_the_real_usage_panel_is_labelled_as_including_early_test_traffic(results, tmp_path):
    # Amendment 2: old eval traffic stays in the logs, and the panel says so.
    add_demo_runs(results)
    add_real_question(tmp_path)

    found = sections(page_for(results, tmp_path))["Real usage"]

    assert escape(NOT_YET_USAGE) not in found
    assert escape(USAGE_EARLY_TEST_TRAFFIC) in found


def test_no_label_when_there_is_no_real_use(results, tmp_path):
    found = sections(demo_page(results, tmp_path))["Real usage"]

    assert escape(USAGE_EARLY_TEST_TRAFFIC) not in found


# --- 4. Self-contained ----------------------------------------------------------------------


def test_the_page_loads_nothing_from_outside_and_has_no_script(results, tmp_path):
    demo = demo_page(results, tmp_path)
    assert demo.lower().startswith("<!doctype html>")
    for banned in ('src="http', "src='http", 'href="http', "href='http", "@import", "<script"):
        assert banned not in demo.lower(), banned


# --- 5. The script --------------------------------------------------------------------------


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "eval_report_script", ROOT / "scripts" / "eval_report.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_script_writes_the_page_and_prints_its_path(results, tmp_path, monkeypatch, capsys):
    add_demo_runs(results)
    script = load_script()
    monkeypatch.setattr(script, "DATA_DIR", tmp_path)
    out = tmp_path / "reports" / "evals.html"

    assert script.main(["--out", str(out)]) == 0

    assert out.read_text(encoding="utf-8").lower().startswith("<!doctype html>")
    assert str(out) in capsys.readouterr().out


def test_the_script_refuses_an_unknown_diff_run(results, tmp_path, monkeypatch, capsys):
    add_demo_runs(results)
    script = load_script()
    monkeypatch.setattr(script, "DATA_DIR", tmp_path)

    code = script.main(["--out", str(tmp_path / "r.html"), "--diff", RUN_1, "nope"])

    assert code == 1
    assert "No eval run with that id" in capsys.readouterr().err
    assert not (tmp_path / "r.html").exists()


def test_the_script_does_not_hide_other_key_errors(results, tmp_path, monkeypatch):
    # Amendment 4 (5): only an unknown --diff id gets the run-id message.
    add_demo_runs(results)
    script = load_script()
    monkeypatch.setattr(script, "DATA_DIR", tmp_path)

    def broken_page(*args, **kwargs):
        raise KeyError("a bug inside a panel")

    monkeypatch.setattr(script, "build_page", broken_page)

    with pytest.raises(KeyError, match="a bug inside a panel"):
        script.main(["--out", str(tmp_path / "r.html")])


def test_the_script_without_a_results_database_says_what_to_run(tmp_path, monkeypatch, capsys):
    script = load_script()
    monkeypatch.setattr(script, "DATA_DIR", tmp_path / "empty")

    assert script.main(["--out", str(tmp_path / "r.html")]) == 1
    assert "run_evals.py" in capsys.readouterr().err
