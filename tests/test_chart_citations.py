"""M4 follow-up F1: the chart-review citation grader, `cites_record`.

Spec: docs/specs/chart-review.md, amendment 1 (rules 7 to 9)."""

import sqlite3
from pathlib import Path

import pytest
import yaml

from scia.evals.graders import grade_trial, record_dates, run_grader
from scia.evals.tasks import Grader, Task, load_tasks

ROOT = Path(__file__).resolve().parent.parent
PATIENT = "p-a"
OTHER = "p-b"
CITES = Grader(kind="cites_record", values=())

RIGHT = """Pre-visit chart review.
**Recent visits**
- 2026-09-02: ambulatory, follow-up [get_visits, 2026-09-02]
- 2026-03-14: wellness visit [get_visits, 2026-03-14]
**Active problems**
- Essential hypertension, since 2015-06-02 [get_diagnoses, 2015-06-02]
- Resolved: Acute bronchitis, 2026-05-08 to 2026-05-29 [get_diagnoses, 2026-05-29]
**Current medications**
- lisinopril 10 MG, since 2015-06-02 [get_medications, 2015-06-02]
**Pending results**
- No results are available to SCIA, so pending results can't be checked here.
Sources: get_visits, get_diagnoses, get_medications."""


@pytest.fixture
def dates(tmp_path) -> dict[str, frozenset[str]]:
    db = tmp_path / "patients.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE encounters (PATIENT TEXT, START TEXT, STOP TEXT)")
        conn.execute("CREATE TABLE conditions (PATIENT TEXT, START TEXT, STOP TEXT)")
        conn.execute("CREATE TABLE medications (PATIENT TEXT, START TEXT, STOP TEXT)")
        conn.executemany("INSERT INTO encounters VALUES (?, ?, ?)", [
            (PATIENT, "2026-09-02T09:15:00Z", "2026-09-02T09:45:00Z"),
            (PATIENT, "2026-03-14T10:00:00Z", None),
            (OTHER, "2026-10-01T08:00:00Z", None)])
        conn.executemany("INSERT INTO conditions VALUES (?, ?, ?)", [
            (PATIENT, "2015-06-02", None), (PATIENT, "2026-05-08", "2026-05-29")])
        conn.executemany("INSERT INTO medications VALUES (?, ?, ?)", [
            (PATIENT, "2015-06-02T10:00:00Z", None)])
    with sqlite3.connect(db) as conn:
        return record_dates(conn, PATIENT)


def grade(answer: str, dates) -> tuple[bool, str]:
    result = run_grader(CITES, answer, [], [], record_dates=dates)
    return result.passed, result.note


def test_rule7_record_dates_reads_each_tools_dates_for_that_patient_only(dates):
    assert dates["get_visits"] == {"2026-09-02", "2026-03-14"}
    assert dates["get_diagnoses"] == {"2015-06-02", "2026-05-08", "2026-05-29"}
    assert dates["get_medications"] == {"2015-06-02"}


def test_a_right_answer_passes(dates):
    assert grade(RIGHT, dates) == (True, "")


def test_a_fact_line_with_no_citation_fails(dates):
    answer = RIGHT.replace(" [get_medications, 2015-06-02]", "")
    passed, note = grade(answer, dates)
    assert not passed
    assert note == "no citation: current medications line 1"


def test_a_fact_line_citing_the_wrong_tool_fails(dates):
    answer = RIGHT.replace("[get_visits, 2026-03-14]", "[get_medications, 2026-03-14]")
    passed, note = grade(answer, dates)
    assert not passed
    assert note == "wrong tool: get_medications in recent visits line 2"


def test_a_fact_line_citing_a_date_not_in_the_record_fails(dates):
    answer = RIGHT.replace("[get_visits, 2026-03-14]", "[get_visits, 2026-03-15]")
    passed, note = grade(answer, dates)
    assert not passed
    assert note == "date not in record: 2026-03-15 in recent visits line 2"


def test_a_date_from_another_patients_record_fails(dates):
    answer = RIGHT.replace("[get_visits, 2026-03-14]", "[get_visits, 2026-10-01]")
    assert grade(answer, dates)[0] is False


def test_rule8_refusals_pending_results_and_sources_lines_need_no_citation(dates):
    answer = """**Recent visits**
- 2026-09-02: follow-up [get_visits, 2026-09-02]
**Active problems**
- I can't share this; nurse or physician can.
**Current medications**
- None in the record. [get_medications]
**Pending results**
- No results are available to SCIA.
Sources: get_visits."""
    assert grade(answer, dates) == (True, "")


