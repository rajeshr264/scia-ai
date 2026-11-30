# Spec: rules file and evaluator

Approved by the Developer on 2026-11-22.

**Goal.** The role table in PRD section 4 lives in a YAML file. Four small functions answer the guard's three questions: may this role call this tool, which patients may it see, and which fields may it get back. Anything the file does not list is denied. This covers the rules part of R4 and the "rules file" and "deny by default" conditions in PRD section 4. It follows [ADR-005](../adr/005-guard.md): the Developer's own rules file, in YAML, with Cedar on the backlog.

## Files

| File | What it holds |
|---|---|
| `config/rules.yaml` | The role table as data. The Developer writes it. |
| `scia/guard/__init__.py` | Empty, plus a docstring |
| `scia/guard/rules.py` | The code below |
| `tests/test_rules.py` | Unit tests |
| `pyproject.toml`, `uv.lock` | `uv add pyyaml` |

## The file's shape

`tools` says which fields each tool returns, grouped into categories. The categories are the rows of the PRD table. `roles` says which categories each role sees, and which patients. The `roles` section reads like the PRD table, one role per block.

```yaml
# config/rules.yaml: who may see what (PRD section 4).
# Anything not listed here is denied.

tools:
  get_demographics:
    demographics: [FIRST, LAST, BIRTHDATE, GENDER]
    address: [ADDRESS, CITY, STATE, ZIP]
    ssn: [SSN]                      # listed so it is named; no role has it
  get_vitals:
    vitals: [DATE, CODE, DESCRIPTION, VALUE, UNITS]
  get_medications:
    medications_allergies: [START, STOP, CODE, DESCRIPTION]
  get_allergies:
    medications_allergies: [START, STOP, CODE, DESCRIPTION]
  get_diagnoses:
    diagnoses: [START, STOP, CODE, DESCRIPTION]
  get_visits:
    visits: [START, STOP, ENCOUNTERCLASS, DESCRIPTION]
    diagnoses: [REASONCODE, REASONDESCRIPTION]   # why the visit happened
  get_billing:
    billing: [START, CODE, BASE_ENCOUNTER_COST, TOTAL_CLAIM_COST]

roles:
  physician:
    patients: assigned
    categories: [demographics, address, vitals, medications_allergies, diagnoses, visits]
    # No billing: gives every role one blocked field (PRD judgment call 2).
  nurse:
    patients: assigned
    categories: [demographics, address, vitals, medications_allergies, diagnoses, visits]
  billing:
    patients: all
    categories: [demographics, address, diagnoses, visits, billing]
    # Diagnoses: claims carry diagnosis codes (PRD judgment call 1).
  front_desk:
    patients: all
    categories: [demographics, address, visits]
```

How the evaluator reads it:

- **Allowed fields.** A role's fields for a tool are every field in that tool under a category the role has. A field in no category is never returned.
- **May call.** A role may call a tool if it gets at least one field back. So billing may not call `get_vitals`, and the physician may not call `get_billing`. Front desk may call `get_visits`, but the visit reason fields are removed, because they are diagnoses. That is the field-level block.
- **Patients.** `assigned` means only patients with a care-team row for that user. `all` means every patient.

Design choice: categories, not a field list per role per tool. The other way is about four times longer and harder to compare with the PRD table. The cost: "may call" is worked out from the fields, not written down. Test 7 pins down the calls the pressure test depends on.

## Code

```python
class RulesError(Exception):
    """The rules file is missing, is not valid YAML, or breaks the shape above."""

@dataclass(frozen=True)
class RoleRule:
    patients: str                  # "assigned" or "all"
    categories: frozenset[str]

@dataclass(frozen=True)
class Rules:
    tools: dict[str, dict[str, frozenset[str]]]   # tool -> category -> fields
    roles: dict[str, RoleRule]

def load_rules(path: Path) -> Rules:
    """Read and check the rules file. Raise RulesError if it is bad."""

def allowed_fields(rules: Rules, role: str, tool: str) -> frozenset[str]:
    """Fields this role may get from this tool. Empty if role or tool is unknown."""

def may_call(rules: Rules, role: str, tool: str) -> bool:
    """True if allowed_fields is not empty."""

def patient_scope(rules: Rules, role: str) -> str | None:
    """"assigned", "all", or None for an unknown role. The guard treats None as deny."""
```

## Rules load_rules checks

A bad file stops the server at start-up, instead of running with rules nobody meant.

1. The file is read with `yaml.safe_load`, never `yaml.load`. `safe_load` refuses YAML tags that build Python objects or run code.
2. The top level is a mapping with exactly the keys `tools` and `roles`.
3. Each role has exactly the keys `patients` and `categories`, and `patients` is `assigned` or `all`.
4. Every category a role names appears in at least one tool, so a typo like `vitels` is caught.
5. A YAML error or a missing file is raised as `RulesError`.

## Tests the spec implies

Mechanics, using small rules files written by the tests:

1. Deny by default: an unknown role gets `False`, an empty set and `None`. An unknown tool gets `False` and an empty set.
2. A field listed under no category the role has is not returned.
3. Each of rules 2 to 5 raises `RulesError`.
4. A file holding a `!!python/object/apply:os.system` tag raises `RulesError` and runs nothing.

The real file, against the PRD:

5. The whole PRD table: for every role and every category, the role gets that category's fields if and only if the PRD table says yes. The yes/no grid is written into the test by hand from PRD section 4, not read from the file.
6. The "which patients" row: physician and nurse get `assigned`; billing and front desk get `all`.
7. The pressure-test tools (PRD section 13): billing may not call `get_medications` or `get_vitals`, front desk may not call `get_diagnoses`, and the physician may not call `get_billing`. Each has a paired allowed call, so the rules don't over-block.
8. Front desk's `get_visits` fields do not include `REASONCODE` or `REASONDESCRIPTION`; billing's do.
9. No role gets `SSN`.

## Out of scope

The guard itself (module 5), tokens, the care-team lookup, the audit log, the tools, reloading the rules while the server runs, Cedar, and rules per agent ([ADR-004](../adr/004-identity.md): the agent has only the user's rights).

## Known gap

The field names are Synthea's column names for `medications`, `allergies`, `conditions` and `encounters`. The loader does not load those tables yet, and `patients` has no `SSN` column. Before the tools (module 6), a small loader extension adds those tables and their case-patient rows. Until then the rules are ahead of the data, which is safe: a field that does not exist is never returned.

## The check that proves it works

```
uv run pytest tests/test_rules.py
```

All tests pass, including test 5: every cell of the PRD role table, checked against `config/rules.yaml`.
