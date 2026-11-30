# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Rebuild data/scia.db from the CSV files in data/case_patients/ and data/staff/.

Deletes any existing database file first, so every run gives the same result.

Usage:
    uv run python scripts/build_db.py

Specs: docs/specs/data-loader.md, docs/specs/staff-and-care-team.md,
docs/specs/data-loader-extension.md.
"""
from contextlib import closing
from pathlib import Path

from scia.data.loader import build_db, open_readonly

ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = ROOT / "data" / "case_patients"
DB_PATH = ROOT / "data" / "scia.db"
STAFF_DIR = ROOT / "data" / "staff"

# E6a. Every table build_db makes, in load order.
TABLES = (
    "patients", "encounters", "observations", "conditions",
    "medications", "allergies", "staff", "care_team",
)


def main() -> None:
    build_db(CSV_DIR, DB_PATH, STAFF_DIR)
    # E6a. Count the rows in each table. closing() closes the connection at the end.
    with closing(open_readonly(DB_PATH)) as conn:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in TABLES
        }
    # E6a. One line, e.g. "Built ...: 4 patients, 10 encounters, ..., 7 care_team"
    summary = ", ".join(f"{count} {table}" for table, count in counts.items())
    print(f"Built {DB_PATH}: {summary}")

if __name__ == "__main__":
    main()
