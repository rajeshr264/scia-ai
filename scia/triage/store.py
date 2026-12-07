"""The triage tables (spec rules 7 and 10), on SQLite or Postgres through scia.store.db.
Each side effect row carries its idempotency key; a repeat adds 1 to tries, nothing else."""

from datetime import UTC, datetime
from typing import Any

from scia.store.db import INIT_LOCK, Target, connect, is_postgres
from scia.triage.model import CaseOutcome, EffectInput

EFFECT_TABLES = ("triage_results", "triage_inbox")
SCHEMA = """
CREATE TABLE IF NOT EXISTS triage_results (
    idem_key TEXT PRIMARY KEY, case_id TEXT NOT NULL, workflow_id TEXT NOT NULL,
    kind TEXT NOT NULL, recipient TEXT NOT NULL, label TEXT NOT NULL, reasons TEXT NOT NULL,
    tries INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS triage_inbox (
    idem_key TEXT PRIMARY KEY, case_id TEXT NOT NULL, workflow_id TEXT NOT NULL,
    kind TEXT NOT NULL, recipient TEXT NOT NULL, label TEXT NOT NULL, reasons TEXT NOT NULL,
    tries INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS triage_cases (
    workflow_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, run_date TEXT NOT NULL,
    route TEXT NOT NULL, model_label TEXT NOT NULL, final_label TEXT NOT NULL,
    review_status TEXT NOT NULL, reviewer TEXT, escalation_level INTEGER NOT NULL,
    model_calls INTEGER NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL,
    cost_usd DOUBLE PRECISION NOT NULL, seconds_to_review DOUBLE PRECISION,
    failed_step TEXT, failed_attempts INTEGER NOT NULL, stop_reason TEXT,
    tries INTEGER NOT NULL DEFAULT 1, closed_at TEXT NOT NULL);
"""
# P07: columns added after the table first shipped. Added in place, never dropped.
ADDED_COLUMNS = (("triage_cases", "parse_ok", "BOOLEAN"),)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def init_triage_store(target: Target) -> None:
    """Create the tables if missing. Safe from several workers at once on Postgres."""
    with connect(target) as conn:
        if is_postgres(target):
            conn.execute(f"SELECT pg_advisory_xact_lock({INIT_LOCK})")
            conn.execute(SCHEMA)
            for table, column, kind in ADDED_COLUMNS:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {kind}")
        else:
            conn.raw.executescript(SCHEMA)
            for table, column, kind in ADDED_COLUMNS:
                have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
                if column not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        conn.commit()


def write_effect(target: Target, table: str, effect: EffectInput) -> bool:
    """Write once per key. True if this call wrote the row; False if it already existed."""
    if table not in EFFECT_TABLES:
        raise ValueError(f"not a side effect table: {table}")
    with connect(target) as conn:
        cur = conn.execute(
            f"INSERT INTO {table} (idem_key, case_id, workflow_id, kind, recipient, label,"
            " reasons, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (idem_key) DO UPDATE SET tries = " + table + ".tries + 1"
            " RETURNING tries",
            (effect.idem_key, effect.case_id, effect.workflow_id, effect.kind, effect.recipient,
             effect.label, " ".join(effect.reasons), _now()))
        tries = cur.fetchone()[0]
        conn.commit()
    return tries == 1


def record_close(target: Target, outcome: CaseOutcome) -> bool:
    """One row per workflow; a repeat adds 1 to tries. True if this call wrote it."""
    row: dict[str, Any] = dict(outcome.__dict__)
    row["closed_at"] = _now()
    cols = ", ".join(row)
    marks = ", ".join(f":{c}" for c in row)
    with connect(target) as conn:
        cur = conn.execute(
            f"INSERT INTO triage_cases ({cols}) VALUES ({marks})"
            " ON CONFLICT (workflow_id) DO UPDATE SET tries = triage_cases.tries + 1"
            " RETURNING tries", row)
        tries = cur.fetchone()[0]
        conn.commit()
    return tries == 1


def counts(target: Target, workflow_prefix: str = "") -> dict[str, int]:
    """Rows and repeated tries per table, for the gate's proof."""
    out: dict[str, int] = {}
    like = workflow_prefix + "%"
    with connect(target) as conn:
        for table, name in (("triage_results", "result"), ("triage_inbox", "inbox"),
                            ("triage_cases", "cases")):
            rows, tries = conn.execute(
                f"SELECT COUNT(*), COALESCE(SUM(tries), 0) FROM {table}"
                " WHERE workflow_id LIKE ?", (like,)).fetchone()
            out[f"{name}_rows"] = rows
            out[f"{name}_repeats"] = tries - rows
    return out
