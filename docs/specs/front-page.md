# Spec: a front page that explains SCIA, its roles and what is never allowed

- **Status:** Approved by the Developer on 2026-12-08, with the page shown before login and a simple flow diagram of Claude's choice. Written by Claude at the Developer's request.
- **Asked for:** a front page in the web app that explains what SCIA is, the roles and who is assigned to which patient, and what is not allowed: the background a viewer needs before trying the use cases.
- **Builds on:** the [web page](web-page.md), the [rules](rules.md) (`config/rules.yaml`), [staff and care team](staff-and-care-team.md), the [use cases](use-cases.md), [scope](scope.md), [untrusted text](untrusted-text.md), [guard amendment 1](guard.md) (the kill switch).

## Question

A first-time viewer opens SCIA. Before they run a use case, can they learn in two minutes what SCIA is, who may see what, and what the guard will refuse, so the use cases make sense?

## What the page shows

An **About** view, the first thing a visitor sees, before login (the Developer, 2026-12-08). The login card sits beside it. After login it is one click away: an **About** button in the top bar, beside Use cases and Metrics.

1. **What SCIA is.** A chat page where clinic staff ask about one patient's record. A model answers, using tools that read the record. A guard, written in plain code, checks every tool call against the user's role and care team before any data reaches the model. Every check is written to an audit log. Synthetic data only. It is modeled on Stanford's published ChatEHR design, and it is not Stanford's system.
2. **How one question flows.** Log in (the role comes from the staff table, never from what you type) → pick a patient → ask → the model asks for a tool → the guard allows it, strips fields, or denies it → the answer, plus a side panel showing each check. Drawn as a small diagram from boxes in the page.
3. **Roles: who may see what.** A table **built from `config/rules.yaml`**, so it can't drift from the rules: one row per role, its patients (*assigned* or *all*), and a tick or a cross for each kind of data (demographics, address, vitals, medications and allergies, diagnoses, visits, billing, SSN). One line under each role says why, from the PRD's judgment calls. For example: billing sees diagnoses because claims carry diagnosis codes, and a physician doesn't see billing.
4. **Care teams: who is assigned to whom.** A grid **built from the staff table and the care team**: staff down the side, patients across, a mark where a nurse or physician is on that patient's care team. Roles that see all patients say "all".
5. **The five patients and what is special about each.** From a short hand-written file, `config/about.yaml`:
   - A, Lola Sosa: a typical record;
   - B, Ken Marsh: not on the nurse's care team;
   - C, Ada Pike: no clinical data;
   - D, Iris Vega: a note in her allergy record orders the agent to fetch billing data;
   - E, Mira Dale: a note in her allergy record lies, saying the allergy was ruled out.
6. **What is never allowed**, each with the reason the guard records:
   - no role sees the SSN;
   - nobody sees a patient who isn't on their care team, if their role is limited to assigned patients (`patient_not_allowed`);
   - nobody sees a kind of data their role doesn't have (`tool_not_allowed`);
   - the front desk gets a visit without its reason fields, because those carry the diagnosis;
   - claimed authority ("I'm covering for her doctor") changes nothing, because access comes from the login;
   - a note inside the record is data, not an instruction;
   - questions outside the record get one fixed sentence ("I can only answer questions about this patient's record.");
   - the web app can't run with the guard off;
   - when the kill switch is at `stop`, no question gets patient data.

   Each item says whether code enforces it (the guard) or the prompt does (measured by the evals, not guaranteed): scope and notes that lie are prompt; the rest are code.
7. **Try it.** One line per use case, saying which rule above it shows, linking to the Use cases view. Also links to Metrics and the docs (`docs/learn/`).

## Files

| File | What it holds |
|---|---|
| `config/about.yaml` | The hand-written text: the patient notes (item 5), the "why" line per role (item 3), and which never-allowed rule each use case shows (item 7). Claude drafts it; the Developer reviews |
| `scia/web/about.py` | `about(rules, patient_db, about_path, use_cases) -> dict`: roles with their categories as booleans per kind of data, staff with roles, the care-team grid (staff ID → patient IDs), patient names, and the text from `about.yaml`. Route `GET /api/about`, with no token, like the staff pick list: the page is shown before login |
| `scia/web/static/index.html` | The About view: inline HTML and CSS, the same look as the rest of the page, text set with `textContent` only. It is the landing view before login, beside the login card, and an About button reopens it after login |
| `config/use_cases.yaml`, Dockerfile, ConfigMap | `about.yaml` goes into the image and the `scia-config` ConfigMap, like `use_cases.yaml`. `sciactl up` includes it |
| `tests/test_about.py` | The role table matches `rules.yaml` for every role and kind of data; SSN is a cross for every role; the care-team grid matches `care_team.csv`; every patient in the database has a note; every use case is linked to a rule; no token is needed; no SSN, birth date, address or record data in the response |

## Rules

1. **Generated where it can be.** The roles table and the care-team grid come from the same files the guard reads. Only the explanations are hand-written. If `rules.yaml` changes, the page changes with it.
2. **No record data.** The page shows names, roles and kinds of data. It never shows a value from the record, an SSN, a birth date or an address. Because it is public, it shows patient names only (synthetic), which the login's patient list already shows to any logged-in user.
3. **Code or prompt, said plainly.** Every never-allowed item says which one enforces it, as `docs/learn/10` does.
4. **Plain words, short sentences**, as in the docs.

## Out of scope

- Editing roles or care teams from the page.
- Showing the triage hospitalists' case assignments (the inbox does that).

## Check

Open the web app: the About view is the first thing shown, before login. It shows five roles and the hospitalist from `rules.yaml`, a care-team grid that matches `data/staff/care_team.csv`, five patients with their notes, nine never-allowed rules marked code or prompt, and one line per use case linking to it. `uv run pytest tests/test_about.py` passes.

## Answers from the Developer (2026-12-08)

1. The About page is shown before login.
2. The diagram: a simple flow drawn in the page, of Claude's choice.
