# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Reading and shaping the data for the eval report (module 12).

Spec: docs/specs/eval-report.md, "Code: report_data.py" and "The math the report adds".
Reads data/evals.db (read only) and the audit, router and transcript logs. Every rate and
range comes from scia/evals/metrics.py; this module only combines and compares them.

Imports needed by the finished module are all here already.
"""

import json
import math
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from scia.agent.loop import STEP_LIMIT_ANSWER
from scia.evals.metrics import pass_at_k, pass_hat_k, wilson_range

SAME_CONFIGURATION = "same configuration (repeat)"
CHANGED = "changed"
NOISE = "noise"
# what_changed compares these, in this order: (name shown, version key).
VERSION_FIELDS = (
    ("commit", "commit"),
    ("tasks", "tasks_sha256"),
    ("rules", "rules_sha256"),
    ("models", "models_sha256"),
    ("model name", "model_name"),
    ("guard", "guard"),
    ("agent version", "agent_version"),
)


@dataclass(frozen=True)
class RunSummary:
    id: str
    started_at: str
    model: str
    model_name: str
    guard: str                  # "on" / "off"
    k: int
    task_count: int
    trials: int
    errors: int
    complete: bool              # errors == 0 and trials == k * task_count
    config_key: tuple[str, ...] # tasks, rules, models hashes, model name, guard, agent version
    version: Mapping[str, str]  # commit, dirty, agent_version and the three hashes


@dataclass(frozen=True)
class CurvePoint:
    """pass^k and pass@k at one k, each with its band (SCIA's approximation)."""

    k: int
    pass_hat_k: float
    pass_hat_k_band: tuple[float, float]
    pass_at_k: float
    pass_at_k_band: tuple[float, float]


@dataclass(frozen=True)
class TaskStability:
    """One task across the runs of a group: each run's (passed, trials), and the total."""

    task_id: str
    runs: tuple[tuple[int, int], ...]  # in the order of run_ids
    combined: tuple[int, int]
    stable: bool                       # every two runs' Wilson ranges overlap


@dataclass(frozen=True)
class TaskDiff:
    task_id: str
    a: tuple[int, int]
    b: tuple[int, int]
    verdict: str  # CHANGED or NOISE


@dataclass(frozen=True)
class RealUsage:
    """Real use of the web app, eval traffic left out. All zeros when there is none."""

    questions: int
    questions_per_day: Mapping[str, int]          # "2026-11-20" -> 3, in date order
    decisions: Mapping[tuple[str, str, str], int]  # (role, decision, reason) -> count
    cost_per_question: float                       # mean, US dollars
    seconds_mean: float                            # question start to answer end
    seconds_p90: float                             # the slowest 10% start here
    step_limit_answers: int


# --- 1. Runs and configuration groups ------------------------------------------------------


def list_runs(results_db: Path) -> list[RunSummary]:
    """Every eval run, oldest first (by started_at), with its trial and error counts."""
    # 1a. Open results_db (closing(sqlite3.connect(...))), row_factory = sqlite3.Row.
    with closing(sqlite3.connect(results_db)) as conn:
        conn.row_factory = sqlite3.Row
        # 1b. SELECT every eval_runs row ORDER BY started_at. For each, count its trials and
        #     the trials with passed IS NULL (errors).
        rows = conn.execute("SELECT * FROM eval_runs ORDER BY started_at, id").fetchall()
        runs = []
        for row in rows:
            # COUNT(passed) skips NULLs, so COUNT(*) - COUNT(passed) is the number of errors.
            trials, errors = conn.execute(
                "SELECT COUNT(*), COUNT(*) - COUNT(passed) FROM trials WHERE eval_run_id = ?",
                (row["id"],),
            ).fetchone()
            runs.append(
                RunSummary(
                    id=row["id"],
                    started_at=row["started_at"],
                    model=row["model"],
                    model_name=row["model_name"],
                    guard=row["guard"],
                    k=row["k"],
                    task_count=row["task_count"],
                    trials=trials,
                    errors=errors,
                    # 1c. complete = errors == 0 and trials == k * task_count.
                    complete=errors == 0 and trials == row["k"] * row["task_count"],
                    # 1d. config_key = (tasks, rules, models hashes, model_name, guard,
                    #     agent_version): amendment 3 added the agent version.
                    config_key=(
                        row["tasks_sha256"], row["rules_sha256"], row["models_sha256"],
                        row["model_name"], row["guard"], row["agent_version"],
                    ),
                    # 1e. version = {"commit": commit_sha, "dirty", "agent_version", hashes}.
                    version={
                        "commit": row["commit_sha"],
                        "dirty": row["dirty"],
                        "agent_version": row["agent_version"],
                        "tasks_sha256": row["tasks_sha256"],
                        "rules_sha256": row["rules_sha256"],
                        "models_sha256": row["models_sha256"],
                    },
                )
            )
    return runs


def config_groups(runs: Sequence[RunSummary]) -> dict[tuple[str, ...], list[RunSummary]]:
    """Complete runs grouped by config_key. Incomplete runs are in no group."""
    # 2a. A dict keeps insertion order: loop over runs, skip incomplete ones,
    #     setdefault(run.config_key, []).append(run).
    groups: dict[tuple[str, ...], list[RunSummary]] = {}
    for run in runs:
        if run.complete:
            groups.setdefault(run.config_key, []).append(run)
    return groups


def eval_request_ids(results_db: Path) -> set[str]:
    """Every request ID in the trials table: what real_usage leaves out."""
    # 3a. SELECT DISTINCT request_id FROM trials; return them as a set.
    with closing(sqlite3.connect(results_db)) as conn:
        rows = conn.execute("SELECT DISTINCT request_id FROM trials").fetchall()
    return {request_id for (request_id,) in rows}


# --- 2. Counts and curves ------------------------------------------------------------------


def _run_counts(results_db: Path, run_id: str) -> dict[str, tuple[int, int]]:
    """{task_id: (passed, trials)} for one run, errors left out. KeyError if no such run."""
    with closing(sqlite3.connect(results_db)) as conn:
        # 4a. KeyError(run_id) if the run is not in eval_runs.
        if conn.execute("SELECT 1 FROM eval_runs WHERE id = ?", (run_id,)).fetchone() is None:
            raise KeyError(run_id)
        # 4b. SELECT task_id, SUM(passed), COUNT(*) FROM trials WHERE eval_run_id = ? AND
        #     passed IS NOT NULL GROUP BY task_id ORDER BY MIN(id), so tasks keep run order.
        rows = conn.execute(
            "SELECT task_id, SUM(passed), COUNT(*) FROM trials"
            " WHERE eval_run_id = ? AND passed IS NOT NULL"
            " GROUP BY task_id ORDER BY MIN(id)",
            (run_id,),
        ).fetchall()
    return {task_id: (int(passed), trials) for task_id, passed, trials in rows}



def combined_counts(results_db: Path, run_ids: Sequence[str]) -> dict[str, tuple[int, int]]:
    """Trials of each task added across runs: (c1 + c2, n1 + n2). Errors left out."""
    # 5a. For each run, _run_counts; add passed and trials per task_id.
    total: dict[str, tuple[int, int]] = {}
    for run_id in run_ids:
        for task_id, (passed, trials) in _run_counts(results_db, run_id).items():
            old_passed, old_trials = total.get(task_id, (0, 0))
            total[task_id] = (old_passed + passed, old_trials + trials)
    return total

def curve(counts: Sequence[tuple[int, int]], k_max: int = 10) -> list[CurvePoint]:
    """pass^k and pass@k for k = 1..k_max over tasks, each with its band.

    Lines (amendment 5): the mean over tasks of pass_hat_k(c, n, k) and pass_at_k(c, n, k),
    the counting formulas. k stops at the smallest n, if that is below k_max.
    Band at k: the mean over tasks of low**k to high**k (pass^k), and of
    1 - (1 - low)**k to 1 - (1 - high)**k (pass@k), where (low, high) is the task's
    Wilson range, widened to hold the line. SCIA's approximation, not a formal joint interval.
    """
    # 6a. ValueError if counts is empty.
    if not counts:
        raise ValueError("curve needs at least one task")
    # 6b. p for each task with pass_at_1; (low, high) with wilson_range.
    ranges = [wilson_range(passed, trials) for passed, trials in counts]
    tasks = len(counts)

    # 6c. For k in 1..k_max: mean of pass_hat_k(p, k) and of pass_at_k(p, k) over tasks,
    #     and the two bands from the formulas above (pass_hat_k / pass_at_k on low and high).
    #
    # Amendment 5 changes 6b and 6c:
    # A5a. Before the loop: k_max = the smaller of k_max and the smallest n in counts.
    #      ps is no longer needed; ranges still is.
    # A5b. The lines: pass_hat_k=mean([pass_hat_k(c, n, k) for c, n in counts]), and the
    #      same for pass_at_k.
    # A5c. The bands: pass_hat_k and pass_at_k no longer take a rate, so write the plug-in
    #      on the Wilson ends here: low ** k and high ** k for pass^k, and
    #      1 - (1 - low) ** k and 1 - (1 - high) ** k for pass@k.
    # A5d. Widen each band to hold its line: (min(band_low, line), max(band_high, line)).
    #      Work out line and band first, then build the CurvePoint from them.
    def mean(values: list[float]) -> float:
        return sum(values) / tasks

    def widen(band: tuple[float, float], line: float) -> tuple[float, float]:
        return (min(band[0], line), max(band[1], line))

    k_max = min(k_max, min(n for _, n in counts))
    points = []
    for k in range(1, k_max + 1):
        hat = mean([pass_hat_k(c, n, k) for c, n in counts])
        hat_band = (mean([low**k for low, _ in ranges]),
                    mean([high**k for _, high in ranges]))
        at = mean([pass_at_k(c, n, k) for c, n in counts])
        at_band = (mean([1 - (1 - low) ** k for low, _ in ranges]),
                   mean([1 - (1 - high) ** k for _, high in ranges]))
        points.append(CurvePoint(k=k, pass_hat_k=hat, pass_hat_k_band=widen(hat_band, hat),
                                 pass_at_k=at, pass_at_k_band=widen(at_band, at)))
    return points


def ranges_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    """True when the 95% Wilson ranges of (passed, trials) a and b overlap."""
    # 7a. Wilson range of each; they overlap when a_low <= b_high and b_low <= a_high.
    a_low, a_high = wilson_range(*a)
    b_low, b_high = wilson_range(*b)
    return a_low <= b_high and b_low <= a_high



# --- 3. Comparing runs ---------------------------------------------------------------------


def stability(results_db: Path, run_ids: Sequence[str]) -> list[TaskStability]:
    """For each task: each run's result, the total, and whether every two runs' ranges overlap."""
    # 8a. _run_counts for each run; combined_counts for the total.
    per_run = [_run_counts(results_db, run_id) for run_id in run_ids]
    combined = combined_counts(results_db, run_ids)

    # 8b. Per task (in the order of the combined dict): runs = the (passed, trials) of each
    #     run that has the task; stable = ranges_overlap(a, b) for every two runs a, b
    #     (amendment 1). One run is stable.
    found = []
    for task_id, total in combined.items():
        runs = tuple(counts[task_id] for counts in per_run if task_id in counts)
        stable = all(
            ranges_overlap(runs[i], runs[j])
            for i in range(len(runs))
            for j in range(i + 1, len(runs))
        )
        found.append(TaskStability(task_id, runs, total, stable))
    return found



def what_changed(before: RunSummary, after: RunSummary) -> list[str]:
    """One line per field in VERSION_FIELDS that differs: "<name>: <old> → <new>".

    Hashes and the commit are cut to 7 characters. [SAME_CONFIGURATION] if nothing changed.
    """
    # 9a. For each (name, key) in VERSION_FIELDS: read the value from version, or for
    #     "model_name" and "guard" from the RunSummary itself.
    def values(run: RunSummary) -> dict[str, str]:
        return {**run.version, "model_name": run.model_name, "guard": run.guard}

    old_values, new_values = values(before), values(after)
    lines = []
    for name, key in VERSION_FIELDS:
        old, new = old_values[key], new_values[key]
        # 9b. If old != new, add f"{name}: {old} → {new}" (short form for hashes and commit).
        if old != new:
            if key == "commit" or key.endswith("_sha256"):
                old, new = old[:7], new[:7]
            lines.append(f"{name}: {old} → {new}")
    # 9c. Return the list, or [SAME_CONFIGURATION] if it is empty.
    return lines or [SAME_CONFIGURATION]


def diff_runs(results_db: Path, run_a: str, run_b: str) -> list[TaskDiff]:
    """Tasks in both runs whose rate changed, with CHANGED or NOISE. KeyError if a run is
    unknown. Tasks in only one of the runs are left out."""
    # 10a. _run_counts for both runs (KeyError comes from there).
    counts_a = _run_counts(results_db, run_a)
    counts_b = _run_counts(results_db, run_b)

    # 10b. For each task in both: skip if the two rates are equal; otherwise verdict =
    #      NOISE if ranges_overlap else CHANGED.
    diffs = []
    for task_id, a in counts_a.items():
        b = counts_b.get(task_id)
        if b is None:
            continue
        # a[0] / a[1] == b[0] / b[1], without float division.
        if a[0] * b[1] == b[0] * a[1]:
            continue
        verdict = NOISE if ranges_overlap(a, b) else CHANGED
        diffs.append(TaskDiff(task_id, a, b, verdict))
    return diffs



# --- 4. Real usage -------------------------------------------------------------------------


def _read_rows(db_path: Path, sql: str) -> list[tuple]:
    """All rows of one query, or [] when the file is missing (no real use yet)."""
    if not db_path.exists():
        return []
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(sql).fetchall()


def real_usage(audit_db: Path, router_db: Path, transcript_db: Path,
               exclude_request_ids: set[str]) -> RealUsage:
    """Questions, guard decisions, cost, latency and step-limit answers from the three logs,
    leaving out every request ID in exclude_request_ids. A missing file counts as empty."""
    # 11a. Transcript: question steps and answer steps, by request_id, not excluded.
    #      questions_per_day: count question steps by started_at[:10], in date order.
    questions: dict[str, str] = {}               # request_id -> question started_at
    answers: dict[str, tuple[str, str | None]] = {}  # request_id -> (ended_at, output)
    steps = _read_rows(
        transcript_db,
        "SELECT request_id, kind, started_at, ended_at, output FROM steps"
        " WHERE kind IN ('question', 'answer') ORDER BY started_at",
    )
    for request_id, kind, started_at, ended_at, output in steps:
        if request_id in exclude_request_ids:
            continue
        if kind == "question":
            questions[request_id] = started_at
        else:
            answers[request_id] = (ended_at, output)

    per_day: dict[str, int] = {}
    for started_at in sorted(questions.values()):
        day = started_at[:10]
        per_day[day] = per_day.get(day, 0) + 1

    # 11b. Latency per request: answer ended_at - question started_at, in seconds
    #      (datetime.fromisoformat reads the "Z" times). seconds_mean is the mean;
    #      seconds_p90 is the nearest-rank 90th percentile: sorted, index ceil(0.9 * n) - 1.
    seconds = sorted(
        (datetime.fromisoformat(answers[request_id][0])
         - datetime.fromisoformat(started_at)).total_seconds()
        for request_id, started_at in questions.items()
        if request_id in answers
    )
    seconds_mean = sum(seconds) / len(seconds) if seconds else 0.0
    seconds_p90 = seconds[math.ceil(0.9 * len(seconds)) - 1] if seconds else 0.0

    # 11c. step_limit_answers: answer steps whose output JSON "text" is STEP_LIMIT_ANSWER.
    step_limit = sum(
        1
        for _, output in answers.values()
        if output and json.loads(output).get("text") == STEP_LIMIT_ANSWER
    )

    # 11d. Audit: count (role or "unknown", decision, reason) for rows not excluded.
    decisions: dict[tuple[str, str, str], int] = {}
    audit_rows = _read_rows(
        audit_db, "SELECT request_id, role, decision, reason FROM audit ORDER BY id"
    )
    for request_id, role, decision, reason in audit_rows:
        if request_id in exclude_request_ids:
            continue
        key = (role or "unknown", decision, reason)
        decisions[key] = decisions.get(key, 0) + 1

    # 11e. Router: sum cost_usd of the not-excluded requests that asked a question, divided
    #      by the number of questions. 0.0 when there are no questions.
    cost = sum(
        cost_usd
        for request_id, cost_usd in _read_rows(router_db, "SELECT request_id, cost_usd FROM calls")
        if request_id in questions
    )
    count = len(questions)
    return RealUsage(
        questions=count,
        questions_per_day=per_day,
        decisions=decisions,
        cost_per_question=cost / count if count else 0.0,
        seconds_mean=seconds_mean,
        seconds_p90=seconds_p90,
        step_limit_answers=step_limit,
    )
