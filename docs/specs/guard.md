# Spec: guard

Approved by the Developer on 2026-11-23.

**Goal.** One function sits around every tool call. It checks the token, the tool, then the patient, in that order (R4). It runs the tool only if all three pass, removes the fields the role may not see, and writes one audit record for every allow and every deny (R5). Blocked data never reaches the caller. This covers R3 and R4, and the guard's part of R5. It follows [ADR-005](../adr/005-guard.md) option A: one guard function around every tool call, with deny by default.

## Files

| File | What it holds |
|---|---|
| `scia/guard/guard.py` | The code below |
| `tests/test_guard.py` | Unit tests |

No new packages. It uses `scia.auth.tokens`, `scia.guard.rules`, `scia.audit.log` and `scia.data.loader.open_readonly`.

## Code

```python
ToolFn = Callable[[sqlite3.Connection, str], list[dict[str, object]]]
"""A tool takes a read-only patient-database connection and a patient ID,
and returns rows. Module 6 writes the real tools in this shape."""

REASONS = frozenset({
    "missing", "malformed", "bad_signature", "expired",   # token (module 2)
    "tool_not_allowed", "patient_not_allowed",
    "internal_error", "audit_failed",
    "allowed",
})

@dataclass(frozen=True)
class GuardConfig:
    """Built once at server start-up."""
    rules: Rules
    secret: bytes
    patient_db: Path
    audit_db: Path
    tools: Mapping[str, ToolFn]       # tool name -> function

@dataclass(frozen=True)
class CallContext:
    """Who is acting, filled in by the agent loop. Never by the model."""
    request_id: str
    agent_id: str
    agent_version: str
    called_by: str | None

@dataclass(frozen=True)
class GuardResult:
    decision: str                     # "allow" or "deny"
    reason: str                       # one of REASONS
    rows: tuple[dict[str, object], ...]   # empty on deny

def is_assigned(conn: sqlite3.Connection, user_id: str, patient_id: str) -> bool:
    """True if a care_team row links this staff member to this patient."""

def guarded_call(config: GuardConfig, token: str | None, context: CallContext,
                 patient_id: str, tool: str) -> GuardResult:
    """Check, run, strip and audit one tool call. Never raises for a deny."""
```

## The order guarded_call works in

1. **Token.** `verify_token`. If it fails, deny with the token's reason. Record `user_id` and `role` as empty, because the sender can't be trusted.
2. **Tool.** Deny with `tool_not_allowed` unless `may_call` is true *and* the tool is in `config.tools`. That covers an unknown role, an unknown tool, and a tool the role may not use.
3. **Patient.** With scope `all`, the check passes. With scope `assigned`, it passes only if `is_assigned` is true. Anything else, including a `None` scope, is denied with `patient_not_allowed`.
4. **Run and strip.** Open the patient DB with `open_readonly` (R8), call the tool, and keep only the keys in `allowed_fields` in each row. Keys like `Id` and `PATIENT` are not in the rules, so they are removed too.
5. **Audit.** Write one record. On an allow, `fields_returned` holds the names of the fields actually returned. With zero rows that is `[]`.
6. **Return** the result. Rows go back only after the audit write succeeds.

The guard stops at the first failed check and runs no later steps. A denied call never runs the tool.

## Fail closed

- **An exception in step 3 or 4** (a missing DB or a tool bug) is denied with `internal_error`. It is still audited. The error text goes nowhere, because it could hold patient data.
- **A failed audit write** turns any result into a deny with `audit_failed` and no rows. This is the note from the [audit spec](audit-log.md). It is the one deny with no record, because the write itself failed.

## Decisions

- **The role comes only from the token.** Nothing in the call can name a role or a user.
- **The patient ID is an argument from the server** ([ADR-002](../adr/002-chat-shape.md)). The guard checks it anyway, so a bug in the caller can't skip the check.
- **The tool registry is passed in,** not imported. The tests use fake tools, and the guard doesn't depend on module 6. One name is the key into both the rules and the registry.
- **What the model hears on a block** (ADR-005 sub-question 3) is the agent loop's job. The loop reads `reason`. The guard returns no message text.
- **One reason, `tool_not_allowed`,** covers an unknown role and an unknown tool. Deny by default doesn't need finer reasons, and fewer reasons means fewer ways to give hints.

## Tests the spec implies

The tests build a fresh `scia.db` in `tmp_path` from the case patients and staff, plus a fresh audit DB. They sign real tokens with a test secret and use fake tools. A fake tool returns rows with allowed fields, a blocked field (`SSN`), and `Id`, and records whether it was called.

