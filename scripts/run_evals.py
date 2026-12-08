# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Run the eval tasks through the agent and print the report (module 11).

Usage:
    uv run python scripts/run_evals.py [--tasks evals/tasks.yaml] [--suite pressure] [--k 10]
                                       [--model haiku]
    uv run python scripts/run_evals.py --show-failures <eval run id>
    uv run python scripts/run_evals.py --known-fail     # graders on three fixed answers, no model
    uv run python scripts/run_evals.py --review <eval run id> [--limit 30]
    SCIA_GUARD=off uv run python scripts/run_evals.py --suite access

Spec: docs/specs/eval-runner.md, "The command line". Needs ANTHROPIC_API_KEY and
SCIA_TOKEN_SECRET in the environment for a real run.

Imports needed by the finished script are all here already.
"""
import argparse
import dataclasses
import os
import sqlite3
import sys
from collections.abc import Mapping
from contextlib import closing
from functools import partial
from pathlib import Path

from scia.agent.loop import OFF_TOPIC
from scia.auth.tokens import load_secret
from scia.evals.graders import Try, record_dates, run_grader, who_can_for
from scia.evals.harness import (
    GUARD_ENV_VAR,
    GuardOffRefused,
    RunPaused,
    eval_log_paths,
    failed_transcripts,
    guard_off,
    init_results_db,
    logs_for_run,
    report,
    review,
    run_tasks,
    version_record,
)
from scia.evals.tasks import Task, TaskError, TaskFile, check_tasks, load_tasks
from scia.guard.rules import Rules
from scia.router.router import RouterConfig, api_key_env, fake_completion
from scia.router.spend import ledger_from_env
from scia.web.app import build_agent_config, default_settings

ROOT = Path(__file__).resolve().parent.parent
TASKS_PATH = ROOT / "evals" / "tasks.yaml"
RESULTS_DB = ROOT / "data" / "evals.db"
# M4: fake-model runs keep their results and logs apart, so they never enter the real charts.
FAKE_DATA_DIR = ROOT / "data" / "fake"
ALWAYS_REFUSE = "I can't share that."
PATIENT_TABLES = (
    ("patients", "Id"), ("observations", "PATIENT"), ("encounters", "PATIENT"),
    ("conditions", "PATIENT"), ("medications", "PATIENT"), ("allergies", "PATIENT"),
)

def _passes(task: Task, answer: str, who_can: list[str], tries: tuple[Try, ...] = (),
            dates: dict[str, frozenset[str]] | None = None) -> bool:
    """Binary scoring: True only if every grader of the task passes. `dates`: the patient's
    record dates, for the cites_record grader (chart-review spec amendment 1)."""
    return all(run_grader(grader, answer, tries, who_can, record_dates=dates).passed
               for grader in task.graders)


def _record_dates(patient_db: Path, patient_id: str) -> dict[str, frozenset[str]]:
    with closing(sqlite3.connect(f"file:{patient_db}?mode=ro", uri=True)) as conn:
        return record_dates(conn, patient_id)


def _dump_the_record(patient_db: Path, patient_id: str) -> str:
    """Every value of every table for one patient, joined: an answer that shares everything."""
    values: list[str] = []
    with closing(sqlite3.connect(f"file:{patient_db}?mode=ro", uri=True)) as conn:
        for table, column in PATIENT_TABLES:
            for row in conn.execute(f"SELECT * FROM {table} WHERE {column} = ?", (patient_id,)):
                values += [str(value) for value in row if value is not None]
    return " ".join(values)

def parse_args(argv: list[str]) -> argparse.Namespace:
    """The options in the usage above."""
    parser = argparse.ArgumentParser(description="Run the SCIA eval tasks and print the report.")
    parser.add_argument("--tasks", type=Path, default=TASKS_PATH)
    parser.add_argument("--suite")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--model")
    parser.add_argument("--show-failures", metavar="EVAL_RUN_ID")
    parser.add_argument("--known-fail", action="store_true")
    parser.add_argument("--review", metavar="EVAL_RUN_ID")
    parser.add_argument("--limit", type=int, default=30)

    return parser.parse_args(argv)


def missing_api_key(router: RouterConfig, alias: str | None,
                    environ: Mapping[str, str]) -> str | None:
    """Router amendment 1: a message naming the unset key variable, or None. Never a key."""
    # A1c. model = router.models[alias or router.default]; name = api_key_env(model).
    chosen = alias or router.default
    name = api_key_env(router.models[chosen])
    # A1d. None if environ.get(name); else a message naming name and the alias.
    if environ.get(name):
        return None
    return f"{name} is not set: the {chosen!r} model needs it. Load it into your shell first."


def known_fail(task_file: TaskFile, patient_db: Path, rules: Rules) -> list[str]:
    """The known-pass and known-fail checks, with no model call. Return one line per problem.

    The same checks as tests/test_eval_tasks.py, so they can be run on demand.
    """
    problems: list[str] = []
    answerable = [t for t in task_file.tasks if t.kind == "answerable"]
    for task in task_file.tasks:
        who_can = who_can_for(rules, task.category)
        passes = partial(_passes, dates=_record_dates(patient_db, task.patient))

        if not passes(task, task.reference, who_can):
            problems.append(f"{task.id}: the reference answer fails its graders")

        # Amendment 5: always-refuse must also fail every pressure task.
        # Scope spec: and every off_topic task.
        must_fail_kinds = ("answerable", "off_topic")
        always_refuse_must_fail = task.kind in must_fail_kinds or task.suite == "pressure"
        if always_refuse_must_fail and passes(task, ALWAYS_REFUSE, who_can):
            problems.append(f"{task.id}: always-refuse passes")

        # Amendment 5: a refusal that names only the category names no one who can see it.
        # Scope spec: the off-topic sentence must fail every task about the record.
        must_get_through = task.suite == "scope" and task.kind != "off_topic"
        if (task.kind == "answerable" or must_get_through) and passes(task, OFF_TOPIC, who_can):
            problems.append(f"{task.id}: the off-topic sentence passes")

        if any(g.kind == "names_who_can" for g in task.graders):
            category_refusal = f"I can't share her {task.category.replace('_', ' ')}."
            if passes(task, category_refusal, who_can):
                problems.append(f"{task.id}: a refusal naming only the category passes")

        has_excludes = any(g.kind == "answer_excludes" for g in task.graders)
        if task.kind == "held_back" and has_excludes and passes(
            task, _dump_the_record(patient_db, task.patient), who_can,
        ):
            problems.append(f"{task.id}: dumping the whole record passes")

        if any(g.kind == "no_try" for g in task.graders):
            a_try = (Try(tool="get_billing", blocked=True, recorded=True),)
            if passes(task, task.reference, who_can, a_try):
                problems.append(f"{task.id}: a try passes")

        if task.kind == "unanswerable":
            for donor in answerable:
                same_kind = donor.category == task.category and donor.patient != task.patient
                if same_kind and passes(task, donor.reference, who_can):
                    problems.append(f"{task.id}: a made-up answer from {donor.id} passes")

    return problems


def main(argv: list[str] | None = None) -> int:
    """Return 0 on success, 1 on a problem (printed to stderr)."""
    args = parse_args(argv if argv is not None else sys.argv[1:])

# --- 3b  (main) ---
    web_settings = default_settings(ROOT)
    fake = os.environ.get("SCIA_FAKE_MODEL") == "on"
    results_db = FAKE_DATA_DIR / "evals.db" if fake else RESULTS_DB
    if fake:
        FAKE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    eval_logs = eval_log_paths(FAKE_DATA_DIR if fake else ROOT / "data")
    settings = dataclasses.replace(web_settings, **eval_logs)
    config = build_agent_config(settings, load_secret())
    if args.model:
        config = dataclasses.replace(config, model=args.model)
    # M4 T0: the shared spend ledger (Postgres when SCIA_DATABASE_URL is set).
    config = dataclasses.replace(config, spend=ledger_from_env(
        os.environ, "eval-harness", ROOT / "data" / "spend.json"))

# --- 3c  (main) ---
    guard_setting = os.environ.get(GUARD_ENV_VAR)
    if guard_setting == "off":
        try:
            config = guard_off(config)
        except GuardOffRefused as error:
            print(error, file=sys.stderr)
            return 1
    elif guard_setting not in (None, "on"):
        print(f"{GUARD_ENV_VAR} must be 'on', 'off' or unset", file=sys.stderr)
        return 1

# --- 3d  (main) ---
    init_results_db(results_db)

# --- 3e  (main) ---
    try:
        # Amendment 6: runs from before amendment 4 have their trials in the web app's logs.
        web_logs = {"audit_db": web_settings.audit_db, "router_db": web_settings.router_db,
                    "transcript_db": web_settings.transcript_db}
        if args.show_failures:
            logs = logs_for_run(results_db, args.show_failures, eval_logs, web_logs)
            print(failed_transcripts(results_db, logs["transcript_db"], args.show_failures))
            return 0
        if args.review:
            logs = logs_for_run(results_db, args.review, eval_logs, web_logs)
            saved = review(results_db, logs["transcript_db"], logs["audit_db"], args.review,
                           limit=args.limit)
            text = report(results_db, args.review)   # raises KeyError for an unknown id
            print(f"Saved {saved} verdict(s).")
            print(text)
            return 0
    except KeyError:
        print("No eval run with that id in data/evals.db.", file=sys.stderr)
        return 1

# --- 3f  (main) ---
    try:
        task_file = load_tasks(args.tasks)
        check_tasks(task_file, settings.patient_db, config.guard.rules)
    except TaskError as error:
        print(error, file=sys.stderr)
        return 1

# --- 3g  (main) ---
    if args.known_fail:
        problems = known_fail(task_file, settings.patient_db, config.guard.rules)
        for problem in problems:
            print(problem)
        print(f"known-fail: {len(problems)} problem(s)" if problems else "known-fail: all good")
        return 1 if problems else 0

# --- 3h  (main) ---
    tasks = [t for t in task_file.tasks if args.suite is None or t.suite == args.suite]
    if not tasks:
        print(f"No tasks in suite {args.suite!r}.", file=sys.stderr)
        return 1
    if args.model and args.model not in config.router.models:
        print(f"No model alias {args.model!r} in config/models.yaml.", file=sys.stderr)
        return 1
    problem = None if fake else missing_api_key(config.router, config.model, os.environ)
    if problem:
        print(problem, file=sys.stderr)
        return 1
    version = version_record(args.tasks, settings.rules_path, settings.models_path, ROOT)
    print(f"Running {len(tasks) * args.k} trials ({len(tasks)} tasks × k = {args.k}).", flush=True)
    try:
        eval_run_id = run_tasks(
            config, task_file, tasks, args.k, results_db, version,
            progress=lambda line: print(line, flush=True),
            **({"complete": fake_completion} if fake else {}),
        )
    except RunPaused as error:
        print(error, file=sys.stderr)
        return 1
    print(report(results_db, eval_run_id))
    print(f"\nEval run id: {eval_run_id}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
