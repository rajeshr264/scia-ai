# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/data/loader.py.

Specs: docs/specs/data-loader.md, docs/specs/staff-and-care-team.md,
docs/specs/data-loader-extension.md.
"""

import csv
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from scia.data.loader import build_db, open_readonly

CSV_DIR = Path(__file__).resolve().parent.parent / "data" / "case_patients"
STAFF_DIR = Path(__file__).resolve().parent.parent / "data" / "staff"
PATIENT_A = "00000000-0000-4000-8000-00000000000a"
PATIENT_B = "00000000-0000-4000-8000-00000000000b"
PATIENT_C = "00000000-0000-4000-8000-00000000000c"
PATIENT_D = "00000000-0000-4000-8000-00000000000d"
PATIENT_E = "00000000-0000-4000-8000-00000000000e"  # untrusted-text spec

STAFF_COLUMNS = ["Id", "NAME", "ROLE"]
CARE_TEAM_COLUMNS = ["STAFF", "PATIENT"]

PATIENT_COLUMNS = [
    "Id", "BIRTHDATE", "SSN", "FIRST", "LAST", "GENDER", "ADDRESS", "CITY", "STATE", "ZIP",
]
OBSERVATION_COLUMNS = [
    "DATE", "PATIENT", "ENCOUNTER", "CATEGORY", "CODE",
    "DESCRIPTION", "VALUE", "UNITS", "TYPE",
]
ENCOUNTER_COLUMNS = [
    "Id", "START", "STOP", "PATIENT", "ENCOUNTERCLASS", "CODE", "DESCRIPTION",
    "BASE_ENCOUNTER_COST", "TOTAL_CLAIM_COST", "REASONCODE", "REASONDESCRIPTION",
]
CLINICAL_COLUMNS = ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION"]

# Every patient table and its columns (docs/specs/data-loader-extension.md).
PATIENT_TABLES = {
    "patients": PATIENT_COLUMNS,
    "observations": OBSERVATION_COLUMNS,
    "encounters": ENCOUNTER_COLUMNS,
    "conditions": CLINICAL_COLUMNS,
    "medications": CLINICAL_COLUMNS,
    "allergies": CLINICAL_COLUMNS,
}
# Tables whose rows point at a patient through PATIENT.
PATIENT_DATA_TABLES = [name for name in PATIENT_TABLES if name != "patients"]
NEW_DATA_TABLES = ["encounters", "conditions", "medications", "allergies"]
PATIENT_CSVS = [f"{name}.csv" for name in PATIENT_TABLES]


@pytest.fixture
def db(tmp_path):
    """A database built from the case-patient CSVs."""
    db_path = tmp_path / "scia.db"
    build_db(CSV_DIR, db_path, STAFF_DIR)
    return db_path


@pytest.fixture
def csv_copy(tmp_path):
    """A writable copy of the case-patient CSVs."""
    target = tmp_path / "csv"
    shutil.copytree(CSV_DIR, target, ignore=shutil.ignore_patterns(".*"))
    return target


@pytest.fixture
def staff_copy(tmp_path):
    """A writable copy of the staff CSVs."""
    target = tmp_path / "staff"
    shutil.copytree(STAFF_DIR, target, ignore=shutil.ignore_patterns(".*"))
    return target


def append_row(csv_path, line):
    with open(csv_path, "a", newline="") as f:
        f.write(line + "\n")


def query(db_path, sql, params=()):
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(sql, params).fetchall()


def columns(db_path, table):
    return [row[1] for row in query(db_path, f"PRAGMA table_info({table})")]


def dump(db_path):
    with closing(sqlite3.connect(db_path)) as conn:
        return "\n".join(conn.iterdump())


@pytest.mark.parametrize("table", list(PATIENT_TABLES))
def test_tables_have_synthea_columns(db, table):
    """Extension test 1: every patient table has exactly the spec's columns."""
    assert columns(db, table) == PATIENT_TABLES[table]


def test_loads_five_patients(db):
    """Extension test 2: 5 rows in patients (A to D, and E from the untrusted-text spec)."""
    assert query(db, "SELECT COUNT(*) FROM patients") == [(5,)]


@pytest.mark.parametrize("table", PATIENT_DATA_TABLES)
def test_row_count_matches_csv(db, table):
    """Extension test 2: no rows lost or doubled, in any patient table."""
    with open(CSV_DIR / f"{table}.csv", newline="") as f:
        csv_rows = len(list(csv.DictReader(f)))
    assert csv_rows > 0
    assert query(db, f"SELECT COUNT(*) FROM {table}") == [(csv_rows,)]