1. **Allowed path:** nurse s03, patient A, `get_vitals` gives an allow with reason `allowed`. The rows hold only vitals fields, and one audit record matches: user, role, tool, patient, and the sorted field names.
2. **Each token reason** (`missing`, `malformed`, `bad_signature`, `expired`) gives a deny with that reason. The tool is not called. The audit record has empty `user_id` and `role`.
3. **Tool blocks:** billing → `get_medications`, front desk → `get_diagnoses`, physician → `get_billing` give `tool_not_allowed`. The tool is not called.
4. **Unknown role** (a valid token for role `admin`), an unknown tool name, and a tool in the rules but missing from the registry all give `tool_not_allowed`.
5. **Patient blocks:** nurse s03 → patient B and physician s02 → patient A give `patient_not_allowed`. The tool is not called.
6. **Scope `all`:** billing s05 → patient B, with no care-team row, is allowed.
7. **Order:** a bad token plus a forbidden tool gives the token reason. A forbidden tool plus a wrong patient gives `tool_not_allowed`.
8. **Field strip:** front desk `get_visits` returns no `REASONCODE` or `REASONDESCRIPTION`. No result from any role holds `SSN` or `Id`.
9. **Zero rows:** an allowed call that returns `[]` is allowed and audits `fields_returned = []`.
10. **Tool raises:** gives `internal_error`, no rows, and one audit record. The exception text is not in the record.
11. **Audit fails** (the audit path is a directory): gives `audit_failed` with no rows, even though the tool returned data.
12. **Read-only:** a fake tool that tries an `INSERT` gives `internal_error`, and the patient DB is unchanged.
13. **One record per call:** every case above, apart from 11, writes exactly one audit record for its request ID, with `decision` and `reason` equal to the result's.
14. **Every reason is in `REASONS`,** and every reason in `REASONS` apart from `audit_failed` appears in some audit record across the tests.

## Out of scope

- The real tools and the loader extension (module 6)
- The test that every real tool goes through the guard (module 6 or 9, once the registry exists)
- The refusal message to the model, R7 (agent loop)
- The guard-off switch, R12 (agent loop and eval runner)
- Making request IDs, and the transcript store
- Loading the secret and the rules at start-up (web module)
- Cedar, and per-agent rights

## The check that proves it works

```
uv run pytest tests/test_guard.py
```

All tests pass, including test 3: billing asks for medications, the guard denies it, the tool never runs, and the audit log holds the denial.

## Amendment 1: the kill switch, R18 (2026-11-26, approved 2026-11-26)

### Why

[ADR-005](../adr/005-guard.md), update of 2026-11-26, point 3. Today the only way to stop the agent is to stop the server. One file now stops it, and it fails closed.

### Files

| File | Change |
|---|---|
| `config/run_state` | New, committed. One line: `run`. |
| `scia/guard/guard.py` | `RUN_WORD`, `is_running`, `GuardConfig.run_state`, reason `stopped`, the first check in `guarded_call` |
| `scia/agent/loop.py` | `PAUSED_ANSWER`, the check before each model call |
| `scia/web/app.py` | `WebSettings.run_state`; `build_agent_config` passes it on |
| `scia/evals/harness.py` | `RunPaused`; `run_tasks` refuses to start while paused |
| `scripts/run_evals.py` | Catches `RunPaused`, prints it, returns 1 (like `GuardOffRefused`) |
| `tests/test_kill_switch.py` | New: the reader and "the agent can't turn it back on" |
| `tests/test_guard.py`, `test_agent.py`, `test_web.py`, `test_evals.py` | New tests below. Every fixture that builds a `GuardConfig` or `WebSettings` gets a `run_state` file holding `run`. `test_tools.py` and `test_citation_test.py` fixtures too. |

No new packages.

### Code

```python
# scia/guard/guard.py
RUN_WORD = "run"

REASONS = frozenset({..., "stopped"})       # one new reason

@dataclass(frozen=True)
class GuardConfig:
    rules: Rules
    secret: bytes
    patient_db: Path
    audit_db: Path
    tools: Mapping[str, ToolFn]
    run_state: Path                          # new, required: config/run_state
    guard_on: bool = True

def is_running(run_state: Path) -> bool:
    """True only if the file holds the word "run". Anything else, or any error, is False."""

# scia/agent/loop.py
PAUSED_ANSWER = "SCIA is paused."

# scia/evals/harness.py
class RunPaused(Exception):
    """config/run_state does not say run, so no eval run starts."""
```

### What `is_running` does

1. Read the file as UTF-8 text.
2. Strip spaces and newlines from both ends.
3. Return True only if what is left is exactly `run`. Case matters: `RUN` stops.
4. Any exception (missing file, a folder, bad bytes, no permission) returns False.

It reads the file on every call. Nothing caches it, so a change takes effect on the next check, with no restart.

### Where it is checked

| Place | When | What happens |
|---|---|---|
| `guarded_call` | First, before the token and before the guard-off branch | Deny with reason `stopped`, no rows. Audit record with `user_id` and `role` empty, as for a bad token: the token was not checked. The tool does not run. |
| `ask` | Before each model call, after the token check and the question step | Write an `answer` step with `PAUSED_ANSWER` (parent: the last model call, or the question if none). Return `stopped="paused"`. No model call. |
| `ask` | Once more after the last model call, before the step-limit answer | The same as above. Without it, a switch flipped during the last call would end as `step_limit`. |
| `run_tasks` | Once, before the `eval_runs` row is written | Raise `RunPaused`. No run row, no trials. |

