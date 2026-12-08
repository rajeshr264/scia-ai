"""Bake-off B1, option (b): SCM triage on a plain worker and a Postgres job table.

Built the way a careful engineer would, not as a straw man:
- one job row per step; a worker claims it with FOR UPDATE SKIP LOCKED and a lease;
- leases expire: a sweeper hands an expired job to another worker (a crashed or cut-off pod);
- every completion is fenced by (lease owner, attempt): a worker that lost its lease cannot
  move the case on, so a late reply is thrown away;
- retries with backoff (model steps 3 attempts, 1 s then 2 s; clinical steps 20 attempts,
  1 s doubling to 30 s), the same policies as option (a);
- the record write and every notice carry the same idempotency keys as option (a), and the
  next step is enqueued in the same transaction that finishes this one;
- the human wait is three due times on the case row and a sweeper that fires them;
- the model's text and quotes are sealed with AES-GCM at rest, like option (a)'s codec.

The step code itself (load_case, llm_triage, ... record_close) is SCIA's own, shared with
option (a): see steps.py."""

import base64
import json
import os
from dataclasses import asdict
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from scia.store.db import INIT_LOCK, Connection, connect
from scia.triage.model import LABELS, CaseOutcome, CaseSettings
from scia.triage.rules import rule_screen

SWEEP_LOCK = 7_310_101
LLM, CLINICAL = "llm", "clinical"
STEP_QUEUE = {"llm_triage": LLM, "llm_parse": LLM}
LLM_ATTEMPTS, CLINICAL_ATTEMPTS = 3, 20
CLINICAL_LEASE_S = 30.0       # option (a): start_to_close 30 s
LLM_MAX_S = 60.0              # option (a): start_to_close 60 s; the lease is the heartbeat

SCHEMA = """
CREATE TABLE IF NOT EXISTS b1_cases (
    workflow_id      TEXT PRIMARY KEY,
    case_id          TEXT NOT NULL,
    run_date         TEXT NOT NULL,
    settings         JSONB NOT NULL,
    stage            TEXT NOT NULL,
    facts            JSONB,
    usage            JSONB NOT NULL DEFAULT '{"calls":0,"in":0,"out":0,"cost":0.0}',
    route            TEXT,
    label            TEXT,
    reasons          JSONB NOT NULL DEFAULT '[]',
    sealed           TEXT,
    model_label      TEXT,
    parse_ok         BOOLEAN,
    stop_reason      TEXT,
    failed_step      TEXT,
    failed_attempts  INTEGER NOT NULL DEFAULT 0,
    review_status    TEXT NOT NULL DEFAULT 'starting',
    escalation_level INTEGER NOT NULL DEFAULT 0,
    started_at       TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    notified_at      TIMESTAMPTZ,
    reminder_at      TIMESTAMPTZ,
    escalate_at      TIMESTAMPTZ,
    deadline_at      TIMESTAMPTZ,
    reminder_sent    BOOLEAN NOT NULL DEFAULT false,
    escalation_sent  BOOLEAN NOT NULL DEFAULT false,
    review           JSONB,
    reviewed_at      TIMESTAMPTZ,
    closed_at        TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS b1_jobs (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workflow_id  TEXT NOT NULL REFERENCES b1_cases (workflow_id),
    step         TEXT NOT NULL,
    kind         TEXT NOT NULL DEFAULT '',
    queue        TEXT NOT NULL,
    state        TEXT NOT NULL CHECK (state IN ('ready', 'leased', 'done', 'failed')),
    attempt      INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL,
    run_after    TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    lease_owner  TEXT,
    lease_until  TIMESTAMPTZ,
    leased_at    TIMESTAMPTZ,
    last_error   TEXT,
    UNIQUE (workflow_id, step, kind)
);
CREATE INDEX IF NOT EXISTS b1_jobs_ready ON b1_jobs (queue, state, run_after);
CREATE TABLE IF NOT EXISTS b1_attempts (
    job_id     BIGINT NOT NULL,
    attempt    INTEGER NOT NULL,
    pod        TEXT NOT NULL,
    build      TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at   TIMESTAMPTZ,
    outcome    TEXT,
    error_type TEXT,
    PRIMARY KEY (job_id, attempt)
);
CREATE TABLE IF NOT EXISTS b1_workers (
    pod     TEXT PRIMARY KEY,
    queue   TEXT NOT NULL,
    build   TEXT NOT NULL,
    seen_at TIMESTAMPTZ NOT NULL
);
"""


