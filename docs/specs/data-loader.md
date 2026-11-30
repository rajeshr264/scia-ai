Goal. One command builds data/scia.db from Synthea-format CSV files. Today the CSVs hold 3 hand-written patients. Later the same loader reads real Synthea output without changes. This covers R10, minus Synthea data, and ADR-003 sub-question 4 (rebuild).

Files

File	What it holds
pyproject.toml, uv.lock	Made by uv init; pytest added with uv add --dev
.gitignore	data/*.db
data/case_patients/patients.csv	3 patients, Synthea column names
data/case_patients/observations.csv	Their vitals, Synthea column names
scia/data/loader.py	The two functions below
scripts/build_db.py	Runs build_db on the default paths
tests/test_loader.py	Unit tests

Tables. Same names and columns as Synthea, but only the columns needed this week.

patients: Id (primary key), BIRTHDATE, FIRST, LAST, GENDER, ADDRESS, CITY, STATE, ZIP
observations: DATE, PATIENT (links to patients.Id), ENCOUNTER (may be empty), CATEGORY, CODE, DESCRIPTION, VALUE, UNITS, TYPE

Functions

python
def build_db(csv_dir: Path, db_path: Path) -> None:
    """Delete db_path if it exists, create both tables, load both CSVs."""

def open_readonly(db_path: Path) -> sqlite3.Connection:
    """Open db_path so that any write raises an error (R8)."""

The 3 patients. Each one tests something:

A: three blood pressure readings on different dates, listed out of date order in the file, so "last" can't mean "last row".
B: one blood pressure reading plus other vitals (heart rate, weight).
C: no observations at all, so R6's "says there is no data" has a case.

Tests the spec implies

Both tables exist with exactly the columns above.
3 patients load, and the observation count matches the CSV.
Running build_db twice gives identical contents, and the second run replaces the old file.
open_readonly raises an error on an INSERT.
A missing CSV raises an error that names the file. If both are missing, or csv_dir is wrong, it names both.
A missing CSV fails before the old database is deleted.
An observation whose PATIENT isn't in patients is rejected.
A build that fails partway deletes its half-built file, so no empty database is left behind.

Out of scope: staff, roles, care-team table, medications, allergies, conditions, encounters, billing, SSN, real Synthea data, editing. Adding columns later only means a rebuild, so leaving them out costs nothing.