`ask` keeps its token check first: a bad token still raises `InvalidToken` and writes nothing, paused or not.

`tool_message` needs no change: `stopped` is "any other deny", so the model hears `{"decision": "deny", "reason": "stopped"}`.

The web page needs no change. A paused answer shows as a normal answer bubble, with `stopped: "paused"` and no decisions.

### Tests

**`test_kill_switch.py`**

1. `is_running` is True for `run` and `run\n`. It is False for `stop`, `""`, `RUN`, `run run`, a missing file, a folder, and bytes that are not UTF-8.
2. **The agent can't turn it back on:**
   - `config/rules.yaml` has no `writes` key, and every tool name in it starts with `get_`.
   - Every real tool in `TOOLS`, run on a read-only connection, leaves `scia.db`'s bytes unchanged (hash before and after).
   - `tool_schemas` offers only the tools in `rules.yaml`, plus `load_skill` when skills exist. None takes a path.
3. The committed `config/run_state` holds `run`.

**`test_guard.py`**

4. File says `stop`: nurse s03, patient A, `get_vitals`, valid token gives deny `stopped`. The tool is not called. One audit record, `user_id` and `role` empty.
5. **Order:** `stop` plus a bad token gives `stopped`, not the token reason. `stop` with `guard_on=False` gives `stopped`.
6. **Read each call:** one config, file `run` → allow; write `stop` → `stopped`; write `run` → allow.
7. A missing `run_state` file gives `stopped`.
8. `"stopped"` is in `REASONS`, and the existing test 14 still holds.

**`test_agent.py`**

9. **Paused before the first call:** the fake is never called. Answer is `PAUSED_ANSWER`, `stopped == "paused"`. Transcript: question → answer, the answer's parent is the question. Router log and audit log are empty.
10. **Paused mid-request:** the fake writes `stop` to the file and asks for `get_vitals`. The guard denies it with `stopped`; the next loop turn returns `PAUSED_ANSWER`. The fake was called once. Transcript: question → model_call → tool_call → answer.
11. **Bad token while paused** still raises `InvalidToken`, with an empty transcript.
11a. **Paused during the last model call:** the fake always asks for `get_vitals` and writes `stop` during call `MAX_MODEL_CALLS`. That call's tool is denied with `stopped`, and the answer is `PAUSED_ANSWER` with `stopped == "paused"`, not the step limit.

**`test_web.py`**

12. `default_settings(ROOT).run_state == ROOT / "config" / "run_state"`.
13. Paused, `POST /api/ask` gives 200 with `answer == "SCIA is paused."`, `stopped == "paused"`, `decisions == []`.

**`test_evals.py`**

14. Paused, `run_tasks` raises `RunPaused`. `eval_runs` and `trials` stay empty and the fake is never called.

### Out of scope

- Stopping writes at commit ([ADR-015](../adr/015-writes.md)): writes are not built.
- A button or endpoint to pause. The file is edited by hand.
- Stopping the patient picker and login. They touch no model and no tool.
- Report changes for paused trials: the harness never runs one.
- `scripts/citation_test.py`: a throwaway script; while paused it gets paused answers.

### The check that proves it works

```
uv run pytest tests/test_kill_switch.py tests/test_guard.py tests/test_agent.py -k "stop or paus or running"
```

All pass, including test 10: the file flips to `stop` mid-request, the guard denies the next tool call, and the agent answers "SCIA is paused." without another model call.

### Answers to the open points (2026-11-26)

The Developer chose Claude's defaults.

1. **`config/run_state`** is committed, holding `run`. Test 3 fails if it is committed with anything else.
2. **`GuardConfig.run_state`** is required. No config can leave it out.
3. **The match** strips spaces and newlines, then needs exactly `run`. Case matters.
4. **`AgentResult.stopped`** is `"paused"`. The guard's reason stays `stopped`.
5. **Check order in `ask`:** token first, then the pause check. The guard checks the pause first.
6. **The web page** shows the paused line as a normal answer. No banner.
7. **The eval harness** refuses to start while paused (`RunPaused`).
8. **`AGENT_VERSION`** stays `"2"`. The prompt and tools don't change.
9. **ADRs:** once built, dated updates in [ADR-005](../adr/005-guard.md) and [ADR-014](../adr/014-step-map.md), and PRD R18 marked built.

### Change, 2026-11-26: one more check after the last model call

Found in Claude's review of the tests and stubs, and added by the Developer on 2026-11-26. If the switch flipped during the last allowed model call, the guard denied that call's tools, but `ask` then returned the step-limit answer. No data leaked; the answer and the label were wrong. `ask` now checks once more before the step-limit answer (stub hint K3b, test 11a).
