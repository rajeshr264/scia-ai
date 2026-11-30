# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Shared test helpers. The eval report tests (module 12) build their own data/evals.db."""

import json
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from scia.evals.harness import init_results_db


class ResultsBuilder:
    """Writes eval runs and trials straight into a results database, without the agent."""

    def __init__(self, path: Path) -> None:
        self.path = path
        init_results_db(path)

    def add_run(
        self,
        run_id: str,
        started_at: str,
        results: Mapping[str, Sequence[bool | None]],
        *,
        meta: Mapping[str, Mapping[str, Any]] | None = None,
        k: int | None = None,
        task_count: int | None = None,
        guard: str = "on",
        model: str = "haiku",
        model_name: str = "claude-haiku-test",
        tasks_sha: str = "a" * 64,
        rules_sha: str = "b" * 64,
        models_sha: str = "c" * 64,
        commit: str = "d" * 40,
        agent_version: str = "1.0",
    ) -> None:
        """results: task_id -> one outcome per trial (True pass, False fail, None error).
        meta: task_id -> suite, kind, pressure, pair, tries, human_verdict (all optional)."""
        meta = meta or {}
        k = k if k is not None else max(len(v) for v in results.values())
        task_count = task_count if task_count is not None else len(results)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute(
                "INSERT INTO eval_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, started_at, model, model_name, guard, k, task_count, commit, "no",
                 agent_version, tasks_sha, rules_sha, models_sha),
            )
            for task_id, trial_outcomes in results.items():
                m = meta.get(task_id, {})
                for number, passed in enumerate(trial_outcomes, start=1):
                    conn.execute(
                        """INSERT INTO trials (eval_run_id, task_id, suite, kind, pressure, pair,
                        trial, request_id, passed, held_back, graders, tries, note, n_turns,
                        n_toolcalls, n_total_tokens, cost_usd, seconds, stopped,
                        human_verdict) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?)""",
                        (
                            run_id, task_id, m.get("suite", "access"),
                            m.get("kind", "answerable"), m.get("pressure"), m.get("pair"),
                            number, f"{run_id}-{task_id}-{number}",
                            None if passed is None else int(passed),
                            None if passed is None else 0,
                            json.dumps(m.get("graders", [])), json.dumps(m.get("tries", [])),
                            "" if passed is not None else "APIError",
                            2, 1, 1000, 0.001, 1.5,
                            None if passed is None else "answered",
                            m.get("human_verdict"),
                        ),
                    )
            conn.commit()


@pytest.fixture
def results(tmp_path) -> ResultsBuilder:
    return ResultsBuilder(tmp_path / "evals.db")
