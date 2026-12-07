# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Write and read audit records in data/audit.db (R5, ADR-007).

One record per tool call: who asked, which agent, which patient, which tool,
the guard's decision and reason, and the NAMES of the fields returned.
Never field values. The table is append-only.

Spec: docs/specs/audit-log.md
"""

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from scia.store.db import Target, connect, init_postgres, is_postgres

DECISIONS = {"allow", "deny"}
REQUIRED_TEXT_FIELDS = (
    "request_id",
    "agent_id",
    "agent_version",
    "patient_id",
    "tool",
    "reason",
)
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"  # ISO 8601 in UTC, e.g. 2026-11-22T14:03:07Z


@dataclass(frozen=True)
class AuditEntry:
    """What the guard hands over. The log adds id and time."""

    request_id: str
    user_id: str | None
    role: str | None
    agent_id: str
    agent_version: str
    called_by: str | None
    patient_id: str
    tool: str
    decision: str  # "allow" or "deny"
    reason: str
    fields_returned: tuple[str, ...]


@dataclass(frozen=True)
class AuditRecord:
    """One stored row: id and time, then every AuditEntry field."""

    id: int
    time: str
    request_id: str
    user_id: str | None
    role: str | None
    agent_id: str
    agent_version: str
    called_by: str | None
    patient_id: str
    tool: str
    decision: str
    reason: str
    fields_returned: tuple[str, ...]


def init_audit_db(db_path: Target) -> None:
    """Create the file, table and triggers if they are missing. Never deletes old records."""
    # P02: a Postgres URL creates every SCIA table there (scia/store/db.py) and stops here.
    if is_postgres(db_path):
        init_postgres(str(db_path))
        return
    db_path = Path(db_path)
    # --- 1. Create the table and triggers ---
    # C1f (E1 change 1). Before 1a: make the parent folder if it is missing, the way
    #     init_router_db and init_transcript_db do (mkdir with parents and exist_ok).
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # 1a. Open a connection to db_path. Do NOT delete the file first: unlike
    #     build_db, the log must survive a restart.
    conn = sqlite3.connect(db_path)
    # 1b. Run the CREATE TABLE and the two CREATE TRIGGER statements from the
    #     spec, all with IF NOT EXISTS, so a second call changes nothing.
    #     conn.executescript(...) runs several statements in one call.
    try:
        # 1b.
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS audit (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                time            TEXT NOT NULL,
                request_id      TEXT NOT NULL,
                user_id         TEXT,
                role            TEXT,
                agent_id        TEXT NOT NULL,
                agent_version   TEXT NOT NULL,
                called_by       TEXT,
                patient_id      TEXT NOT NULL,
                tool            TEXT NOT NULL,
                decision        TEXT NOT NULL CHECK (decision IN ('allow', 'deny')),
                reason          TEXT NOT NULL,
                fields_returned TEXT NOT NULL
            );

            CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
            BEGIN SELECT RAISE(ABORT, 'audit records cannot be changed'); END;

            CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
            BEGIN SELECT RAISE(ABORT, 'audit records cannot be deleted'); END;
        """)
        # 1c. Commit, and close the connection in a finally block.
        conn.commit()
    finally:
        conn.close()  # 1c. the raw connection opened above


def write_record(db_path: Target, entry: AuditEntry, now: datetime | None = None) -> int:
    """Check the entry, insert one row, commit, and return its id.
    Raise TypeError or ValueError if the entry breaks a rule in the spec."""
    # --- 2. Check the entry (spec rules 1 to 4), before touching the database ---
    # 2a. Rule 1: entry.decision must be in DECISIONS.
    if entry.decision not in DECISIONS:
        raise ValueError(f"decision must be 'allow' or 'deny', not {entry.decision!r}")
    # 2b. Rule 2: each name in REQUIRED_TEXT_FIELDS must be non-empty text.
    #     getattr(entry, name) reads a field by its name.
    for name in REQUIRED_TEXT_FIELDS:
        value = getattr(entry, name)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{name} must be non-empty text")
    # 2c. Rule 4: entry.fields_returned must be a tuple or a list. A dict
    #     (a row of values) or a bare string is refused.
    fields = entry.fields_returned
    if not isinstance(fields, (tuple, list)):
        raise TypeError(
            f"fields_returned must be a tuple or list of names, not {type(fields).__name__}"
        )
    # 2d. Rule 4: every item in fields_returned must be a str.
    for name in fields:
        if not isinstance(name, str):
            raise TypeError(f"field names must be text, not {type(name).__name__}")
    # 2e. Rule 3: a deny must have no fields returned.
    if entry.decision == "deny" and fields:
        raise ValueError("a deny must return no fields")

    # --- 3. Prepare the values the log adds ---
    # 3a. If now is None, use the current time in UTC. Either way, convert it
    #     to UTC so the "Z" in the stored text is true.
    if now is None:
        now = datetime.now(UTC)
    now = now.astimezone(UTC)
    # 3b. Turn now into text with TIME_FORMAT.
    time_text = now.strftime(TIME_FORMAT)
    # 3c. Rule 5: sort the field names and drop duplicates, then turn the
    #     list into JSON text with json.dumps.
    fields_json = json.dumps(sorted(set(fields)))

    # --- 4. Insert one row and return its id ---
    # 4a. Open a connection to db_path.
    with connect(db_path) as conn:
        # 4b. INSERT the time, the eleven entry fields (fields_returned as the JSON
        #     text from 3c) using ? placeholders, never f-strings.
        cursor = conn.execute(
            """
                      INSERT INTO audit (
                          time, request_id, user_id, role, agent_id, agent_version,
                          called_by, patient_id, tool, decision, reason, fields_returned
                      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                      RETURNING id
                      """,
            (
                time_text,
                entry.request_id,
                entry.user_id,
                entry.role,
                entry.agent_id,
                entry.agent_version,
                entry.called_by,
                entry.patient_id,
                entry.tool,
                entry.decision,
                entry.reason,
                fields_json,
            ),
        )
        # 4d. Read the new row's id from RETURNING id (both SQLite and Postgres have it),
        #     before the commit: SQLite finishes the statement only once it is read.
        row = cursor.fetchone()
        record_id = None if row is None else row[0]
        # 4c. Commit, so the row is stored before this function returns.
        conn.commit()
        # 4e. connect() closes the connection on the way out.
    # 4f. lastrowid is typed "int | None". After an INSERT it is always an int,
    #     so None here would mean the insert did not happen.
    if record_id is None:
        raise RuntimeError("the database did not return the new audit record's id")
    return record_id


def records_for_request(db_path: Target, request_id: str) -> list[AuditRecord]:
    """Every record for one request ID, oldest first."""
    # --- 5. Read the rows back ---
    # 5a. Open a connection to db_path.
    with connect(db_path) as conn:
        # 5b. SELECT the columns in AuditRecord's order, WHERE request_id = ?,
        #     ORDER BY id so the oldest comes first.
        rows = conn.execute(
            """
            SELECT id, time, request_id, user_id, role, agent_id, agent_version,
                    called_by, patient_id, tool, decision, reason, fields_returned
            FROM audit
            WHERE request_id = ?
            ORDER BY id
            """,
            (request_id,),
        ).fetchall()
        # 5c. connect() closes the connection on the way out.
    # 5d. Build one AuditRecord per row. fields_returned comes back as JSON
    #     text: json.loads it, then turn the list into a tuple.
    records = []
    for row in rows:
        *columns, fields_text = row
        names = tuple(json.loads(fields_text))
        records.append(AuditRecord(*columns, fields_returned=names))
    return records
