# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Build data/scia.db from Synthea-format CSVs plus the staff CSVs.

Specs: docs/specs/data-loader.md, docs/specs/staff-and-care-team.md,
docs/specs/data-loader-extension.md.
"""

import csv
import sqlite3
from pathlib import Path

# The columns each table loads, in spec order. A CSV column not listed here is
# skipped, so real Synthea files, which have more columns, load unchanged.
# E1a. SSN sits right after BIRTHDATE, where Synthea puts it.
PATIENT_COLUMNS = [
     "Id", "BIRTHDATE", "SSN", "FIRST", "LAST", "GENDER", "ADDRESS", "CITY", "STATE", "ZIP",
 ]
OBSERVATION_COLUMNS = [
    "DATE", "PATIENT", "ENCOUNTER", "CATEGORY", "CODE",
    "DESCRIPTION", "VALUE", "UNITS", "TYPE",
]
STAFF_COLUMNS = ["Id", "NAME", "ROLE"]
CARE_TEAM_COLUMNS = ["STAFF", "PATIENT"]
# E1b. The 11 encounters columns.
ENCOUNTER_COLUMNS = [
      "Id", "START", "STOP", "PATIENT", "ENCOUNTERCLASS", "CODE", "DESCRIPTION",
      "BASE_ENCOUNTER_COST", "TOTAL_CLAIM_COST", "REASONCODE", "REASONDESCRIPTION",
  ]
# E1c. The 6 columns that conditions, medications and allergies share.
CLINICAL_COLUMNS = ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION"]


def _load_csv(conn: sqlite3.Connection, path: Path, table: str, columns: list[str]) -> None:
    """Read path with DictReader and insert its rows into table, in columns order."""
    # E2a. Open path with newline="" and encoding="utf-8", read it with csv.DictReader.
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        # E2b. One tuple per row, values in columns order (the same line as 5c).
        rows = [tuple(row[col] for col in columns) for row in reader]

    # E2c. Build the INSERT from table and columns, with one ? per column,
    #      and run it with executemany. table and columns come from this file,
    #      never from input, so an f-string is safe here; the values still go in as ?.
    names = ", ".join(columns)
    placeholders = ", ".join("?" * len(columns))
    conn.executemany(f"INSERT INTO {table} ({names}) VALUES ({placeholders})", rows)

def build_db(csv_dir: Path, db_path: Path, staff_dir: Path) -> None:
    """Delete db_path if it exists, create all eight tables, load all eight CSVs."""
    # --- 1. Check inputs before touching the old database ---
    # 1a. The two original patient CSV paths, in csv_dir.
    patients_csv = csv_dir / "patients.csv"
    observations_csv = csv_dir / "observations.csv"
    # E3a. The four new patient CSV paths, also in csv_dir.
    encounters_csv = csv_dir / "encounters.csv"
    conditions_csv = csv_dir / "conditions.csv"
    medications_csv = csv_dir / "medications.csv"
    allergies_csv = csv_dir / "allergies.csv"

    # 1b. The two staff CSV paths, in staff_dir.
    staff_csv = staff_dir / "staff.csv"
    care_team_csv = staff_dir / "care_team.csv"

    # 1c. Check all eight files, and name every missing one in a single error.
    #     This runs before step 2, so a missing file never costs the old database.
    required = (
        patients_csv, observations_csv,
        encounters_csv, conditions_csv, medications_csv, allergies_csv,
        staff_csv, care_team_csv,
    )
    missing = [p for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            "Required file(s) not found: " + ", ".join(str(p) for p in missing),
        )

    # --- 2. Start from a clean file ---
    # 2a. Delete db_path if it is there. Path has a one-call way to do this that
    #     does not fail when the file is missing (look at the arguments of unlink).
    db_path.unlink(missing_ok=True)
    # --- 3. Open the connection and turn on foreign keys ---
    # 3a. Open a connection to db_path with sqlite3.connect.
    sqlite3_conn = sqlite3.connect(db_path)

    try:
        # 3b. Run PRAGMA foreign_keys = ON. SQLite ignores FOREIGN KEY clauses without it,
        #     and test_unknown_patient_rejected expects sqlite3.IntegrityError.
        sqlite3_conn.execute("PRAGMA foreign_keys = ON;")
        # 3c. Wrap the rest in try/finally (or contextlib.closing) so the connection
        #     always closes, even when the build fails.
        with sqlite3_conn:

            # --- 4. Create the tables ---
            # 4a. CREATE TABLE patients: Id is TEXT PRIMARY KEY, the other 9 columns are TEXT.
            #     E4a: SSN sits right after BIRTHDATE, matching PATIENT_COLUMNS.
            sqlite3_conn.execute("""
                              CREATE TABLE patients (
                                  Id        TEXT PRIMARY KEY NOT NULL,
                                  BIRTHDATE TEXT,
                                  SSN       TEXT,
                                  FIRST     TEXT,
                                  LAST      TEXT,
                                  GENDER    TEXT,
                                  ADDRESS   TEXT,
                                  CITY      TEXT,
                                  STATE     TEXT,
                                  ZIP       TEXT
                              )
                          """)
            # 4b. CREATE TABLE observations: 9 columns. PATIENT gets
            #     REFERENCES patients(Id). Keep VALUE as TEXT for now: the CSV is text,
            #     and the spec does not ask for numbers yet.
            sqlite3_conn.execute("""
                              CREATE TABLE observations (
                                  DATE        TEXT,
                                  PATIENT     TEXT NOT NULL REFERENCES patients(Id),
                                  ENCOUNTER   TEXT,
                                  CATEGORY    TEXT,
                                  CODE        TEXT,
                                  DESCRIPTION TEXT,
                                  VALUE       TEXT,
                                  UNITS       TEXT,
                                  TYPE        TEXT
                              )
                          """)
            # E4b. CREATE TABLE encounters: Id TEXT PRIMARY KEY NOT NULL,
            #      PATIENT TEXT NOT NULL REFERENCES patients(Id), the other 9 columns TEXT.
            sqlite3_conn.execute("""
                          CREATE TABLE encounters (
                              Id                  TEXT PRIMARY KEY NOT NULL,
                              START               TEXT,
                              STOP                TEXT,
                              PATIENT             TEXT NOT NULL REFERENCES patients(Id),
                              ENCOUNTERCLASS      TEXT,
                              CODE                TEXT,
                              DESCRIPTION         TEXT,
                              BASE_ENCOUNTER_COST TEXT,
                              TOTAL_CLAIM_COST    TEXT,
                              REASONCODE          TEXT,
                              REASONDESCRIPTION   TEXT
                          )
                      """)
            # E4c. CREATE TABLE conditions, medications and allergies: the same 6
            #      columns, so one loop. A table name can't be a ? parameter, so it goes
            #      in by f-string; the names are fixed here, never input. ENCOUNTER gets
            #      no REFERENCES: it may be empty (spec).
            for table in ("conditions", "medications", "allergies"):
                sqlite3_conn.execute(f"""
                    CREATE TABLE {table} (
                        START       TEXT,
                        STOP        TEXT,
                        PATIENT     TEXT NOT NULL REFERENCES patients(Id),
                        ENCOUNTER   TEXT,
                        CODE        TEXT,
                        DESCRIPTION TEXT
                    )
                """)
            # 4c. CREATE TABLE staff: Id is TEXT PRIMARY KEY NOT NULL, NAME and ROLE are TEXT.
            #     No CHECK on ROLE: the rules file is the only list of roles (spec).
            sqlite3_conn.execute("""
                              CREATE TABLE staff (
                                  Id   TEXT PRIMARY KEY NOT NULL,
                                  NAME TEXT,
                                  ROLE TEXT
                              )
                          """)
            # 4d. CREATE TABLE care_team: STAFF and PATIENT, both TEXT NOT NULL.
            #     STAFF gets REFERENCES staff(Id), PATIENT gets REFERENCES patients(Id).
            #     Add PRIMARY KEY (STAFF, PATIENT) as a line of its own at the end of the
            #     column list, so a duplicate pair raises IntegrityError.
            sqlite3_conn.execute("""
                                        CREATE TABLE care_team (
                                            STAFF   TEXT NOT NULL REFERENCES staff(Id),
                                            PATIENT TEXT NOT NULL REFERENCES patients(Id),
                                            PRIMARY KEY (STAFF, PATIENT)
                                        )
                                    """)
            # E5a. Load every CSV. A table loads after the tables it points at:
            #      patients first, staff before care_team.
            _load_csv(sqlite3_conn, patients_csv, "patients", PATIENT_COLUMNS)
            _load_csv(sqlite3_conn, encounters_csv, "encounters", ENCOUNTER_COLUMNS)
            _load_csv(sqlite3_conn, observations_csv, "observations", OBSERVATION_COLUMNS)
            _load_csv(sqlite3_conn, conditions_csv, "conditions", CLINICAL_COLUMNS)
            _load_csv(sqlite3_conn, medications_csv, "medications", CLINICAL_COLUMNS)
            _load_csv(sqlite3_conn, allergies_csv, "allergies", CLINICAL_COLUMNS)
            _load_csv(sqlite3_conn, staff_csv, "staff", STAFF_COLUMNS)
            _load_csv(sqlite3_conn, care_team_csv, "care_team", CARE_TEAM_COLUMNS)
    except Exception:
        sqlite3_conn.close()
        db_path.unlink(missing_ok=True)
        raise
    finally:
        sqlite3_conn.close()


def open_readonly(db_path: Path) -> sqlite3.Connection:
    """Open db_path so that any write raises an error (R8)."""
    # 1. Turn db_path into a file: URI and add ?mode=ro to it.
    uri = db_path.resolve().as_uri() + "?mode=ro"
    # 2. Call sqlite3.connect with that URI and uri=True.
    # 3. Return the connection.
    return sqlite3.connect(uri, uri=True)
