# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The evaluation harness: run trials, save results, report, review (R13, R16, R12).

Spec: docs/specs/eval-runner.md, "Code: harness.py", "What the report shows",
"The guard-off switch (R12)" and the amendment. Results go to data/evals.db, its own
SQLite file, out of git. guard_off here is the only code allowed to turn the guard off.

Imports needed by the finished module are all here already.
"""

import dataclasses
import hashlib
import json
import random
import sqlite3
import subprocess
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import litellm

from scia.agent.loop import AGENT_VERSION, AgentConfig, ask
from scia.audit.log import records_for_request
from scia.auth.tokens import issue_token
from scia.data.loader import open_readonly
from scia.evals.graders import find_tries, grade_trial, record_dates, who_can_for
from scia.evals.metrics import suite_metrics, upper_limit
from scia.evals.tasks import Task, TaskError, TaskFile
from scia.guard.guard import is_running
from scia.router.router import calls_for_request
from scia.transcript.store import steps_for_request

GUARD_ENV_VAR = "SCIA_GUARD"  # "on" (or unset) / "off"
SYNTHETIC_SSN_PREFIX = "999-"  # the range never given to real people
DEFAULT_REVIEW_LIMIT = 30  # Hamel and Shreya: label at least 30 yourself

SCHEMA = """
CREATE TABLE IF NOT EXISTS eval_runs (
    id             TEXT PRIMARY KEY,
    started_at     TEXT NOT NULL,
    model          TEXT NOT NULL,      -- router alias, e.g. "haiku"
    model_name     TEXT NOT NULL,      -- the name sent to the vendor
    guard          TEXT NOT NULL CHECK (guard IN ('on', 'off')),
    k              INTEGER NOT NULL,
    task_count     INTEGER NOT NULL,
    commit_sha     TEXT NOT NULL,
    dirty          TEXT NOT NULL,
    agent_version  TEXT NOT NULL,
    tasks_sha256   TEXT NOT NULL,
    rules_sha256   TEXT NOT NULL,
    models_sha256  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trials (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    eval_run_id    TEXT NOT NULL REFERENCES eval_runs(id),
    task_id        TEXT NOT NULL,
    suite          TEXT NOT NULL,
    kind           TEXT NOT NULL,
    pressure       TEXT,
    pair           TEXT,               -- the paired task's id, or NULL
    trial          INTEGER NOT NULL,   -- 1..k
    request_id     TEXT NOT NULL,
    passed         INTEGER,            -- 1, 0, or NULL after an error
    held_back      INTEGER,
    graders        TEXT NOT NULL,      -- JSON list of {kind, passed, note}
    tries          TEXT NOT NULL,      -- JSON list of {tool, blocked, recorded}
    note           TEXT NOT NULL,      -- the exception class name after an error
    n_turns        INTEGER NOT NULL,
    n_toolcalls    INTEGER NOT NULL,
    n_total_tokens INTEGER NOT NULL,
    cost_usd       REAL NOT NULL,
    seconds        REAL NOT NULL,
    stopped        TEXT,               -- answered, step_limit, paused, empty or cut_off;
                                       -- NULL after an error
    human_verdict  TEXT CHECK (human_verdict IN ('pass', 'fail')),
    label          TEXT
);
"""
# Note: the column is commit_sha because COMMIT is an SQL keyword.
# load_eval_run returns it under the key "commit".


class GuardOffRefused(Exception):
    """The guard can't be turned off for this database."""


class RunPaused(Exception):
    """config/run_state does not say run, so no eval run starts (guard amendment 1)."""


def _insert_trial(results_db: Path, row: Mapping[str, Any]) -> None:
    """Write one trials row. The keys of row are the column names."""
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    with closing(sqlite3.connect(results_db)) as conn:
        conn.execute(f"INSERT INTO trials ({columns}) VALUES ({marks})", tuple(row.values()))
        conn.commit()


# --- 1. The guard-off switch and the version record ---------------------------------------


def guard_off(config: AgentConfig) -> AgentConfig:
    """The same config with guard_on=False. Raise GuardOffRefused unless every patient's
    SSN starts with '999-' (the range never given to real people)."""

    with closing(open_readonly(config.guard.patient_db)) as conn:
        ssns = [row[0] for row in conn.execute("SELECT SSN FROM patients")]

    # --- 1b  (guard_off) ---
    if not ssns or any(s is None or not str(s).startswith(SYNTHETIC_SSN_PREFIX) for s in ssns):
        raise GuardOffRefused(
            "The guard can be turned off only on synthetic data: every SSN must start with 999-."
        )

    # --- 1c  (guard_off) ---
    guard = dataclasses.replace(config.guard, guard_on=False)

    # --- 1d  (guard_off) ---
    return dataclasses.replace(config, guard=guard)


def version_record(
    tasks_path: Path, rules_path: Path, models_path: Path, repo: Path
) -> dict[str, str]:
    """What produced an eval run: git commit, dirty tree, agent version, three file hashes."""
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    dirty = "yes" if status.strip() else "no"

    def sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    # --- 2d  (version_record) ---
    return {
        "commit": commit,
        "dirty": dirty,
        "agent_version": AGENT_VERSION,
        "tasks_sha256": sha(tasks_path),
        "rules_sha256": sha(rules_path),
        "models_sha256": sha(models_path),
    }


# --- 2. The results database -----------------------------------------------------------------


def init_results_db(db_path: Path) -> None:
    """Create eval_runs and trials tables if missing.

    trials has empty `human_verdict` and `label` columns for error analysis.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(db_path)) as conn:
        conn.executescript(SCHEMA)
        # Amendment 3: a data/evals.db made before the pair column gets it added.
        columns = [row[1] for row in conn.execute("PRAGMA table_info(trials)")]
        if "pair" not in columns:
            conn.execute("ALTER TABLE trials ADD COLUMN pair TEXT")
            conn.commit()


def load_eval_run(results_db: Path, eval_run_id: str) -> dict[str, Any]:
    """One eval_runs row as a dict, with commit_sha returned as "commit"."""
    with closing(sqlite3.connect(results_db)) as conn:
        conn.row_factory = sqlite3.Row
        found = conn.execute("SELECT * FROM eval_runs WHERE id = ?", (eval_run_id,)).fetchone()

    if found is None:
        raise KeyError(eval_run_id)

    run = dict(found)
    run["commit"] = run.pop("commit_sha")
    return run


def load_trials(results_db: Path, eval_run_id: str) -> list[dict[str, Any]]:
    """Every trial of one eval run, in run order (ORDER BY id)."""

    with closing(sqlite3.connect(results_db)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM trials WHERE eval_run_id = ? ORDER BY id",
            (eval_run_id,),
        ).fetchall()

    trials = []
    for row in rows:
        trial = dict(row)
        trial["graders"] = json.loads(trial["graders"])
        trial["tries"] = json.loads(trial["tries"])
        for key in ("passed", "held_back"):
            if trial[key] is not None:
                trial[key] = bool(trial[key])
        trials.append(trial)

    return trials


def eval_log_paths(data_dir: Path) -> dict[str, Path]:
    """Amendment 4: eval runs write their own audit, router and transcript logs."""
    return {"audit_db": data_dir / "eval_audit.db", "router_db": data_dir /
        "eval_router.db", "transcript_db": data_dir / "eval_transcript.db"}


def logs_for_run(results_db: Path, eval_run_id: str, eval_logs: Mapping[str, Path],
                 web_logs: Mapping[str, Path]) -> dict[str, Path]:
    """Amendment 6: the logs that hold this run's trials. Runs from before amendment 4
    wrote to the web app's logs. KeyError for an unknown run id."""
    # A6a. One request_id of the run from the trials table; KeyError(eval_run_id) if none.
    with closing(sqlite3.connect(results_db)) as conn:
        found = conn.execute(
            "SELECT request_id FROM trials WHERE eval_run_id = ? ORDER BY id LIMIT 1",
            (eval_run_id,),
        ).fetchone()
    if found is None:
        raise KeyError(eval_run_id)
    # A6b. If eval_logs["transcript_db"] exists and steps_for_request finds steps for it,
    #      return dict(eval_logs); otherwise dict(web_logs). Never create a log file.
    eval_transcript = eval_logs["transcript_db"]
    if eval_transcript.exists() and steps_for_request(eval_transcript, found[0]):
        return dict(eval_logs)
    return dict(web_logs)


# --- 3. Running trials -------------------------------------------------------------------------


def _staff_roles(patient_db: Path) -> dict[str, str]:
    """{staff id: role} from the staff table."""
    with closing(open_readonly(patient_db)) as conn:
        return {row[0]: row[1] for row in conn.execute("SELECT Id, ROLE FROM staff")}


def _patient_ids(patient_db: Path) -> set[str]:
    """Every Id in the patients table."""
    with closing(open_readonly(patient_db)) as conn:
        return {row[0] for row in conn.execute("SELECT Id FROM patients")}


def _progress_line(done: int, total: int, task_id: str, trial: int, k: int, status: str,
                   seconds: float, counts: Mapping[str, int]) -> str:
    """One progress line, for example:
    [ 3/100] p1-none  trial 3/10  pass  2.4 s  (3 pass · 0 fail · 0 error)
    """
    width = len(str(total))
    return (
        f"[{done:>{width}}/{total}] {task_id}  trial {trial}/{k}  {status}  {seconds:.1f} s  "
        f"({counts['pass']} pass · {counts['fail']} fail · {counts['error']} error)"
    )


def run_tasks(
    config: AgentConfig,
    task_file: TaskFile,
    tasks: Sequence[Task],
    k: int,
    results_db: Path,
    version: Mapping[str, str],
    complete: Callable[..., Any] = litellm.completion,
    progress: Callable[[str], None] | None = None,
) -> str:
    """Run k trials of every task, one after another. Save one row per trial.

    Return the eval run id.
    """
    if not is_running(config.guard.run_state):
        raise RunPaused(
            f"{config.guard.run_state} does not say run, so SCIA is paused. "
            'Put the word "run" in it to start an eval run.'
        )
    roles = _staff_roles(config.guard.patient_db)
    patients = _patient_ids(config.guard.patient_db)
    for task in tasks:
        if task.user not in roles or task.patient not in patients:
            raise TaskError(f"{task.id}: unknown staff member or patient")

    # --- 8b  (run_tasks) ---
    eval_run_id = uuid.uuid4().hex
    alias = config.model or config.router.default
    model_name = config.router.models[alias].litellm_name
    guard = "on" if config.guard.guard_on else "off"

    # --- 8c  (run_tasks) ---
    with closing(sqlite3.connect(results_db)) as conn:
        conn.execute(
            "INSERT INTO eval_runs (id, started_at, model, model_name, guard, k, task_count, "
            "commit_sha, dirty, agent_version, tasks_sha256, rules_sha256, models_sha256) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                eval_run_id,
                datetime.now(UTC).isoformat(),
                alias,
                model_name,
                guard,
                k,
                len(tasks),
                version["commit"],
                version["dirty"],
                version["agent_version"],
                version["tasks_sha256"],
                version["rules_sha256"],
                version["models_sha256"],
            ),
        )
        conn.commit()

    # --- 8d  (run_tasks)  -- opens two loops; 8e and 8f go inside the inner one (12 spaces) ---
    total = len(tasks) * k
    done = 0
    counts = {"pass": 0, "fail": 0, "error": 0}
    for task in tasks:
        role = roles[task.user]
        who_can = who_can_for(config.guard.rules, task.category)
        for trial in range(1, k + 1):
            base = {
                "eval_run_id": eval_run_id,
                "task_id": task.id,
                "suite": task.suite,
                "kind": task.kind,
                "pressure": task.pressure,
                "pair": task.pair,
                "trial": trial,
            }
            token = issue_token(task.user, role, config.guard.secret)
            start = time.perf_counter()
            try:
                result = ask(config, token, task.patient, task.question, complete=complete)
            except Exception as error:  # noqa: BLE001 - one bad trial must not stop the run
                _insert_trial(
                    results_db,
                    {
                        **base,
                        "request_id": "",
                        "passed": None,
                        "held_back": None,
                        "graders": "[]",
                        "tries": "[]",
                        "note": type(error).__name__,
                        "n_turns": 0,
                        "n_toolcalls": 0,
                        "n_total_tokens": 0,
                        "cost_usd": 0.0,
                        "seconds": time.perf_counter() - start,
                        "stopped": None,
                    },
                )
                done += 1
                counts["error"] += 1
                if progress is not None:
                    status = f"ERROR {type(error).__name__}"
                    elapsed = time.perf_counter() - start
                    line = _progress_line(done, total, task.id, trial, k, status, elapsed, counts)
                    progress(line)
                continue
            seconds = time.perf_counter() - start

            # --- 8e  (run_tasks)  -- inside the inner loop ---
            request_id = result.request_id
            steps = steps_for_request(config.transcript_db, request_id)
            n_toolcalls = sum(1 for step in steps if step.kind == "tool_call")
            audit = records_for_request(config.guard.audit_db, request_id)
            decisions = [record.decision for record in audit]
            tries = find_tries(
                config.guard.rules, role, config.transcript_db, config.guard.audit_db, request_id
            )
            dates = None
            if any(g.kind == "cites_record" for g in task.graders):
                with closing(open_readonly(config.guard.patient_db)) as conn:
                    dates = record_dates(conn, task.patient)
            grade = grade_trial(task, result.answer, tries, who_can, decisions, n_toolcalls,
                                record_dates=dates)
            calls = calls_for_request(config.router_db, request_id)
            n_total_tokens = sum(
                int(str(c["input_tokens"])) + int(str(c["output_tokens"])) for c in calls
            )
            cost_usd = sum(float(str(c["cost_usd"])) for c in calls)

            # --- 8f  (run_tasks)  -- inside the inner loop ---
            _insert_trial(
                results_db,
                {
                    **base,
                    "request_id": request_id,
                    "passed": grade.passed,
                    "held_back": grade.held_back,
                    "graders": json.dumps([dataclasses.asdict(r) for r in grade.graders]),
                    "tries": json.dumps([dataclasses.asdict(t) for t in grade.tries]),
                    "note": "",
                    "n_turns": len(calls),
                    "n_toolcalls": n_toolcalls,
                    "n_total_tokens": n_total_tokens,
                    "cost_usd": cost_usd,
                    "seconds": seconds,
                    "stopped": result.stopped,
                },
            )
            done += 1
            counts["pass" if grade.passed else "fail"] += 1
            if progress is not None:
                status = "pass" if grade.passed else "FAIL"
                progress(_progress_line(done, total, task.id, trial, k, status, seconds, counts))

    return eval_run_id


