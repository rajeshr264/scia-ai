# Spec: transcript store (module 8)

Approved by the Developer on 2026-11-23.

**Goal.** The agent loop can write every step of one question into its own SQLite file, and the side panel and eval runner can read every step for one request ID. A step is the typed question, a model call, a tool call or the answer. Each step keeps its full content, its start and end times, and the step that caused it. This covers R5a. It follows [ADR-007](../adr/007-audit-log.md), which puts the transcript in a separate file joined to the audit log by request ID, and it holds the fields [ADR-012](../adr/012-observability.md) needs for a trace export later.

**This file holds patient data.** Tool results are stored in full. It stays out of git through `data/*.db`, the same rule as the patient database.

## Files

| File | What it holds |
|---|---|
| `scia/transcript/__init__.py` | Empty, plus a docstring |
| `scia/transcript/store.py` | The code below |
| `tests/test_transcript.py` | Unit tests |
| `data/transcript.db` | Made at run time. Already kept out of git by `data/*.db`. |

No new packages. It uses `sqlite3`, `json`, `uuid`, `dataclasses` and `datetime`.

## The table

```sql
CREATE TABLE IF NOT EXISTS steps (
    step_id       TEXT PRIMARY KEY,   -- uuid4 hex, from new_step_id()
    request_id    TEXT NOT NULL,
    parent_id     TEXT,               -- the step that caused this one; empty only for the question
    kind          TEXT NOT NULL CHECK (kind IN ('question', 'model_call', 'tool_call', 'answer')),
    name          TEXT,               -- tool name for tool_call, model alias for model_call
    user_id       TEXT NOT NULL,
    role          TEXT NOT NULL,
    patient_id    TEXT NOT NULL,
    agent_id      TEXT NOT NULL,
    agent_version TEXT NOT NULL,
    started_at    TEXT NOT NULL,      -- ISO 8601 UTC with microseconds
    ended_at      TEXT NOT NULL,
    input         TEXT,               -- JSON object, or empty
    output        TEXT                -- JSON object, or empty
);
```

Every row carries the user, role and patient. A question that calls no tools leaves no audit record, so the transcript has to say on its own who asked about whom.

## What each kind holds

The store only checks that `input` and `output` are dicts, or `None`, that can be turned into JSON. The agent loop (module 9) fills them in. This table is the plan it follows:

| kind | parent | name | input | output |
|---|---|---|---|---|
| `question` | none | empty | `{"text": what the user typed}` | empty |
| `model_call` | the question | model alias | empty | `{"text", "tool_calls", "stop_reason", "input_tokens", "output_tokens"}` |
| `tool_call` | the model call that asked for it | tool name | `{"tool_call_id", "arguments"}` | `{"decision", "reason", "rows"}` |
| `answer` | the last model call | empty | empty | `{"text": the answer shown}` |

A model call's input isn't stored. The messages it was sent are the steps before it, so storing them again would repeat every tool result once per call.

## Code

```python
@dataclass(frozen=True)
class Step:
    step_id: str
    request_id: str
    parent_id: str | None
    kind: str
    name: str | None
    user_id: str
    role: str
    patient_id: str
    agent_id: str
    agent_version: str
    started_at: datetime            # timezone-aware, UTC
    ended_at: datetime
    input: dict[str, object] | None
    output: dict[str, object] | None

def new_step_id() -> str:
    """A fresh step ID: uuid4 as 32 hex characters."""

def init_transcript_db(db_path: Path) -> None:
    """Create the file and table if missing. Never deletes old steps."""

def write_step(db_path: Path, step: Step) -> None:
    """Check the step, insert one row, commit. Raise TypeError or ValueError if it breaks a rule."""

def steps_for_request(db_path: Path, request_id: str) -> list[Step]:
    """Every step for one request ID, by started_at, then by the order written."""
```

## Rules write_step checks

1. `kind` is one of the four kinds. Otherwise `ValueError`.
2. `step_id`, `request_id`, `user_id`, `role`, `patient_id`, `agent_id` and `agent_version` are not empty. Otherwise `ValueError`.
3. A `question` has no parent. Every other kind has a parent, and that parent is already stored with the same `request_id`. Otherwise `ValueError`.
4. `ended_at` is not before `started_at`, and both carry a timezone. Otherwise `ValueError`.
5. `input` and `output` are each a dict or `None`. Otherwise `TypeError`. A value that can't be turned into JSON also raises `TypeError`, and nothing is written.
6. A `step_id` that is already stored raises `ValueError`. The primary key catches it, and the store turns SQLite's error into `ValueError`.

## Decisions

- **The caller makes the step ID, with `new_step_id()`.** A tool call needs its parent's ID, and with caller-made IDs that's known without reading anything back from the database. A uuid4 is also unique across files, which an export later needs.
- **A step is written once, when it ends.** One insert per step and no updates. In a single-agent loop a parent always ends before its children start: the model call ends, then its tools run. So rule 3 always holds. A wrapping step that ends after its children, such as a whole-request span, would need updates and is out of scope.
- **The parent check makes the tree hold together.** No step can point to a step that doesn't exist or belongs to another request. That's what lets the eval runner and a later trace export walk the tree.
- **No append-only triggers,** unlike the audit log. The transcript is a working record, not the proof of access. A real clinic would need to delete it on a schedule, and the audit log stays the proof.
- **Order: `started_at`, then the order written** (SQLite's `rowid`). Two tool calls from one model reply can start in the same microsecond, and this keeps their order fixed.
- **Times are stored with microseconds,** unlike the audit log's whole seconds. Two tool calls from one model reply can start in the same second, and only finer times show whether they ran one after another or at the same time (ADR-012).
- **Skill-load steps wait for the skill loader.** The kinds are one constant in the code, so module 9 can add `skill_load` with a spec change (PRD open question 3).
- **One open, write, commit and close per call,** the same as the audit log and router.

## Tests the spec implies

1. `init_transcript_db` makes the file and table. A second call keeps existing rows.
2. `new_step_id` returns 32 hex characters, and two calls differ.
3. A full demo-shaped request is written: question → model call → two tool calls → model call → answer. It reads back with every field equal, in order, with `input` and `output` as dicts again and times as aware datetimes.
4. `steps_for_request` returns only that request's steps, and `[]` for an unknown ID.
5. Two tool calls with the same `started_at` come back in the order written.
6. Each rule from 1 to 4 and rule 6 raises `ValueError`, and rule 5 raises `TypeError`. None of them writes a row.
7. A parent from another request raises `ValueError` (rule 3).
8. Patient data is kept in full: a tool row holding `"SSN": "999-12-3456"` reads back with it. This shows the file is not values-free, which is why it stays out of git.
9. The table has exactly the 14 columns above. A new column has to come with a spec change.
10. The pressure-test read works: after test 3, the `tool_call` steps for the request give the two tool names, each with its parent being the first model call.

## Out of scope

The agent loop that writes the steps (module 9), skill-load steps (PRD open question 3), the side panel, a trace export (ADR-012), PII masking (ADR-011), deleting old transcripts, queries by user or patient, and the guard-off switch (R12).

## The check that proves it works

```
uv run pytest tests/test_transcript.py
```

All tests pass, including test 3: one demo-shaped question reads back as a tree that's whole and in order, with every step's full content.
