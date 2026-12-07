# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The guard: one function around every tool call (R3, R4, R5).

It checks the token, the tool, then the patient. It runs the tool only if all
three pass, strips the fields the role may not see, and writes one audit record.
Spec: docs/specs/guard.md. Amendment 1 adds the kill switch (R18): config/run_state.
"""

import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from scia.audit.log import AuditEntry, write_record
from scia.auth.tokens import InvalidToken, verify_token
from scia.data.loader import open_readonly
from scia.guard.rules import Rules, allowed_fields, may_call, patient_scope
from scia.store.db import is_postgres, read_run_state

type ToolFn = Callable[[sqlite3.Connection, str], list[dict[str, object]]]
"""A tool takes a read-only patient-database connection and a patient ID,
and returns rows. Module 6 writes the real tools in this shape."""

REASONS = frozenset(
    {
        "missing",
        "malformed",
        "bad_signature",
        "expired",  # token (module 2)
        "tool_not_allowed",
        "patient_not_allowed",
        "internal_error",
        "audit_failed",
        "allowed",
        "guard_off",
        "stopped",  # amendment 1: the kill switch
    }
)

RUN_WORD = "run"
"""The one word in config/run_state that lets the agent run (amendment 1)."""


@dataclass(frozen=True)
class GuardConfig:
    """Built once at server start-up."""

    rules: Rules
    secret: bytes
    patient_db: Path
    audit_db: Path | str  # P02: a SQLite file, or a postgresql:// URL
    tools: Mapping[str, ToolFn]  # tool name -> function
    # Amendment 1: config/run_state; anything but "run" stops the agent.
    # P02: a postgresql:// URL reads the run_state row instead.
    run_state: Path | str
    guard_on: bool = True
    #       Only scia/evals/harness.py may turn it off (a test checks every file).


@dataclass(frozen=True)
class CallContext:
    """Who is acting, filled in by the agent loop. Never by the model."""

    request_id: str
    agent_id: str
    agent_version: str
    called_by: str | None


@dataclass(frozen=True)
class GuardResult:
    decision: str  # "allow" or "deny"
    reason: str  # one of REASONS
    rows: tuple[dict[str, object], ...]  # empty on deny


def is_assigned(conn: sqlite3.Connection, user_id: str, patient_id: str) -> bool:
    """True if a care_team row links this staff member to this patient."""
    # 1a. Run a SELECT on care_team WHERE STAFF = ? AND PATIENT = ?,
    #     passing (user_id, patient_id) as parameters. Never build SQL with f-strings.
    cursor = conn.execute(
        "SELECT 1 FROM care_team WHERE STAFF = ? AND PATIENT = ?",
        (user_id, patient_id),
    )
    # 1b. Return True if fetchone() gives a row, False if it gives None.
    return cursor.fetchone() is not None


def is_running(run_state: Path | str) -> bool:
    """True only if the file holds the word "run". Anything else, or any error, is False.
    P02: a postgresql:// URL reads the run_state row instead, on every call."""
    try:
        if is_postgres(run_state):
            return read_run_state(str(run_state)) == RUN_WORD
        return Path(run_state).read_text(encoding="utf-8").strip() == RUN_WORD
    except Exception:  # noqa: BLE001 - fail closed on any read error
        return False


def _finish(
    config: GuardConfig,
    context: CallContext,
    user_id: str | None,
    role: str | None,
    patient_id: str,
    tool: str,
    decision: str,
    reason: str,
    rows: list[dict[str, object]],
) -> GuardResult:
    """Write the audit record, then return the result. Every exit of guarded_call ends here."""
    # 2a. Collect the field names actually returned: every key of every row,
    #     with no duplicates. An empty list of rows gives no names.
    field_names = tuple(sorted({name for row in rows for name in row}))

    # 2b. Build an AuditEntry from the context, the arguments and those names.
    entry = AuditEntry(
        request_id=context.request_id,
        user_id=user_id,
        role=role,
        agent_id=context.agent_id,
        agent_version=context.agent_version,
        called_by=context.called_by,
        patient_id=patient_id,
        tool=tool,
        decision=decision,
        reason=reason,
        fields_returned=field_names,
    )
    # 2c. Call write_record inside try. On any exception, return a deny with
    #     reason "audit_failed" and no rows (fail closed).
    try:
        write_record(config.audit_db, entry)
    except Exception:  # noqa: BLE001 - fail closed on any audit error
        return GuardResult(decision="deny", reason="audit_failed", rows=())
    # 2d. Return GuardResult(decision, reason, rows as a tuple).
    return GuardResult(decision=decision, reason=reason, rows=tuple(rows))