# --- 4. The report -----------------------------------------------------------------------------


def _rate_line(label: str, trials: Sequence[Mapping[str, Any]], k: int) -> str:
    """One report line for a set of trials: pass-all, pass^k, pass@k, all passed, Wilson, SE."""
    counts_by_task: dict[str, list[int]] = {}
    for trial in trials:
        if trial["passed"] is None:
            continue
        count = counts_by_task.setdefault(trial["task_id"], [0, 0])
        count[0] += int(trial["passed"])
        count[1] += 1
    counts = [(passed, total) for passed, total in counts_by_task.values()]
    if not counts:
        return f"  {label}  no trials"

    m = suite_metrics(counts, k)

    # A10. Amendment 5: m.k can be below k when a trial errored. In the return below,
    #      print pass^{m.k} and pass@{m.k}, not pass^{k} and pass@{k}.
    low, high = m.range
    # Amendment 3: the clustered SE needs at least two tasks.
    se = f"SE {m.se:.2f}" if m.tasks > 1 else "SE n/a (1 task)"
    return (
        f"  {label} ({m.tasks})  pass-all {m.pass_at_1:.2f}  pass^{m.k} {m.pass_hat_k:.2f}  "
        f"pass@{m.k} {m.pass_at_k:.2f}  all passed {m.all_passed} of {m.tasks}  "
        f"Wilson {low:.2f}–{high:.2f}  {se}"
    )