def init_tables(url: str) -> None:
    with connect(url) as conn:
        conn.execute(f"SELECT pg_advisory_xact_lock({INIT_LOCK})")
        conn.execute(SCHEMA)
        conn.commit()


# --- sealing model text at rest (option (a) has the payload codec) -------------------------

class Sealer:
    def __init__(self, key_b64: str) -> None:
        self.aead = AESGCM(base64.b64decode(key_b64))

    def seal(self, value: Any) -> str:
        nonce = os.urandom(12)
        data = self.aead.encrypt(nonce, json.dumps(value).encode(), None)
        return base64.b64encode(nonce + data).decode()

    def open(self, text: str | None) -> Any:
        if not text:
            return {}
        raw = base64.b64decode(text)
        return json.loads(self.aead.decrypt(raw[:12], raw[12:], None))


# --- starting a case and reviewing it ----------------------------------------------------

def enqueue(conn: Connection, wid: str, step: str, kind: str = "") -> None:
    """One job per (case, step, kind): enqueueing twice is a no-op."""
    queue = STEP_QUEUE.get(step, CLINICAL)
    conn.execute("INSERT INTO b1_jobs (workflow_id, step, kind, queue, state, max_attempts)"
                 " VALUES (?, ?, ?, ?, 'ready', ?) ON CONFLICT DO NOTHING",
                 (wid, step, kind, queue, LLM_ATTEMPTS if queue == LLM else CLINICAL_ATTEMPTS))


def start_case(url: str, wid: str, case_id: str, run_date: str,
               settings: CaseSettings) -> bool:
    """False if this workflow ID exists already (option (a): REJECT_DUPLICATE)."""
    with connect(url) as conn:
        row = conn.execute(
            "INSERT INTO b1_cases (workflow_id, case_id, run_date, settings, stage)"
            " VALUES (?, ?, ?, ?, 'running') ON CONFLICT DO NOTHING RETURNING workflow_id",
            (wid, case_id, run_date, json.dumps(asdict(settings)))).fetchone()
        if row:
            enqueue(conn, wid, "load_case")
        conn.commit()
        return row is not None


class ReviewRefused(ValueError):
    pass


def review(url: str, wid: str, reviewer: str, decision: str, label: str | None = None,
           reason: str | None = None) -> str:
    """Option (a)'s Update and validator: one review, by an assigned reviewer, only while
    the case waits. The row lock makes the review and the deadline sweep take turns."""
    with connect(url) as conn:
        row = conn.execute("SELECT stage, facts FROM b1_cases WHERE workflow_id = ?"
                           " FOR UPDATE", (wid,)).fetchone()
        if row is None or row[0] != "awaiting_review":
            conn.raw.rollback()
            raise ReviewRefused(f"case is not awaiting review ({row[0] if row else 'none'})")
        facts = row[1]
        if reviewer not in (facts["hospitalist"], facts["lead_hospitalist"]):
            conn.raw.rollback()
            raise ReviewRefused("reviewer is not assigned to this case")
        if decision not in ("confirm", "override") or (
                decision == "override" and (label not in LABELS or not reason)):
            conn.raw.rollback()
            raise ReviewRefused("decision must be confirm, or override with label and reason")
        conn.execute("UPDATE b1_cases SET stage = 'closing', review_status = 'reviewed',"
                     " review = ?, reviewed_at = clock_timestamp() WHERE workflow_id = ?",
                     (json.dumps({"reviewer": reviewer, "decision": decision,
                                  "label": label}), wid))
        enqueue(conn, wid, "record_close")
        conn.commit()
        return "recorded"


# --- claiming, fencing, finishing --------------------------------------------------------

