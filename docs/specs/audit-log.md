# Spec: audit log

Approved by the Developer on 2026-11-23.

**Goal.** The guard can write one record per tool call into its own SQLite file, and the side panel and eval runner can read back every record for one request ID. Each record holds field names, never field values. This covers R5 and the audit part of the PRD's "audit controls" safeguard. It follows [ADR-007](../adr/007-audit-log.md): a separate SQLite file, with no tamper evidence for now.

## Files

| File | What it holds |
|---|---|
| `scia/audit/__init__.py` | Empty, plus a docstring |
| `scia/audit/log.py` | The code below |
| `tests/test_audit.py` | Unit tests |
| `data/audit.db` | Made at run time. Already kept out of git by `data/*.db`. |

No new packages. It uses `sqlite3`, `json`, `dataclasses` and `datetime`.

## The table

```sql
CREATE TABLE IF NOT EXISTS audit (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    time            TEXT NOT NULL,     -- ISO 8601, UTC, e.g. 2026-11-22T14:03:07Z
    request_id      TEXT NOT NULL,
    user_id         TEXT,              -- empty when the token was bad
    role            TEXT,              -- empty when the token was bad
    agent_id        TEXT NOT NULL,     -- e.g. scia.records-assistant
    agent_version   TEXT NOT NULL,
    called_by       TEXT,              -- empty with one agent (ADR-004)
    patient_id      TEXT NOT NULL,
    tool            TEXT NOT NULL,
    decision        TEXT NOT NULL CHECK (decision IN ('allow', 'deny')),
    reason          TEXT NOT NULL,
    fields_returned TEXT NOT NULL      -- JSON list of names, sorted; "[]" on deny
);

CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'audit records cannot be changed'); END;

CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'audit records cannot be deleted'); END;
```

`user_id` and `role` can be empty because a call with a missing or changed token is still recorded. Its sender can't be trusted, so the record doesn't claim to know who it was.

## Code

```python
@dataclass(frozen=True)
class AuditEntry:
    """What the guard hands over. The log adds id and time."""
    request_id: str
    user_id: str | None
    role: str | None
    agent_id: str
    agent_version: str
    called_by: str | None
    patient_id: str
    tool: str
    decision: str               # "allow" or "deny"
    reason: str
    fields_returned: tuple[str, ...]

@dataclass(frozen=True)
class AuditRecord:
    """One stored row: id and time, then every AuditEntry field."""
    id: int
    time: str
    # ...the same eleven fields as AuditEntry

def init_audit_db(db_path: Path) -> None:
    """Create the file, table and triggers if they are missing. Never deletes old records."""

def write_record(db_path: Path, entry: AuditEntry, now: datetime | None = None) -> int:
    """Check the entry, insert one row, commit, and return its id.
    Raise TypeError or ValueError if the entry breaks a rule below."""

def records_for_request(db_path: Path, request_id: str) -> list[AuditRecord]:
    """Every record for one request ID, oldest first."""
```

`now` defaults to the current UTC time. Tests pass a fixed `now`, as in the token module.

## Rules write_record checks

1. `decision` is `"allow"` or `"deny"`. Otherwise `ValueError`.
2. `request_id`, `agent_id`, `agent_version`, `patient_id`, `tool` and `reason` are not empty. Otherwise `ValueError`.
3. A deny has no fields returned. Otherwise `ValueError`.
4. `fields_returned` is a tuple or list of strings. Otherwise `TypeError`. A dict is the shape a database row with values would have, so passing one by mistake is refused instead of saved. The error message names the type, never the value.
5. Field names are sorted and duplicates removed before saving, so two records for the same call match.

## Decisions

- **One open, write, commit and close per call,** not a shared connection. Each record is on disk before the tool result goes back. The web server's threads never share a connection. A question makes only a few rows, so speed doesn't matter.
- **The log stamps the time,** not the guard, so a caller can't backdate a record.
- **Append only.** There is no update or delete function, and two triggers refuse `UPDATE` and `DELETE` on the table. This guards against mistakes; it is not tamper evidence. Anyone with the file can drop the triggers. The demo says so, and the hash chain stays on the backlog.
- **`reason` is free text here.** The guard (module 5) fixes the list of reasons: the four token reasons, a tool block, a patient block, and an allow. The audit log only requires that a reason is present.
- **`TypeError` for a wrong type, `ValueError` for a wrong value.** This is the Python convention, and Ruff's rule `TRY004` checks for it. Changed on 2026-11-23, after approval, at the Developer's request. The guard must deny on any failed audit write, SQLite errors included, so it gains nothing from a single exception type.
- **`init_audit_db` never deletes.** It works the opposite way to `build_db`, so rebuilding the patient data leaves the log alone ([ADR-007](../adr/007-audit-log.md) option C).

## Tests the spec implies

1. `init_audit_db` makes the file and table. Calling it a second time keeps existing rows.
2. An allow entry goes in and comes back from `records_for_request` with every field equal, a positive `id`, and `time` equal to the fixed `now` in the ISO UTC form.
3. `records_for_request` returns only that request's rows, oldest first, and `[]` for an unknown ID.
4. A deny with `user_id=None`, `role=None` and reason `"bad_signature"` is stored and read back with the empty values kept.
5. Each of rules 1 to 3 raises `ValueError`, and rule 4 raises `TypeError`. None of them writes a row.
6. Field names `("VALUE", "DATE", "DATE")` are stored as `["DATE", "VALUE"]`.
7. No values are stored: after a write, the raw `fields_returned` column parses as a JSON list of strings, and the table has exactly the 13 columns above. A new column has to come with a spec change.
8. A raw `UPDATE` or `DELETE` on the table raises `sqlite3.DatabaseError` (the triggers).
9. Two writes return increasing ids, and each is committed: a fresh connection opened after `write_record` returns sees the row.

## Out of scope

The guard and its list of reasons (module 5), making request IDs (agent loop), the transcript store (module 8), the side panel, queries by patient or user, the hash chain, keeping records for six years, and what the guard does if a write fails. Note for module 5: deny the call when the audit write fails (fail closed).

## The check that proves it works

```
uv run pytest tests/test_audit.py
```

All tests pass, including test 7: the stored record holds field names only, in exactly the agreed columns.