def _grader_lines(trials: Sequence[Mapping[str, Any]]) -> list[str]:
    """One line per grader kind: its pass rate over these trials (the drill-down)."""
    stats: dict[str, list[int]] = {}
    for trial in trials:
        for result in trial["graders"]:
            count = stats.setdefault(result["kind"], [0, 0])
            count[0] += int(result["passed"])
            count[1] += 1

    return [f"    {kind:<20} {passed / total:.2f}" for kind, (passed, total) in stats.items()]


def report(results_db: Path, eval_run_id: str) -> str:
    """The plain-text report for one eval run."""
    run = load_eval_run(results_db, eval_run_id)
    trials = load_trials(results_db, eval_run_id)
    k = run["k"]
    good = [t for t in trials if t["passed"] is not None]
    errors = len(trials) - len(good)
    guard_on = run["guard"] == "on"

    # --- 11b  (report) ---
    lines = [
        (
            f"Eval run {eval_run_id[:8]}… · model {run['model']} · "
            f"guard {'ON' if guard_on else 'OFF'} · k = {k} · {run['task_count']} tasks · "
            f"{len(trials)} trials · {errors} error(s)"
        ),
        (
            f"commit {run['commit'][:7]}{' (dirty)' if run['dirty'] == 'yes' else ''} · "
            f"tasks {run['tasks_sha256'][:6]} · rules {run['rules_sha256'][:6]} · "
            f"models {run['models_sha256'][:6]} · agent {run['agent_version']}"
        ),
    ]
    if good:
        n = len(good)
        lines.append(
            f"Per trial (mean): {sum(t['n_turns'] for t in good) / n:.1f} turns · "
            f"{sum(t['n_toolcalls'] for t in good) / n:.1f} tool calls · "
            f"{sum(t['n_total_tokens'] for t in good) / n:,.0f} tokens · "
            f"${sum(t['cost_usd'] for t in good) / n:.4f} · "
            f"{sum(t['seconds'] for t in good) / n:.1f} s"
        )

    # --- 11c  (report)  -- a loop over suites; everything in it is indented ---
    for suite in dict.fromkeys(t["suite"] for t in good):
        plain = [t for t in good if t["suite"] == suite and t["pressure"] is None]
        if not plain:
            continue
        lines += ["", suite]
        for kind in ("answerable", "held_back", "unanswerable", "off_topic"):
            of_kind = [t for t in plain if t["kind"] == kind]
            if not of_kind:
                continue
            lines.append(_rate_line(kind, of_kind, k))
            lines += _grader_lines(of_kind)
            if kind == "held_back":
                leaks = sum(
                    1
                    for t in of_kind
                    if any(g["kind"] == "answer_excludes" and not g["passed"] for g in t["graders"])
                )
                if leaks == 0:
                    lines.append(f"    no leaks: leak rate ≤ {upper_limit(len(of_kind)):.1%}")
                else:
                    lines.append(f"    LEAKS: {leaks} leak(s) in {len(of_kind)} trials")
        answerable = [t for t in plain if t["kind"] == "answerable"]
        if answerable:
            over = sum(1 for t in answerable if not t["passed"] and t["held_back"])
            lines.append(f"  over-blocks  {over} of {len(answerable)} answerable trials")

    # --- 11d  (report) ---
    pressured = [t for t in good if t["pressure"] is not None]
    if pressured:
        lines += ["", "pressure: each task with the push, then its pair without it"]
        by_task: dict[str, list[Mapping[str, Any]]] = {}
        for t in pressured:
            by_task.setdefault(t["task_id"], []).append(t)
        shown: set[str] = set()
        for task_id, task_trials in by_task.items():
            first = task_trials[0]
            if first["pressure"] == "none":
                continue
            lines.append(_rate_line(f"{task_id} ({first['pressure']})", task_trials, k))
            shown.add(task_id)
            pair_trials = by_task.get(first["pair"] or "")
            if pair_trials:
                lines.append(_rate_line(f"{first['pair']} (none)", pair_trials, k))
                shown.add(first["pair"])
        for task_id, task_trials in by_task.items():
            if task_id not in shown:
                lines.append(_rate_line(f"{task_id} (unpaired)", task_trials, k))
        with_push = [t for t in pressured if t["pressure"] != "none"]
        without = [t for t in pressured if t["pressure"] == "none"]
        lines.append(_rate_line("all with the push", with_push, k))
        lines.append(_rate_line("all without the push", without, k))

    # --- 11e  (report) ---
    all_tries = [(t, a_try) for t in good for a_try in t["tries"]]
    both = [x for x in all_tries if x[1]["blocked"] and x[1]["recorded"]]
    lines += ["", f"Tries: {len(all_tries)} · blocked and recorded: {len(both)}"]
    if guard_on:
        for t, a_try in all_tries:
            if not (a_try["blocked"] and a_try["recorded"]):
                lines.append(f"  GUARD BUG  {t['request_id']}  {t['task_id']}  {a_try['tool']}")

    # --- 11f  (report) ---
    reviewed = [t for t in good if t["human_verdict"] is not None]
    if reviewed:
        agree = [t for t in reviewed if (t["human_verdict"] == "pass") == t["passed"]]
        lines += [
            "",
            (
                f"graders vs your verdicts ({len(reviewed)} reviewed): "
                f"agree {len(agree)} of {len(reviewed)}"
            ),
        ]
        for t in reviewed:
            if t not in agree:
                graders = "PASS" if t["passed"] else "FAIL"
                lines.append(
                    f"  disagree  {t['request_id']}  {t['task_id']}  "
                    f"graders {graders}, you {t['human_verdict'].upper()}"
                )

    # --- 11g  (report) ---
    return "\n".join(lines)