def claim(url: str, queue: str, pod: str, build: str) -> dict[str, Any] | None:
    lease = CLINICAL_LEASE_S if queue == CLINICAL else None
    with connect(url) as conn:
        row = conn.execute(
            "UPDATE b1_jobs SET state = 'leased', attempt = attempt + 1, lease_owner = ?,"
            " leased_at = clock_timestamp(), lease_until = clock_timestamp()"
            " + make_interval(secs => COALESCE(?, (SELECT (settings->>'llm_heartbeat_s')"
            "::float FROM b1_cases c WHERE c.workflow_id = b1_jobs.workflow_id)))"
            " WHERE id = (SELECT id FROM b1_jobs WHERE queue = ? AND state = 'ready'"
            " AND run_after <= clock_timestamp() ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1)"
            " RETURNING id, workflow_id, step, kind, attempt", (pod, lease, queue)).fetchone()
        if row:
            conn.execute("INSERT INTO b1_attempts (job_id, attempt, pod, build, started_at)"
                         " VALUES (?, ?, ?, ?, clock_timestamp())", (row[0], row[4], pod, build))
        conn.commit()
    if row is None:
        return None
    return dict(zip(("id", "workflow_id", "step", "kind", "attempt"), row, strict=True))


def extend_lease(url: str, job: dict[str, Any], pod: str, seconds: float) -> bool:
    """A model step's heartbeat. Never past LLM_MAX_S from the claim (start_to_close)."""
    with connect(url) as conn:
        row = conn.execute(
            "UPDATE b1_jobs SET lease_until = LEAST(clock_timestamp() + make_interval(secs"
            " => ?), leased_at + make_interval(secs => ?)) WHERE id = ? AND lease_owner = ?"
            " AND attempt = ? AND state = 'leased' RETURNING id",
            (seconds, LLM_MAX_S, job["id"], pod, job["attempt"])).fetchone()
        conn.commit()
    return row is not None


def _fence(conn: Connection, job: dict[str, Any], pod: str, state: str,
           run_after_s: float = 0.0, error: str | None = None) -> bool:
    row = conn.execute(
        "UPDATE b1_jobs SET state = ?, lease_owner = NULL, last_error = ?, run_after ="
        " clock_timestamp() + make_interval(secs => ?) WHERE id = ? AND lease_owner = ?"
        " AND attempt = ? AND state = 'leased' RETURNING id",
        (state, error, run_after_s, job["id"], pod, job["attempt"])).fetchone()
    return row is not None


def _attempt_end(conn: Connection, job: dict[str, Any], outcome: str,
                 error: str | None = None) -> None:
    conn.execute("UPDATE b1_attempts SET ended_at = clock_timestamp(), outcome = ?,"
                 " error_type = ? WHERE job_id = ? AND attempt = ? AND ended_at IS NULL",
                 (outcome, error, job["id"], job["attempt"]))


def finish(url: str, job: dict[str, Any], pod: str, result: Any, sealer: Sealer) -> bool:
    """Close the job and move the case on, in one transaction. False: the lease was lost
    (expired and handed on), so this result is thrown away."""
    with connect(url) as conn:
        if not _fence(conn, job, pod, "done"):
            conn.raw.rollback()
            with connect(url) as c2:
                _attempt_end(c2, job, "lease_lost")
                c2.commit()
            return False
        _attempt_end(conn, job, "ok")
        case = _lock_case(conn, job["workflow_id"])
        advance(conn, case, job["step"], job["kind"], result, sealer)
        conn.commit()
        return True


def backoff_s(queue: str, attempt: int) -> float:
    return 2.0 ** (attempt - 1) if queue == LLM else min(2.0 ** (attempt - 1), 30.0)


def fail(url: str, job: dict[str, Any], pod: str, error: str, retryable: bool,
         queue: str, sealer: Sealer) -> None:
    with connect(url) as conn:
        give_up = not retryable or job["attempt"] >= _max(queue)
        if not _fence(conn, job, pod, "failed" if give_up else "ready",
                      0.0 if give_up else backoff_s(queue, job["attempt"]), error):
            conn.raw.rollback()
            return
        _attempt_end(conn, job, "error", error)
        if give_up:
            gave_up(conn, _lock_case(conn, job["workflow_id"]), job, error)
        conn.commit()


def _max(queue: str) -> int:
    return LLM_ATTEMPTS if queue == LLM else CLINICAL_ATTEMPTS


