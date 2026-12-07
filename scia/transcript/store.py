# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Write and read transcript steps in data/transcript.db (R5a, ADR-007, ADR-012).

Spec: docs/specs/transcript-store.md. This file holds patient data and stays out of git.
"""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from scia.store.db import INTEGRITY_ERRORS, Target, connect, init_postgres, is_postgres

SCHEMA = """
CREATE TABLE IF NOT EXISTS steps (
    step_id       TEXT PRIMARY KEY,
    request_id    TEXT NOT NULL,
    parent_id     TEXT,
    kind          TEXT NOT NULL CHECK (
                        kind IN ('question', 'model_call', 'tool_call', 'answer', 'skill_load')),
    name          TEXT,
    user_id       TEXT NOT NULL,
    role          TEXT NOT NULL,
    patient_id    TEXT NOT NULL,
    agent_id      TEXT NOT NULL,
    agent_version TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    ended_at      TEXT NOT NULL,
    input         TEXT,
    output        TEXT
);
"""

KINDS = ("question", "model_call", "tool_call", "answer", "skill_load")
REQUIRED_TEXT_FIELDS = (
    "step_id",
    "request_id",
    "user_id",
    "role",
    "patient_id",
    "agent_id",
    "agent_version",
)
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"  # ISO 8601 in UTC, e.g. 2026-11-23T14:03:07.123456Z


@dataclass(frozen=True)
class Step:
    """One step of one question. The same shape is written and read back."""

    step_id: str
    request_id: str
    parent_id: str | None
    kind: str
    name: str | None
    user_id: str
    role: str
    patient_id: str
    agent_id: str
    agent_version: str
    started_at: datetime
    ended_at: datetime
    input: dict[str, object] | None
    output: dict[str, object] | None


def new_step_id() -> str:
    """A fresh step ID: uuid4 as 32 hex characters."""
    # 1a. Return uuid.uuid4().hex.
    return uuid.uuid4().hex


def init_transcript_db(db_path: Target) -> None:
    """Create the file and table if missing. Never deletes old steps."""
    # P02: a Postgres URL creates every SCIA table there and stops here.
    if is_postgres(db_path):
        init_postgres(str(db_path))
        return
    db_path = Path(db_path)
    # 2a. Make the parent folder if it is missing.
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # 2b. Open, run SCHEMA, commit, close (try/finally).
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()

def _to_json(value: object, field: str) -> str | None:
    """None stays None; a dict becomes JSON text. Anything else is a TypeError."""
    # 3a. None: return None.
    if value is None:
        return None
    # 3b. Not a dict: TypeError naming the field and the type, never the value.
    if not isinstance(value, dict):
        raise TypeError(f"{field} must be a dict or None, not {type(value).__name__}")
    # 3c. Return json.dumps(value). It raises TypeError itself for a value JSON can't take.
    return json.dumps(value)


def _time_text(moment: datetime) -> str:
    """An aware datetime as UTC text with microseconds."""
    # 4a. Convert to UTC with astimezone(UTC), then strftime(TIME_FORMAT).
    return moment.astimezone(UTC).strftime(TIME_FORMAT)


def write_step(db_path: Target, step: Step) -> None:
    """Check the step, insert one row, commit. Raise TypeError or ValueError if it breaks a rule."""
    # 5a. Rule 1: step.kind is in KINDS.
    if step.kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}, not {step.kind!r}")
    # 5b. Rule 2: each name in REQUIRED_TEXT_FIELDS is non-empty text (getattr).
    for field in REQUIRED_TEXT_FIELDS:
        value = getattr(step, field)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{field} must be non-empty text")
    # 5c. Rule 4: both times carry a timezone (tzinfo is not None); ended_at >= started_at.
    if step.started_at.tzinfo is None or step.ended_at.tzinfo is None:
        raise ValueError("started_at and ended_at must carry a timezone")
    if step.ended_at < step.started_at:
        raise ValueError("ended_at must not be before started_at")
    # 5d. Rule 5: input_json and output_json from _to_json, before opening the database.
    input_json = _to_json(step.input, "input")
    output_json = _to_json(step.output, "output")
    # 5e. Rule 3, first half: a question has no parent; every other kind has one.
    if step.kind == "question" and step.parent_id is not None:
        raise ValueError("a question has no parent")
    if step.kind != "question" and not step.parent_id:
        raise ValueError(f"a {step.kind} step needs a parent")
    # 5f. Open the database. Inside try/finally:
    #     Rule 3, second half: for a non-question, SELECT the parent WHERE step_id = ?
    #     AND request_id = ?; no row means ValueError.
    with connect(db_path) as conn:
        if step.kind != "question":
            parent = conn.execute(
                "SELECT 1 FROM steps WHERE step_id = ? AND request_id = ?",
                (step.parent_id, step.request_id),
            ).fetchone()
            if parent is None:
                raise ValueError("parent_id must name a stored step in the same request")
        # 5g. INSERT all 14 columns with named placeholders; times through _time_text.
        #     Rule 6: catch sqlite3.IntegrityError and raise ValueError from it.
        try:
            conn.execute(
                "INSERT INTO steps (step_id, request_id, parent_id, kind, name, user_id, role,"
                " patient_id, agent_id, agent_version, started_at, ended_at, input, output)"
                " VALUES (:step_id, :request_id, :parent_id, :kind, :name, :user_id, :role,"
                " :patient_id, :agent_id, :agent_version, :started_at, :ended_at, :input, :output)",
                {
                    "step_id": step.step_id,
                    "request_id": step.request_id,
                    "parent_id": step.parent_id,
                    "kind": step.kind,
                    "name": step.name,
                    "user_id": step.user_id,
                    "role": step.role,
                    "patient_id": step.patient_id,
                    "agent_id": step.agent_id,
                    "agent_version": step.agent_version,
                    "started_at": _time_text(step.started_at),
                    "ended_at": _time_text(step.ended_at),
                    "input": input_json,
                    "output": output_json,
                },
            )
        except INTEGRITY_ERRORS as error:
            raise ValueError(f"could not store step {step.step_id}: {error}") from error
        # 5h. Commit; connect() closes on the way out.
        conn.commit()

def _from_row(row: dict[str, object]) -> Step:
    """Turn one stored row back into a Step."""
    # 6a. Times: datetime.strptime(text, TIME_FORMAT).replace(tzinfo=UTC).
    started_at = datetime.strptime(str(row["started_at"]), TIME_FORMAT).replace(tzinfo=UTC)
    ended_at = datetime.strptime(str(row["ended_at"]), TIME_FORMAT).replace(tzinfo=UTC)
    # 6b. input and output: json.loads, or None when the column is NULL.
    input_value = json.loads(str(row["input"])) if row["input"] is not None else None
    output_value = json.loads(str(row["output"])) if row["output"] is not None else None
    # 6c. Return Step(...) with every field.
    return Step(
              step_id=row["step_id"],
              request_id=row["request_id"],
              parent_id=row["parent_id"],
              kind=row["kind"],
              name=row["name"],
              user_id=row["user_id"],
              role=row["role"],
              patient_id=row["patient_id"],
              agent_id=row["agent_id"],
              agent_version=row["agent_version"],
              started_at=started_at,
              ended_at=ended_at,
              input=input_value,
              output=output_value,
          )

def steps_for_request(db_path: Target, request_id: str) -> list[Step]:
    """Every step for one request ID, by started_at, then by the order written."""
    # 7a. Open with row_factory = sqlite3.Row; SELECT * WHERE request_id = ?
    #     ORDER BY started_at, rowid; fetchall; close in finally.
    #     P02: Postgres has no rowid; its seq column is the order written.
    with connect(db_path) as conn:
        rows = conn.fetch_dicts(
            "SELECT * FROM steps WHERE request_id = ?"
            f" ORDER BY started_at, {conn.order_written}",
            (request_id,),
        )
    # 7b. Return [_from_row(row) for row in rows].
    return [_from_row(row) for row in rows]