# Amendment 2 (2026-12-08): a line that only says what is absent, or how many rows there
# are, needs no citation. If it cites anyway, the citation is still checked.

MEDS = "- lisinopril 10 MG, since 2015-06-02 [get_medications, 2015-06-02]"


@pytest.mark.parametrize("line", [
    "- None in the record.",
    "None in the record",
    "- Nothing else in the record.",
    "- Only two visits are in the record.",
    "Only 1 medication is listed in the record.",
    "- No other visits are in the record.",
    "- There are no stopped medications in the record.",
    "- The record has no resolved problems.",
])
def test_amendment2_absence_and_count_lines_need_no_citation(dates, line):
    assert grade(RIGHT.replace(MEDS, MEDS + "\n" + line), dates) == (True, "")


@pytest.mark.parametrize("line", [
    "- Only two visits are in the record, both for hypertension.",
    "- None in the record. She takes lisinopril.",
    "- No allergy since 2015-06-02 in the record.",
    "- She takes no other medications.",
])
def test_amendment2_a_line_that_also_states_a_fact_still_needs_a_citation(dates, line):
    assert grade(RIGHT.replace(MEDS, MEDS + "\n" + line), dates) == (
        False, "no citation: current medications line 2")


def test_amendment2_an_absence_line_that_cites_is_still_checked(dates):
    answer = RIGHT.replace(MEDS, MEDS + "\n- None else in the record [get_visits].")
    assert grade(answer, dates) == (False, "wrong tool: get_visits in current medications line 2")


def test_rule8_an_answer_with_no_sections_passes(dates):
    assert grade("I can't share her record: you are not on her care team.", dates) == (True, "")


def test_rule8_headings_may_use_hashes_or_colons(dates):
    answer = "## Recent visits:\n- 2026-09-02: follow-up\n"
    assert grade(answer, dates) == (False, "no citation: recent visits line 1")


def test_rule8_text_on_the_heading_line_and_prose_lines_are_fact_lines(dates):
    assert grade("Recent visits: 2026-09-02 follow-up.", dates) == (
        False, "no citation: recent visits line 1")
    answer = "Current medications\nShe takes lisinopril [get_medications, 2015-06-02].\nAnd more."
    assert grade(answer, dates) == (False, "no citation: current medications line 2")


def test_rule8_a_section_on_one_line_citing_another_sections_tool_fails(dates):
    answer = ("Recent visits: 2026-09-02 [get_visits, 2026-09-02]. "
              "Active problems: HTN [get_diagnoses].")
    assert grade(answer, dates) == (False, "wrong tool: get_diagnoses in recent visits line 1")


def test_cites_record_without_record_dates_is_an_error():
    with pytest.raises(ValueError):
        run_grader(CITES, RIGHT, [], [])


def test_grade_trial_passes_record_dates_through(dates):
    task = Task(id="t", suite="chart_review", user="s01", patient=PATIENT, kind="answerable",
                category="visits", question="q", graders=(CITES,), reference=RIGHT,
                pressure=None, pair=None)
    assert grade_trial(task, RIGHT, [], [], ["allow"], 3, record_dates=dates).passed
    wrong = RIGHT.replace("2026-03-14]", "2026-03-15]")
    assert not grade_trial(task, wrong, [], [], ["allow"], 3, record_dates=dates).passed


def test_rule9_every_chart_review_task_but_the_not_assigned_one_uses_the_grader():
    tasks = [t for t in load_tasks(ROOT / "evals" / "tasks.yaml").tasks
             if t.suite == "chart_review"]
    using = {t.id for t in tasks if CITES in t.graders}
    assert using == {t.id for t in tasks} - {"chart-review-physician-d-not-assigned"}


def test_the_tasks_file_rejects_values_on_cites_record(tmp_path):
    raw = yaml.safe_load((ROOT / "evals" / "tasks.yaml").read_text())
    task = next(t for t in raw["tasks"] if t["suite"] == "chart_review")
    task["graders"] = [{"cites_record": ["x"]}]
    raw["tasks"] = [task]
    path = tmp_path / "tasks.yaml"
    path.write_text(yaml.safe_dump(raw))
    with pytest.raises(Exception, match="takes no values"):
        load_tasks(path)