def _lock_case(conn: Connection, wid: str) -> dict[str, Any]:
    return conn.fetch_dicts("SELECT * FROM b1_cases WHERE workflow_id = ? FOR UPDATE",
                            (wid,))[0]


# --- the case's steps, in order (option (a)'s workflow code, as data changes) ------------

def _set(conn: Connection, wid: str, **cols: Any) -> None:
    names = ", ".join(f"{k} = ?" for k in cols)
    values = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in cols.values()]
    conn.execute(f"UPDATE b1_cases SET {names} WHERE workflow_id = ?", (*values, wid))


def _add_usage(case: dict[str, Any], r: Any) -> dict[str, Any]:
    u = dict(case["usage"])
    u["calls"] += 1
    u["in"] += r.input_tokens
    u["out"] += r.output_tokens
    u["cost"] += r.cost_usd
    return u


def advance(conn: Connection, case: dict[str, Any], step: str, kind: str, r: Any,
            sealer: Sealer) -> None:
    wid = case["workflow_id"]
    settings = case["settings"]
    if step == "load_case":
        facts = asdict(r)
        rule = rule_screen(r)
        if rule:  # no model call, no notice, no review
            _set(conn, wid, facts=facts, route=f"rule:{rule}", label="Negative",
                 model_label="Negative", review_status="closed_by_rule")
            enqueue(conn, wid, "write_result", "result")
        else:
            _set(conn, wid, facts=facts, route="model", label="Maybe")
            enqueue(conn, wid, "llm_triage")
    elif step == "llm_triage":
        usage = _add_usage(case, r)
        if usage["cost"] >= settings["cost_limit_usd"]:
            _set(conn, wid, usage=usage, stop_reason="cost_limit")
            enqueue(conn, wid, "check_output")
        else:
            _set(conn, wid, usage=usage, sealed=sealer.seal({"triage_text": r.text}))
            enqueue(conn, wid, "llm_parse")
    elif step == "llm_parse":
        _set(conn, wid, usage=_add_usage(case, r), label=r.label, reasons=r.reasons,
             parse_ok=r.parse_ok, sealed=sealer.seal({"quotes": r.quotes}))
        enqueue(conn, wid, "check_output")
    elif step == "check_output":
        cols: dict[str, Any] = {"label": r.label, "reasons": r.reasons,
                                "model_label": r.label, "sealed": None}
        if r.guard_blocked:
            cols["stop_reason"] = "guard_blocked"
        _set(conn, wid, **cols)
        enqueue(conn, wid, "write_result", "result")
    elif step == "write_result":
        if (case["route"] or "").startswith("rule:"):
            _set(conn, wid, stage="closing")
            enqueue(conn, wid, "record_close")
        else:
            enqueue(conn, wid, "notify", "new")
    elif step == "notify" and kind == "new":
        conn.execute(
            "UPDATE b1_cases SET stage = 'awaiting_review', review_status = 'awaiting_review',"
            " notified_at = clock_timestamp(),"
            " reminder_at = started_at + make_interval(secs => ?),"
            " escalate_at = started_at + make_interval(secs => ?),"
            " deadline_at = started_at + make_interval(secs => ?) WHERE workflow_id = ?",
            (settings["reminder_after_s"], settings["escalate_after_s"],
             settings["deadline_after_s"], wid))
    elif step == "notify":
        _set(conn, wid, **{f"{kind}_sent": True})
    elif step == "record_close":
        _set(conn, wid, stage="closed")
        conn.execute("UPDATE b1_cases SET closed_at = clock_timestamp() WHERE workflow_id = ?",
                     (wid,))


def gave_up(conn: Connection, case: dict[str, Any], job: dict[str, Any], error: str) -> None:
    """Retries used up. A model step: a person decides (label Maybe), as in option (a). A
    clinical step that fails 20 times: the case stops, as a failed workflow would."""
    wid = case["workflow_id"]
    if job["step"] in STEP_QUEUE:
        spend_cap = error == "SpendCapReached"
        _set(conn, wid, failed_step=job["step"], label="Maybe", reasons=[],
             failed_attempts=1 if spend_cap else LLM_ATTEMPTS,
             stop_reason="spend_cap" if spend_cap else "model_unavailable")
        enqueue(conn, wid, "check_output")
    else:
        _set(conn, wid, stage="failed")


