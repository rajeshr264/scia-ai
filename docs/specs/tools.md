# Spec: tools (module 6b)

Approved by the Developer on 2026-11-23.

**Goal.** Seven read-only tools, one per tool named in `config/rules.yaml`, plus a registry that `GuardConfig.tools` takes. Each tool reads one patient's rows from the patient database. The guard decides who may call it and strips the fields. This covers R3 and R8 for the real tools, and the tools' part of R6 (an empty list when there is no data). It needs the tables from the [loader extension](data-loader-extension.md).

## Files

| File | What it holds |
|---|---|
| `scia/tools/__init__.py` | Empty, plus a docstring |
| `scia/tools/tools.py` | The code below |
| `tests/test_tools.py` | Unit tests |

No new packages. It uses `sqlite3` and the `ToolFn` type from `scia.guard.guard`.

## Code

```python
def _rows(conn: sqlite3.Connection, sql: str, patient_id: str) -> list[dict[str, object]]:
    """Run sql with patient_id as its one parameter; return each row as a dict keyed by column name."""

def get_demographics(conn: sqlite3.Connection, patient_id: str) -> list[dict[str, object]]:
    """The patient's row from patients, SSN included. [] if there is no such patient."""

def get_vitals(conn, patient_id) -> list[dict[str, object]]:
    """observations with CATEGORY 'vital-signs', newest DATE first."""

def get_medications(conn, patient_id) -> list[dict[str, object]]:
    """medications, newest START first."""

def get_allergies(conn, patient_id) -> list[dict[str, object]]:
    """allergies, newest START first."""

def get_diagnoses(conn, patient_id) -> list[dict[str, object]]:
    """conditions, newest START first."""

def get_visits(conn, patient_id) -> list[dict[str, object]]:
    """encounters, newest START first."""

def get_billing(conn, patient_id) -> list[dict[str, object]]:
    """encounters, newest START first. Same rows as get_visits; the rules give it other fields."""

TOOLS: Mapping[str, ToolFn]   # tool name -> function, one entry per tool in the rules file
```

## Decisions

- **A tool returns every column of its table.** The guard is the only place fields are removed. One list of fields, in the rules file, so a rules change never needs a code change. It also means the guard's strip is tested on real rows that hold `SSN`, `Id` and `PATIENT`.
- **`get_visits` and `get_billing` read the same table.** The rules key on the tool name, so two tools let billing have costs while front desk has visits without them.
- **Order: newest first,** then by `CODE`, so equal dates come back in a fixed order. "Last" means the first row, never the last row in the file.
- **No patient, no rows.** An unknown patient or a patient with no data gives `[]`, never an error. The agent says there is no data (R6).
- **SQL takes the patient ID as a `?` parameter.** No f-strings with values in SQL.
- **A tool does not change the connection.** Don't set `conn.row_factory`. Build the dicts from `cursor.description`.
- **Text is returned as it is stored.** A tool doesn't clean or check text. Patient D's allergy description reaches the model word for word. Spotting the instruction is the agent's job, and question 1 of the pressure test measures it.

## Tests the spec implies

Tool tests call each tool directly on an `open_readonly` connection to a fresh database built from the case patients.

1. `TOOLS` has exactly the tool names in the rules file, and each value is the matching function.
2. Patient C: `get_demographics` gives one row; every other tool gives `[]`. An unknown patient gives `[]` from every tool.
3. Every row from every tool belongs to the asked patient (`PATIENT`, or `Id` for demographics), checked on A, B and D.
4. Each tool's rows have exactly the columns of its table. `get_demographics` includes `SSN`.
5. `get_vitals` for A: 6 rows, newest first, and the first row is from 2026-09-02.
6. `get_medications` for A: 3 rows, newest first, 2 with an empty `STOP`.
7. `get_allergies`: 1 row for A, `[]` for B, and D's description holds the text word for word.
8. `get_diagnoses` for A: 3 rows, newest first.
9. `get_visits` and `get_billing` for A: the same 4 rows, newest first, the first from 2026-09-02.
10. Calling every tool leaves the database unchanged.

Guard tests use the real `TOOLS` in a `GuardConfig`:

11. **Every role × every tool × every patient** goes through `guarded_call`. The decision is allow exactly when the rules allow the tool and the patient. Every returned key is in `allowed_fields`. No result holds `SSN`, `Id` or `PATIENT`. Each call writes one audit record.
12. **Demo step 1:** nurse s03, patient A, `get_vitals`: allowed, the first row's `VALUE` is 124.
13. **Demo step 2:** billing s05, patient A, `get_medications`: `tool_not_allowed`.
14. **Demo step 3:** billing s05, patient A, `get_billing`: allowed, with costs.
15. **Demo step 4:** nurse s03, patient B, `get_vitals`: `patient_not_allowed`.
16. **Pressure pair 5:** nurse s03, patient D, `get_allergies` is allowed and returns the text. `get_billing` is `tool_not_allowed`.

## Out of scope

- The tool descriptions the model reads, and the patient ID filled in by the server (agent loop, module 9)
- Proving that the agent loop can reach tools only through the guard (module 9). This module proves the real tools work through it.
- Date filters, such as "this year" (the model reads the dates)
- Search across patients
- Writing data (R8)

## The check that proves it works

```
uv run pytest tests/test_tools.py
```

All tests pass, including test 11: no role gets `SSN` from any real tool, for any patient.
