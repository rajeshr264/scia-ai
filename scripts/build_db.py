# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Rebuild data/scia.db from the CSV files in data/case_patients/ and data/staff/.

Deletes any existing database file first, so every run gives the same result.

Usage:
    uv run python scripts/build_db.py

Specs: docs/specs/data-loader.md, docs/specs/staff-and-care-team.md,
docs/specs/data-loader-extension.md.

Containers E2 change 1 (docs/specs/containerize-e2-dockerfile.md): the output path comes
from SCIA_PATIENT_DB when that is set and not empty, so the build Job can write to the
patients volume (hints B1a-B1b in db_path_from_env, B1c-B1e in main).
"""
import os
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path

from scia.data.loader import build_db, open_readonly

ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = ROOT / "data" / "case_patients"
DB_PATH = ROOT / "data" / "scia.db"
STAFF_DIR = ROOT / "data" / "staff"
PATIENT_DB_VAR = "SCIA_PATIENT_DB"  # E2 change 1: the same variable the web app reads

# E6a. Every table build_db makes, in load order.
TABLES = (
    "patients", "encounters", "observations", "conditions",
    "medications", "allergies", "staff", "care_team",
)


def db_path_from_env(environ: Mapping[str, str]) -> Path:
    """Where to write scia.db: SCIA_PATIENT_DB when set and not empty, else DB_PATH."""
    # B1a. value = environ.get(PATIENT_DB_VAR, ""). An empty value counts as unset.
    value = environ.get(PATIENT_DB_VAR, "")
    # B1b. Return Path(value) if it is set, else DB_PATH. Read DB_PATH here, inside the
    #      function, not into a default argument: the tests move it into tmp_path.
    return Path(value) if value else DB_PATH  # "" is falsy, so empty counts as unset


def main() -> None:
    # B1c. First line: db_path = db_path_from_env(os.environ). Use db_path in place of
    #      DB_PATH in every line below (build_db, open_readonly and the print).
    db_path = db_path_from_env(os.environ)
    # B1d. Before build_db: make db_path's parent folder if it is missing
    #      (mkdir with parents and exist_ok, as init_audit_db does).
    db_path.parent.mkdir(parents=True, exist_ok=True)
    build_db(CSV_DIR, db_path, STAFF_DIR)
    # E6a. Count the rows in each table. closing() closes the connection at the end.
    with closing(open_readonly(db_path)) as conn:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in TABLES
        }
    # E6a. One line, e.g. "Built ...: 4 patients, 10 encounters, ..., 7 care_team"
    summary = ", ".join(f"{count} {table}" for table, count in counts.items())
    # B1e. The print names db_path, the file actually written.
    print(f"Built {db_path}: {summary}")

if __name__ == "__main__":
    main()
