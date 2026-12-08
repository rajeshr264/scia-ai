"""Fault hooks in worker code (P07, simulation spec rules 3 to 6). Off unless SCIA_FAULTS=1.

The simulator writes one row per planned fault into sim_faults. A hook at a named point in
an Activity looks for a row that matches the workflow, step, point and attempt, so every
fault fires on an event (a model call, a reply, a committed write), never on the clock.

Actions:
  kill        arm the row with this pod's name, then wait: the simulator sends SIGKILL to the
              container. If nothing kills it within KILL_WAIT_S, the row is marked missed.
  partition   arm, then wait until the simulator has cut this pod's network and released it.
  rate_limit  the model call raises a rate-limit error (one row per attempt).
  outage      every model call raises "unavailable" while the row (workflow '*') is open.
  bad_output  the model's reply is replaced by text that is not JSON.
  quote_field the triage reply quotes a case field named in param.
  hold        wait param seconds, then go on (postgres-down: every write waits while the
              simulator stops Postgres, so every write meets the outage).

With SCIA_FAULTS=1 each model call also writes a start and an end row to sim_events, so the
simulator can measure how many calls ran at once. No patient text is ever written here.
"""

import logging
import os
import socket
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from scia.store.db import INIT_LOCK, Target, connect, is_postgres

FAULTS_VAR = "SCIA_FAULTS"
KILL_WAIT_S = 90.0
log = logging.getLogger("scia.sim.faults")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sim_faults (
    fault_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, workflow_id TEXT NOT NULL,
    step TEXT NOT NULL, point TEXT NOT NULL, attempt INTEGER NOT NULL, action TEXT NOT NULL,
    param TEXT NOT NULL DEFAULT '', armed_at TEXT, armed_by TEXT, released_at TEXT,
    done_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS sim_events (
    workflow_id TEXT NOT NULL, step TEXT NOT NULL, attempt INTEGER NOT NULL,
    pod TEXT NOT NULL, event TEXT NOT NULL, at TEXT NOT NULL);
"""
ONE_SHOT = {"kill", "partition", "rate_limit", "bad_output", "quote_field", "hold"}


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def init_sim_tables(target: Target) -> None:
    with connect(target) as conn:
        if is_postgres(target):
            conn.execute(f"SELECT pg_advisory_xact_lock({INIT_LOCK})")
            conn.execute(SCHEMA)
        else:
            conn.raw.executescript(SCHEMA)
        conn.commit()


@dataclass(frozen=True)
class Fault:
    fault_id: str
    action: str
    param: str


class Faults:
    """The worker side. A disabled instance does nothing and touches no table."""

    def __init__(self, target: Target | None, enabled: bool, pod: str | None = None) -> None:
        self.target = target
        self.enabled = enabled and target is not None
        self.pod = pod or socket.gethostname()
        if self.enabled:
            init_sim_tables(target)  # type: ignore[arg-type]

    @classmethod
    def from_env(cls, target: Target, environ: Mapping[str, str]) -> Faults:
        return cls(target, environ.get(FAULTS_VAR) == "1", environ.get("HOSTNAME"))

    def at(self, point: str, workflow_id: str, step: str, attempt: int) -> Fault | None:
        """The fault planned for this event, or None. kill and partition wait here."""
        if not self.enabled:
            return None
        try:
            fault = self._find(point, workflow_id, step, attempt)
        except Exception:  # noqa: BLE001 - the store may be down (postgres-down): no fault
            log.warning("fault table unreadable; no fault applied", extra={"step": step})
            return None
        if fault is None:
            return None
        if fault.action in ("kill", "partition"):
            self._wait_for_simulator(fault)
            return None
        if fault.action == "hold":
            time.sleep(float(fault.param or 0))
            return None
        return fault

    def _find(self, point: str, workflow_id: str, step: str, attempt: int) -> Fault | None:
        with connect(self.target) as conn:  # type: ignore[arg-type]
            row = conn.execute(
                "SELECT fault_id, action, param FROM sim_faults WHERE point = ?"
                " AND (workflow_id = ? OR workflow_id = '*') AND (step = ? OR step = '*')"
                " AND (attempt = ? OR attempt = 0) AND done_at IS NULL"
                " ORDER BY fault_id LIMIT 1", (point, workflow_id, step, attempt)).fetchone()
            if row is None:
                return None
            fault = Fault(*row)
            if fault.action in ONE_SHOT:  # fires once; the retry finds nothing
                conn.execute("UPDATE sim_faults SET armed_at = ?, armed_by = ?, done_at = ?"
                             " WHERE fault_id = ?", (now(), self.pod, now(), fault.fault_id))
                conn.commit()
        return fault

    def _wait_for_simulator(self, fault: Fault) -> None:
        log.warning("fault armed; waiting for the simulator",
                    extra={"step": fault.action, "outcome": fault.fault_id})
        deadline = time.monotonic() + KILL_WAIT_S
        while time.monotonic() < deadline:
            time.sleep(0.5)
            try:
                with connect(self.target) as conn:  # type: ignore[arg-type]
                    released = conn.execute(
                        "SELECT released_at FROM sim_faults WHERE fault_id = ?",
                        (fault.fault_id,)).fetchone()
            except Exception:  # noqa: BLE001, S112 - unreachable store: keep waiting
                continue
            if released and released[0]:
                return
        self._note(fault.fault_id, "missed: not killed in time")

    def _note(self, fault_id: str, note: str) -> None:
        try:
            with connect(self.target) as conn:  # type: ignore[arg-type]
                conn.execute("UPDATE sim_faults SET note = ? WHERE fault_id = ?",
                             (note, fault_id))
                conn.commit()
        except Exception:  # noqa: BLE001 - best effort
            log.warning("could not note fault", extra={"outcome": fault_id})

    def event(self, workflow_id: str, step: str, attempt: int, event: str) -> None:
        """A start or end row for the concurrency count. Best effort; never fails a call."""
        if not self.enabled:
            return
        try:
            with connect(self.target) as conn:  # type: ignore[arg-type]
                conn.execute("INSERT INTO sim_events (workflow_id, step, attempt, pod, event,"
                             " at) VALUES (?, ?, ?, ?, ?, ?)",
                             (workflow_id, step, attempt, self.pod, event, now()))
                conn.commit()
        except Exception:  # noqa: BLE001 - best effort
            log.warning("could not write sim event", extra={"step": step})


def startup_line(environ: Mapping[str, str]) -> str:
    """What the worker logs at start: whether fault hooks are on (simulation spec rule 3)."""
    on = environ.get(FAULTS_VAR) == "1"
    return f"fault hooks {'ON (SCIA_FAULTS=1): drills only' if on else 'off'}"


def env_flag(environ: Mapping[str, str] | None = None) -> bool:
    return (environ or os.environ).get(FAULTS_VAR) == "1"
