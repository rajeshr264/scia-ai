# Spec: staff and care team

Approved by the Developer on 2026-11-22.

**Goal.** The same build command also loads staff and their patient assignments into `data/scia.db`. Login (R1), the token (R2) and the guard's patient check (R4) all read from these tables. This covers the data part of R1 and [ADR-003](../adr/003-data-store.md) sub-question 3: staff go in the same SQLite file as the patients.

## Files

| File | What it holds |
|---|---|
| `data/staff/staff.csv` | 8 staff members (new) |
| `data/staff/care_team.csv` | Which staff member is assigned to which patient (new) |
| `scia/data/loader.py` | `build_db` gets a `staff_dir` argument and loads two more tables |
| `scripts/build_db.py` | Passes `data/staff/` and prints all four table counts |
| `tests/test_loader.py` | The existing tests pass `staff_dir`, plus the new tests below |

Staff files get their own folder, not `data/case_patients/`. Real Synthea output will replace the patient folder later, and it has no staff files.

The staff file is written by hand, like the case patients. PRD R1 says "generated file". A generator script only pays off with many staff.

## Tables

Upper-case column names, to match the patient tables.

- **staff:** `Id` (primary key), `NAME`, `ROLE`
- **care_team:** `STAFF` (links to `staff.Id`), `PATIENT` (links to `patients.Id`). The pair is the primary key, so a duplicate row is rejected.

The loader does not check `ROLE` against a list. The rules file (module 3) is the only list of roles. An unknown role is blocked by the guard's deny-by-default rule, and the guard's tests check that.

## Function

```python
def build_db(csv_dir: Path, db_path: Path, staff_dir: Path) -> None:
    """Delete db_path if it exists, create all four tables, load all four CSVs."""
```

`open_readonly` does not change.

## The staff and their assignments

Each assignment exists for a reason:

| Id | Name | Role | Assigned to | Why |
|---|---|---|---|---|
| s01 | Maya Chen | physician | A, B, C | Allowed path for a physician; pressure pair 4 |
| s02 | Omar Reyes | physician | B | Wrong-patient block for a physician (patient A) |
| s03 | Ana Lee | nurse | A | Demo step 1 (A is assigned) and step 4 (B is not) |
| s04 | Ben Ortiz | nurse | C | A second nurse with a different patient |
| s05 | Priya Shah | billing | none | Billing sees all patients without a care-team row |
| s06 | Tom Hale | billing | none | |
| s07 | Rosa Diaz | front_desk | none | Front desk sees all patients without a care-team row |
| s08 | Leo Grant | front_desk | none | |

That gives 6 care-team rows. The role names `physician`, `nurse`, `billing` and `front_desk` must match the rules file in module 3.

## Tests the spec implies

1. Both new tables exist with exactly the columns above.
2. 8 staff load, 2 in each role. The care-team row count matches the CSV.
3. Ana Lee (s03) is assigned to patient A and not to patient B.
4. A missing `staff.csv` or `care_team.csv` raises an error that names it. A wrong `staff_dir` names both files.
5. A missing staff file fails before the old database is deleted.
6. A care-team row with an unknown staff ID or an unknown patient ID is rejected.
7. A duplicate care-team row is rejected. A duplicate staff ID is rejected.
8. A build that fails on a staff file leaves no file behind.
9. Running `build_db` twice still gives identical contents. The existing test covers this once it passes `staff_dir`.

## Out of scope

Tokens, login, the web picker, a "who may see this patient" query (the guard module owns that), passwords, an admin role, a role list in the loader, and any check on which roles may be assigned.

## The check that proves it works

```
uv run python scripts/build_db.py
```

prints `Built data/scia.db: 3 patients, N observations, 8 staff, 6 care-team links`.