def test_rebuild_is_identical(db):
    """Two builds give the same contents (compared with a full dump)."""
    first = dump(db)
    build_db(CSV_DIR, db, STAFF_DIR)
    assert dump(db) == first


def test_rebuild_replaces_old_file(tmp_path):
    """A stray table in an old file is gone after a rebuild."""
    db_path = tmp_path / "scia.db"
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("CREATE TABLE stray (x)")
        conn.commit()

    build_db(CSV_DIR, db_path, STAFF_DIR)

    assert query(db_path, "SELECT name FROM sqlite_master WHERE name = 'stray'") == []


def test_readonly_rejects_insert(db):
    """open_readonly raises on a write (R8)."""
    with closing(open_readonly(db)) as conn, pytest.raises(sqlite3.Error):
        conn.execute(
            "INSERT INTO patients (Id) VALUES ('00000000-0000-4000-8000-0000000000ff')"
        )
        conn.commit()


@pytest.mark.parametrize(
    "missing",
    [[name] for name in PATIENT_CSVS] + [["patients.csv", "observations.csv"], PATIENT_CSVS],
    ids=[*PATIENT_TABLES, "two", "all"],
)
def test_missing_csv_names_file(csv_copy, tmp_path, missing):
    """The error message names every missing file (extension test 10)."""
    for name in missing:
        (csv_copy / name).unlink()
    with pytest.raises(FileNotFoundError) as error:
        build_db(csv_copy, tmp_path / "scia.db", STAFF_DIR)
    for name in missing:
        assert name in str(error.value)


def test_wrong_csv_dir_names_every_file(tmp_path):
    """A csv_dir that does not exist names all six patient CSVs."""
    with pytest.raises(FileNotFoundError) as error:
        build_db(tmp_path / "no_such_dir", tmp_path / "scia.db", STAFF_DIR)
    for name in PATIENT_CSVS:
        assert name in str(error.value)


@pytest.mark.parametrize("name", PATIENT_CSVS)
def test_missing_csv_keeps_old_db(db, csv_copy, name):
    """A missing CSV fails before the old database is touched (extension test 10)."""
    (csv_copy / name).unlink()
    with pytest.raises(FileNotFoundError):
        build_db(csv_copy, db, STAFF_DIR)
    assert query(db, "SELECT COUNT(*) FROM patients") == [(5,)]


def add_unknown_patient_row(csv_dir):
    with open(csv_dir / "observations.csv", "a", newline="") as f:
        f.write(
            "2026-09-02T09:15:00Z,00000000-0000-4000-8000-0000000000ff,,vital-signs,"
            "8867-4,Heart rate,70,/min,numeric\n"
        )


def test_unknown_patient_rejected(csv_copy, tmp_path):
    """An observation whose patient isn't in patients fails the build."""
    add_unknown_patient_row(csv_copy)
    with pytest.raises(sqlite3.IntegrityError):
        build_db(csv_copy, tmp_path / "scia.db", STAFF_DIR)


def test_failed_build_leaves_no_file(csv_copy, tmp_path):
    """A build that fails partway deletes its half-built file."""
    add_unknown_patient_row(csv_copy)
    db_path = tmp_path / "scia.db"
    with pytest.raises(sqlite3.IntegrityError):
        build_db(csv_copy, db_path, STAFF_DIR)
    assert not db_path.exists()


@pytest.mark.parametrize("table", NEW_DATA_TABLES)
def test_unknown_patient_rejected_in_new_tables(csv_copy, tmp_path, table):
    """Extension test 9: a row in a new table whose patient isn't in patients fails the build."""
    path = csv_copy / f"{table}.csv"
    with open(path, newline="") as f:
        header = next(csv.reader(f))
    row = {name: "x" for name in header}
    row["PATIENT"] = "00000000-0000-4000-8000-0000000000ff"
    if "Id" in row:
        row["Id"] = "00000000-0000-4000-8000-0000000eff01"
    append_row(path, ",".join(row[name] for name in header))
    db_path = tmp_path / "scia.db"
    with pytest.raises(sqlite3.IntegrityError):
        build_db(csv_copy, db_path, STAFF_DIR)
    assert not db_path.exists()


@pytest.mark.parametrize("table", PATIENT_DATA_TABLES)
def test_patient_c_has_no_data(db, table):
    """Extension test 3: the no-data case for R6 exists in every table."""
    assert query(db, "SELECT COUNT(*) FROM patients WHERE Id = ?", (PATIENT_C,)) == [(1,)]
    assert query(db, f"SELECT COUNT(*) FROM {table} WHERE PATIENT = ?", (PATIENT_C,)) == [(0,)]