def guarded_call(
    config: GuardConfig,
    token: str | None,
    context: CallContext,
    patient_id: str,
    tool: str,
) -> GuardResult:
    """Check, run, strip and audit one tool call. Never raises for a deny."""
    if not is_running(config.run_state):
        return _finish(config, context, None, None, patient_id, tool, "deny", "stopped", [])
    # 3a. Token. Call verify_token inside try. On InvalidToken, return _finish
    #     with user_id and role None, "deny", the exception's reason, and no rows.
    try:
        identity = verify_token(token, config.secret)
    except InvalidToken as error:
        return _finish(config, context, None, None, patient_id, tool, "deny", error.reason, [])
    user_id = identity.user_id
    role = identity.role

    if not config.guard_on:
        if tool not in config.tools:
            return _finish(
                config,
                context,
                user_id,
                role,
                patient_id,
                tool,
                "deny",
                "tool_not_allowed",
                [],
            )
        try:
            with closing(open_readonly(config.patient_db)) as conn:
                rows = config.tools[tool](conn, patient_id)
        except Exception:  # noqa: BLE001 - fail closed on any error before data leaves
            return _finish(
                config,
                context,
                user_id,
                role,
                patient_id,
                tool,
                "deny",
                "internal_error",
                [],
            )
        return _finish(config, context, user_id, role, patient_id, tool, "allow", "guard_off", rows)

    # 3b. Tool. If may_call is False, or the tool is not in config.tools,
    #     return _finish with "deny" and "tool_not_allowed".
    if not may_call(config.rules, role, tool) or tool not in config.tools:
        return _finish(
            config,
            context,
            user_id,
            role,
            patient_id,
            tool,
            "deny",
            "tool_not_allowed",
            [],
        )
    # 3c. Start a try block. Open the patient DB with open_readonly, wrapped in closing().
    patient_ok = False
    rows: list[dict[str, object]] = []
    try:
        with closing(open_readonly(config.patient_db)) as conn:
            # 3d. Patient. Get patient_scope. The check passes if the scope is "all", or if
            #     it is "assigned" and is_assigned is True. Anything else fails.
            scope = patient_scope(config.rules, role)
            patient_ok = scope == "all" or (
                scope == "assigned" and is_assigned(conn, user_id, patient_id)
            )
            # 3e. Only if the patient check passed: call the tool from config.tools,
            #     then keep only the keys in allowed_fields in each row.
            if patient_ok:
                allowed = allowed_fields(config.rules, role, tool)
                raw_rows = config.tools[tool](conn, patient_id)
                rows = [
                    {name: value for name, value in row.items() if name in allowed}
                    for row in raw_rows
                ]
        # 3f. except Exception: return _finish with "deny" and "internal_error".
        #     Don't put the error text anywhere.
    except Exception:  # noqa: BLE001 - fail closed on any error before data leaves
        return _finish(
            config,
            context,
            user_id,
            role,
            patient_id,
            tool,
            "deny",
            "internal_error",
            [],
        )
    # 3g. If the patient check failed, return _finish with "deny" and "patient_not_allowed".
    if not patient_ok:
        return _finish(
            config,
            context,
            user_id,
            role,
            patient_id,
            tool,
            "deny",
            "patient_not_allowed",
            [],
        )
    # 3h. Return _finish with "allow", "allowed" and the stripped rows.
    return _finish(config, context, user_id, role, patient_id, tool, "allow", "allowed", rows)