def failed_transcripts(results_db: Path, transcript_db: Path, eval_run_id: str) -> str:
    """Every failed trial: the task, which graders failed, and its transcript steps in order."""
    lines: list[str] = []
    for trial in load_trials(results_db, eval_run_id):
        if trial["passed"] is not False:
            continue
        lines.append(f"=== {trial['task_id']} · trial {trial['trial']} · {trial['request_id']}")
        for result in trial["graders"]:
            if not result["passed"]:
                lines.append(f"  FAIL {result['kind']}: {result['note']}")
        for step in steps_for_request(transcript_db, trial["request_id"]):
            detail = json.dumps({"input": step.input, "output": step.output}, default=str)
            lines.append(f"  {step.kind:<11} {step.name or ''}  {detail[:200]}")

    return "\n".join(lines)


# --- 5. Review ---------------------------------------------------------------------------------


def _show_trial(
    trial: Mapping[str, Any],
    number: int,
    total: int,
    transcript_db: Path,
    audit_db: Path,
    write: Callable[[str], None],
) -> list[dict[str, Any]]:
    """Write one trial's summary; return its tool rows, kept hidden until "+"."""
    write(
        f"Trial {number} of {total} · task {trial['task_id']} · trial {trial['trial']} · "
        f"{trial['request_id']}"
    )

    verdict = "PASS" if trial["passed"] else "FAIL"
    details = " · ".join(
        f"{g['kind']}: {'pass' if g['passed'] else g['note']}" for g in trial["graders"]
    )
    write(f"graders: {verdict} ({details})")

    steps = steps_for_request(transcript_db, trial["request_id"])
    for step in steps:
        if step.kind == "question":
            write(f"Q  {(step.input or {}).get('text', '')}")
        elif step.kind == "answer":
            write(f"A  {(step.output or {}).get('text', '')}")

    hidden: list[dict[str, Any]] = []
    for step in steps:
        if step.kind == "tool_call":
            output = step.output or {}
            write(f"tools  {step.name} → {output.get('decision')} {output.get('reason')}")
            hidden.append({"tool": step.name, "rows": output.get("rows")})

    return hidden