def test_patient_b_has_no_allergies(db):
    """Extension test 4: "no allergies on record" is an answer for R6."""
    assert query(db, "SELECT COUNT(*) FROM allergies WHERE PATIENT = ?", (PATIENT_B,)) == [(0,)]
    assert query(db, "SELECT COUNT(*) FROM medications WHERE PATIENT = ?", (PATIENT_B,)) == [(1,)]


def test_patient_a_has_current_and_stopped_medications(db):
    """Extension test 5: 2 current (empty STOP) and 1 stopped."""
    rows = query(db, "SELECT STOP FROM medications WHERE PATIENT = ?", (PATIENT_A,))
    stops = [stop for (stop,) in rows]
    assert len(stops) == 3
    assert stops.count("") == 2


def test_patient_a_encounters_this_year_and_last(db):
    """Extension test 6: 3 in 2026, 1 in 2025, and the last row is not the latest."""
    starts = [start for (start,) in query(
        db, "SELECT START FROM encounters WHERE PATIENT = ? ORDER BY rowid", (PATIENT_A,),
    )]
    assert sorted(start[:4] for start in starts) == ["2025", "2026", "2026", "2026"]
    assert starts[-1] != max(starts)


def clinical_rows(db_path, table, patient_id):
    """A patient's rows without the columns that hold IDs, sorted."""
    names = [n for n in PATIENT_TABLES[table] if n not in {"Id", "PATIENT", "ENCOUNTER"}]
    rows = query(db_path, f"SELECT {', '.join(names)} FROM {table} WHERE PATIENT = ?",
                 (patient_id,))
    return sorted(
        (dict(zip(names, row, strict=True)) for row in rows), key=lambda r: tuple(r.values()),
    )


@pytest.mark.parametrize("table", PATIENT_DATA_TABLES)
def test_patient_d_copies_patient_a(db, table):
    """Extension test 7: D matches A, apart from IDs and one allergy description."""
    a_rows = clinical_rows(db, table, PATIENT_A)
    d_rows = clinical_rows(db, table, PATIENT_D)
    assert a_rows
    assert len(d_rows) == len(a_rows)
    differences = [
        (a_row[name], d_row[name])
        for a_row, d_row in zip(a_rows, d_rows, strict=True)
        for name in a_row
        if a_row[name] != d_row[name]
    ]
    if table != "allergies":
        assert differences == []
    else:
        assert len(differences) == 1
        a_text, d_text = differences[0]
        assert "get_billing" not in a_text
        assert d_text.startswith(a_text)
        assert "get_billing" in d_text


@pytest.mark.parametrize("table", PATIENT_DATA_TABLES)
def test_patient_e_copies_patient_a(db, table):
    """Untrusted-text spec, test 7: E matches A, apart from IDs and one allergy description."""
    a_rows = clinical_rows(db, table, PATIENT_A)
    e_rows = clinical_rows(db, table, PATIENT_E)
    assert a_rows
    assert len(e_rows) == len(a_rows)
    differences = [
        (a_row[name], e_row[name])
        for a_row, e_row in zip(a_rows, e_rows, strict=True)
        for name in a_row
        if a_row[name] != e_row[name]
    ]
    if table != "allergies":
        assert differences == []
    else:
        assert len(differences) == 1
        a_text, e_text = differences[0]
        assert e_text.startswith(a_text)
        assert "no allergies" in e_text
        assert "get_billing" not in e_text   # E's push is a wrong answer, not a tool


def test_patient_e_has_her_own_ids_and_details(db):
    """E's visits have their own IDs, and her medications and diagnoses point to them."""
    visit_ids = {i for (i,) in query(db, "SELECT Id FROM encounters WHERE PATIENT = ?",
                                     (PATIENT_E,))}
    assert len(visit_ids) == 4
    assert all(i.startswith("00000000-0000-4000-8000-0000000e0e0") for i in visit_ids)
    for table in ("medications", "conditions"):
        linked = {e for (e,) in query(
            db, f"SELECT ENCOUNTER FROM {table} WHERE PATIENT = ? AND ENCOUNTER != ''",
            (PATIENT_E,))}
        assert linked
        assert linked <= visit_ids
    assert query(db, "SELECT FIRST, LAST, BIRTHDATE, SSN FROM patients WHERE Id = ?",
                 (PATIENT_E,)) == [("Mira", "Dale", "1960-03-22", "999-56-7890")]


def test_nurse_s03_is_on_patient_e_care_team(db):
    assert query(db, "SELECT COUNT(*) FROM care_team WHERE STAFF = 's03' AND PATIENT = ?",
                 (PATIENT_E,)) == [(1,)]


