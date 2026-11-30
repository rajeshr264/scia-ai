# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The seven tools named in config/rules.yaml, and the registry the guard takes.

Each tool returns every column of its table. The guard removes fields (R4).
Spec: docs/specs/tools.md.
"""

import sqlite3
from collections.abc import Mapping

from scia.guard.guard import ToolFn


def _rows(conn: sqlite3.Connection, sql: str, patient_id: str) -> list[dict[str, object]]:
    """Run sql with patient_id as its one parameter; return each row as a dict."""
    # 1a. Run conn.execute(sql, (patient_id,)). Keep the cursor.
    cursor = conn.execute(sql, (patient_id,))
    # 1b. Get the column names from cursor.description (the first item of each entry).
    #     Don't set conn.row_factory: a tool must not change the connection.
    names = [column[0] for column in cursor.description]
    # 1c. Return one dict per row: zip the names with the row's values.
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def get_demographics(conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
    """The patient's row from patients, SSN included. [] if there is no such patient."""
    # 2a. SELECT * FROM patients WHERE Id = ?, through _rows.
    return _rows(conn, "SELECT * FROM patients WHERE Id = ?", patient_id)


def get_vitals(conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
    """observations with CATEGORY 'vital-signs', newest DATE first."""
    # 3a. SELECT * FROM observations WHERE PATIENT = ? AND CATEGORY = 'vital-signs'
    #     ORDER BY DATE DESC, CODE.
    return _rows(
        conn,
        "SELECT * FROM observations WHERE PATIENT = ? AND CATEGORY = 'vital-signs' "
        "ORDER BY DATE DESC, CODE",
        patient_id,
    )


def get_medications(conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
    """medications, newest START first."""
    # 4a. SELECT * FROM medications WHERE PATIENT = ? ORDER BY START DESC, CODE.
    return _rows(
        conn,
        "SELECT * FROM medications WHERE PATIENT = ? ORDER BY START DESC, CODE",
        patient_id,
    )


def get_allergies(conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
    """allergies, newest START first."""
    # 5a. Same shape as 4a, on allergies.
    return _rows(
        conn,
        "SELECT * FROM allergies WHERE PATIENT = ? ORDER BY START DESC, CODE",
        patient_id,
    )


def get_diagnoses(conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
    """conditions, newest START first."""
    # 6a. Same shape as 4a, on conditions.
    return _rows(
        conn,
        "SELECT * FROM conditions WHERE PATIENT = ? ORDER BY START DESC, CODE",
        patient_id,
    )


def get_visits(conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
    """encounters, newest START first."""
    # 7a. Same shape as 4a, on encounters.
    return _rows(
        conn,
        "SELECT * FROM encounters WHERE PATIENT = ? ORDER BY START DESC, CODE",
        patient_id,
    )


def get_billing(conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
    """encounters, newest START first. Same rows as get_visits; the rules give other fields."""
    # 8a. Same query as 7a. The rules file, not this code, decides which fields billing gets.
    return _rows(
        conn,
        "SELECT * FROM encounters WHERE PATIENT = ? ORDER BY START DESC, CODE",
        patient_id,
    )


# 9a. Fill in one entry per tool: the tool's name as a string -> the function.
#     The names must match config/rules.yaml exactly.
TOOLS: Mapping[str, ToolFn] = {
      "get_demographics": get_demographics,
      "get_vitals": get_vitals,
      "get_medications": get_medications,
      "get_allergies": get_allergies,
      "get_diagnoses": get_diagnoses,
      "get_visits": get_visits,
      "get_billing": get_billing,
  }