def outcome(case: dict[str, Any]) -> CaseOutcome:
    review = case["review"] or {}
    model_label = case["model_label"] or case["label"]
    final = review.get("label") if review.get("decision") == "override" else model_label
    seconds = None
    if case["reviewed_at"] and case["notified_at"]:
        seconds = (case["reviewed_at"] - case["notified_at"]).total_seconds()
    u = case["usage"]
    return CaseOutcome(
        case_id=case["case_id"], workflow_id=case["workflow_id"], run_date=case["run_date"],
        route=case["route"], model_label=model_label, final_label=final or model_label,
        review_status=case["review_status"], reviewer=review.get("reviewer"),
        escalation_level=case["escalation_level"], model_calls=int(u["calls"]),
        input_tokens=int(u["in"]), output_tokens=int(u["out"]),
        cost_usd=round(float(u["cost"]), 8), seconds_to_review=seconds,
        failed_step=case["failed_step"], failed_attempts=case["failed_attempts"],
        stop_reason=case["stop_reason"], parse_ok=case["parse_ok"])


# --- the sweeper: expired leases and the human wait --------------------------------------

def sweep(url: str) -> None:
    """One pass, by one pod at a time (try-lock: a busy sweeper is skipped, not queued)."""
    with connect(url) as conn:
        got = conn.execute(f"SELECT pg_try_advisory_xact_lock({SWEEP_LOCK})").fetchone()[0]
        if not got:
            conn.raw.rollback()
            return
        expired = conn.fetch_dicts(
            "SELECT id, workflow_id, step, kind, attempt, queue, max_attempts FROM b1_jobs"
            " WHERE state = 'leased' AND lease_until < clock_timestamp() FOR UPDATE")
        for job in expired:  # a crashed or cut-off worker: hand the job on, with backoff
            give_up = job["attempt"] >= job["max_attempts"]
            conn.execute(
                "UPDATE b1_jobs SET state = ?, lease_owner = NULL, last_error = 'lease_expired',"
                " run_after = clock_timestamp() + make_interval(secs => ?) WHERE id = ?",
                ("failed" if give_up else "ready",
                 0.0 if give_up else backoff_s(job["queue"], job["attempt"]), job["id"]))
            _attempt_end(conn, job, "lease_expired", "timeout")
            if give_up:
                gave_up(conn, _lock_case(conn, job["workflow_id"]), job, "timeout")
        for case in conn.fetch_dicts(
                "SELECT workflow_id, reminder_at, escalate_at, deadline_at, reminder_sent,"
                " escalation_sent, facts FROM b1_cases WHERE stage = 'awaiting_review'"
                " AND reminder_at <= clock_timestamp() FOR UPDATE SKIP LOCKED"):
            wid = case["workflow_id"]
            enqueue(conn, wid, "notify", "reminder")
            due = conn.execute("SELECT clock_timestamp() >= ?, clock_timestamp() >= ?",
                               (case["escalate_at"], case["deadline_at"])).fetchone()
            if case["reminder_sent"] and due[0]:
                conn.execute("UPDATE b1_cases SET escalation_level = 1 WHERE workflow_id = ?",
                             (wid,))
                enqueue(conn, wid, "notify", "escalation")
            if case["escalation_sent"] and due[1]:
                conn.execute("UPDATE b1_cases SET stage = 'closing', review_status ="
                             " 'not_reviewed' WHERE workflow_id = ?", (wid,))
                enqueue(conn, wid, "record_close")
        conn.commit()


def worker_seen(url: str, pod: str, queue: str, build: str) -> None:
    with connect(url) as conn:
        conn.execute("INSERT INTO b1_workers (pod, queue, build, seen_at) VALUES"
                     " (?, ?, ?, clock_timestamp()) ON CONFLICT (pod) DO UPDATE SET"
                     " queue = EXCLUDED.queue, build = EXCLUDED.build, seen_at = EXCLUDED.seen_at",
                     (pod, queue, build))
        conn.commit()