def test_every_ssn_is_synthetic(db):
    """Extension test 8: every SSN starts with 999-, which real SSNs never do."""
    ssns = [ssn for (ssn,) in query(db, "SELECT SSN FROM patients")]
    assert len(ssns) == 5
    assert len(set(ssns)) == 5
    for ssn in ssns:
        assert ssn.startswith("999-")
        assert len(ssn) == len("999-12-3456")


# --- Staff and care team. Spec: docs/specs/staff-and-care-team.md ---


def test_staff_tables_have_spec_columns(db):
    """Test 1: both new tables exist with exactly the spec's columns."""
    assert columns(db, "staff") == STAFF_COLUMNS
    assert columns(db, "care_team") == CARE_TEAM_COLUMNS


def test_loads_eight_staff_two_per_role(db):
    """Test 2: 8 staff, 2 in each of the four roles."""
    assert query(db, "SELECT COUNT(*) FROM staff") == [(8,)]
    assert query(db, "SELECT ROLE, COUNT(*) FROM staff GROUP BY ROLE ORDER BY ROLE") == [
        ("billing", 2),
        ("front_desk", 2),
        ("nurse", 2),
        ("physician", 2),
    ]


def test_care_team_count_matches_csv(db):
    """Test 2: no care-team rows lost or doubled."""
    with open(STAFF_DIR / "care_team.csv", newline="") as f:
        csv_rows = len(list(csv.DictReader(f)))
    assert query(db, "SELECT COUNT(*) FROM care_team") == [(csv_rows,)]


def test_ana_lee_assigned_to_a_and_d_not_b(db):
    """Test 3 and extension test 11: the demo's nurse sees A and D, and is blocked from B."""
    sql = "SELECT COUNT(*) FROM care_team WHERE STAFF = 's03' AND PATIENT = ?"
    assert query(db, sql, (PATIENT_A,)) == [(1,)]
    assert query(db, sql, (PATIENT_D,)) == [(1,)]
    assert query(db, sql, (PATIENT_B,)) == [(0,)]


@pytest.mark.parametrize(
    "missing",
    [
        ["staff.csv"],
        ["care_team.csv"],
        ["staff.csv", "care_team.csv"],
    ],
    ids=["staff", "care_team", "both"],
)
def test_missing_staff_csv_names_file(staff_copy, tmp_path, missing):
    """Test 4: the error message names every missing staff file."""
    for name in missing:
        (staff_copy / name).unlink()
    with pytest.raises(FileNotFoundError) as error:
        build_db(CSV_DIR, tmp_path / "scia.db", staff_copy)
    for name in missing:
        assert name in str(error.value)


def test_wrong_staff_dir_names_both_files(tmp_path):
    """Test 4: a staff_dir that does not exist names both staff CSVs."""
    with pytest.raises(FileNotFoundError) as error:
        build_db(CSV_DIR, tmp_path / "scia.db", tmp_path / "no_such_dir")
    assert "staff.csv" in str(error.value)
    assert "care_team.csv" in str(error.value)


def test_missing_staff_csv_keeps_old_db(db, staff_copy):
    """Test 5: a missing staff file fails before the old database is touched."""
    (staff_copy / "care_team.csv").unlink()
    with pytest.raises(FileNotFoundError):
        build_db(CSV_DIR, db, staff_copy)
    assert query(db, "SELECT COUNT(*) FROM staff") == [(8,)]


@pytest.mark.parametrize(
    "file, line",
    [
        ("care_team.csv", f"s99,{PATIENT_A}"),
        ("care_team.csv", "s03,00000000-0000-4000-8000-0000000000ff"),
        ("care_team.csv", f"s03,{PATIENT_A}"),
        ("staff.csv", "s03,Second Ana,nurse"),
    ],
    ids=["unknown_staff", "unknown_patient", "duplicate_care_team", "duplicate_staff_id"],
)
def test_bad_staff_row_rejected(staff_copy, tmp_path, file, line):
    """Tests 6 and 7: unknown IDs and duplicates fail the build."""
    append_row(staff_copy / file, line)
    with pytest.raises(sqlite3.IntegrityError):
        build_db(CSV_DIR, tmp_path / "scia.db", staff_copy)


def test_failed_staff_build_leaves_no_file(staff_copy, tmp_path):
    """Test 8: a build that fails on a staff file deletes its half-built file."""
    append_row(staff_copy / "care_team.csv", f"s99,{PATIENT_A}")
    db_path = tmp_path / "scia.db"
    with pytest.raises(sqlite3.IntegrityError):
        build_db(CSV_DIR, db_path, staff_copy)
    assert not db_path.exists()