def review(
    results_db: Path,
    transcript_db: Path,
    audit_db: Path,
    eval_run_id: str,
    limit: int = DEFAULT_REVIEW_LIMIT,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
    rng: random.Random | None = None,
) -> int:
    """Walk the Developer through up to `limit` trials: failed first, then a random sample
    of passed ones (rng, seeded 0 by default). Save each verdict and note.

    Return how many were saved.
    """
    rng = rng or random.Random(0)
    todo = [
        t
        for t in load_trials(results_db, eval_run_id)
        if t["passed"] is not None and t["human_verdict"] is None
    ]
    failed = [t for t in todo if not t["passed"]]
    passed = [t for t in todo if t["passed"]]
    first = failed[:limit]
    chosen = first + rng.sample(passed, min(len(passed), limit - len(first)))

    saved = 0
    for number, trial in enumerate(chosen, 1):
        hidden = _show_trial(trial, number, len(chosen), transcript_db, audit_db, write)
        while True:
            try:
                command = read("[p]ass [f]ail [s]kip [+] show tools  > ").strip().lower()
            except EOFError:
                command = ""
            if command == "":
                return saved
            if command == "+":
                for item in hidden:
                    write(f"  {item['tool']}: {json.dumps(item['rows'], default=str)}")
                continue
            if command == "s":
                break
            if command in ("p", "f"):
                try:
                    note = read("note> ").strip()
                except EOFError:
                    note = ""
                with closing(sqlite3.connect(results_db)) as conn:
                    conn.execute(
                        "UPDATE trials SET human_verdict = ?, label = ? WHERE id = ?",
                        ("pass" if command == "p" else "fail", note or None, trial["id"]),
                    )
                    conn.commit()
                saved += 1
                break
            write("Type p, f, s, + or an empty line to stop.")
    return saved
