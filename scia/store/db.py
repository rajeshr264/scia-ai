# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""One way to open SCIA's changing state, in SQLite or Postgres (P02, D9).

Spec: docs/specs/postgres-state.md. A target is a Path (a SQLite file, as before) or a
postgresql:// URL. The URL holds the password: it is never logged, and no error raised
here carries it (rule 9).
"""

import re
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

type Target = Path | str
POSTGRES_PREFIXES = ("postgresql://", "postgres://")
RUN_WORDS = ("run", "stop")
CONNECT_TIMEOUT = 3  # seconds; a down database must fail fast, not hang a request
INIT_LOCK = 7_310_002  # pg_advisory_xact_lock key, so two pods never create tables at once
INTEGRITY_ERRORS = (sqlite3.IntegrityError, psycopg.IntegrityError)
_NAMED = re.compile(r"(?<![:\w]):([A-Za-z_]\w*)")
_TABLE = re.compile(r"^[a-z_]+$")

POSTGRES_SCHEMA = """
CREATE OR REPLACE FUNCTION scia_refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% records cannot be changed or deleted', TG_TABLE_NAME;
END $$;

CREATE TABLE IF NOT EXISTS audit (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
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
CREATE INDEX IF NOT EXISTS audit_request ON audit (request_id);
CREATE OR REPLACE TRIGGER audit_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit
    FOR EACH STATEMENT EXECUTE FUNCTION scia_refuse_change();

CREATE TABLE IF NOT EXISTS steps (
    seq           BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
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
CREATE INDEX IF NOT EXISTS steps_request ON steps (request_id);

CREATE TABLE IF NOT EXISTS calls (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    time          TEXT NOT NULL,
    request_id    TEXT NOT NULL,
    model_alias   TEXT NOT NULL,
    model         TEXT NOT NULL,
    input_tokens  INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    seconds       DOUBLE PRECISION NOT NULL,
    cost_usd      DOUBLE PRECISION NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('ok', 'error')),
    error_type    TEXT
);
CREATE INDEX IF NOT EXISTS calls_request ON calls (request_id);

-- R19 (ADR-015): decided, not built. The table waits for the write path; nothing writes it.
CREATE TABLE IF NOT EXISTS readings (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    patient_id  TEXT NOT NULL,
    kind        TEXT NOT NULL,
    value       TEXT NOT NULL,
    unit        TEXT,
    entered_by  TEXT NOT NULL,
    entered_at  TIMESTAMPTZ NOT NULL,
    status      TEXT NOT NULL DEFAULT 'entered' CHECK (status IN ('entered', 'entered_in_error')),
    corrects_id BIGINT REFERENCES readings (id)
);
CREATE OR REPLACE TRIGGER readings_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON readings
    FOR EACH STATEMENT EXECUTE FUNCTION scia_refuse_change();

CREATE TABLE IF NOT EXISTS run_state (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    state      TEXT NOT NULL CHECK (state IN ('run', 'stop')),
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO run_state (id, state) VALUES (1, 'stop') ON CONFLICT (id) DO NOTHING;
"""


class StoreUnavailable(RuntimeError):
    """Postgres could not be reached. The message names host and port, never the password."""


def is_postgres(target: object) -> bool:
    """True only for a string that starts postgresql:// or postgres:// (rule 2)."""
    return isinstance(target, str) and target.startswith(POSTGRES_PREFIXES)


def to_postgres_sql(sql: str) -> str:
    """SQLite placeholders to psycopg's: ? to %s, :name to %(name)s, % to %% (rule 1)."""
    sql = sql.replace("%", "%%").replace("?", "%s")
    return _NAMED.sub(r"%(\1)s", sql)


class Connection:
    """A thin wrapper so each store writes its SQL once, in SQLite's placeholder style."""

    def __init__(self, raw: Any, dialect: str) -> None:
        self.raw = raw
        self.dialect = dialect  # "sqlite" or "postgres"
        # What "the order written" is called: SQLite's hidden rowid, or Postgres's seq column.
        self.order_written = "rowid" if dialect == "sqlite" else "seq"

    def execute(self, sql: str, params: Sequence[Any] | Mapping[str, Any] = ()) -> Any:
        if self.dialect == "sqlite":
            return self.raw.execute(sql, params)
        if params:
            return self.raw.execute(to_postgres_sql(sql), params)
        return self.raw.execute(sql)

    def fetch_dicts(
        self, sql: str, params: Sequence[Any] | Mapping[str, Any] = ()
    ) -> list[dict[str, Any]]:
        """Every row as a dict keyed by column name."""
        if self.dialect == "sqlite":
            self.raw.row_factory = sqlite3.Row
            return [dict(row) for row in self.raw.execute(sql, params).fetchall()]
        with self.raw.cursor(row_factory=dict_row) as cursor:
            cursor.execute(to_postgres_sql(sql) if params else sql, params or None)
            return list(cursor.fetchall())

    def commit(self) -> None:
        self.raw.commit()

    def close(self) -> None:
        self.raw.close()


def _where(url: str) -> str:
    """host:port/dbname from a URL, for error messages. Never the user or password."""
    try:
        info = conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        return "an unreadable URL"
    return f"{info.get('host', '?')}:{info.get('port', '5432')}/{info.get('dbname', '?')}"


@contextmanager
def connect(target: Target) -> Iterator[Connection]:
    """Open the target; always close it on the way out. Uncommitted work is rolled back."""
    if is_postgres(target):
        assert isinstance(target, str)
        try:
            raw: Any = psycopg.connect(target, connect_timeout=CONNECT_TIMEOUT)
        except psycopg.Error:
            # "from None" drops psycopg's own message, which can quote the connection string.
            raise StoreUnavailable(f"could not connect to Postgres at {_where(target)}") from None
        conn = Connection(raw, "postgres")
    else:
        conn = Connection(sqlite3.connect(Path(target)), "sqlite")
    try:
        yield conn
    finally:
        conn.close()


def init_postgres(url: str) -> None:
    """Create every table, trigger and the run_state row if missing. Safe from two pods at
    once: an advisory lock serializes it, and every statement is idempotent (rule 7)."""
    with connect(url) as conn:
        conn.execute(f"SELECT pg_advisory_xact_lock({INIT_LOCK})")
        conn.execute(POSTGRES_SCHEMA)
        conn.commit()


def probe(target: Target, table: str) -> bool:
    """A read-only look at one table: SELECT ... LIMIT 0. It takes only the lock a read
    takes, which never blocks an INSERT (rule 8). Any error is False."""
    if not _TABLE.match(table):
        raise ValueError(f"not a table name: {table!r}")
    try:
        with connect(target) as conn:
            conn.execute(f"SELECT 1 FROM {table} LIMIT 0")
            conn.raw.rollback()
    except (psycopg.Error, sqlite3.Error, StoreUnavailable, OSError):
        return False
    return True


def read_run_state(url: str) -> str | None:
    """The kill switch word in Postgres, or None if the row is missing."""
    with connect(url) as conn:
        row = conn.execute("SELECT state FROM run_state WHERE id = 1").fetchone()
    return None if row is None else row[0]


def set_run_state(url: str, word: str) -> None:
    """Turn the kill switch to "run" or "stop". Anything else is a ValueError."""
    if word not in RUN_WORDS:
        raise ValueError(f"the kill switch takes 'run' or 'stop', not {word!r}")
    with connect(url) as conn:
        conn.execute(
            "INSERT INTO run_state (id, state, changed_at) VALUES (1, ?, now())"
            " ON CONFLICT (id) DO UPDATE SET state = EXCLUDED.state, changed_at = now()",
            (word,),
        )
        conn.commit()
