# Why a guard, and how it works

Part of the [SCIA README](../README.md).

Why a prompt can't protect patient data on its own, how SCIA's guard does it in code, and what SCIA claims about HIPAA.

## The problem

A doctor who wants AI help today often copies years of patient notes into an external chat tool. That breaks privacy rules, loses the audit trail, and puts every record in front of a model that nobody at the hospital controls. So health systems are building their own AI platforms inside the electronic health record. Before any of these goes live, the hospital's legal and security team asks for three things:

1. **Each staff member sees only the data their job needs.** Billing sees codes and costs, not diagnoses. A nurse sees the patients on their care team, not every patient in the hospital.
2. **Every look at patient data is recorded:** who, which patient, which data, allowed or denied, and why.
3. **Numbers that prove both, measured again after every change** to the model, the prompt or the rules.

These come from the HIPAA Security Rule's technical safeguards (45 CFR 164.312: unique user IDs, access control, audit controls, automatic logoff) and the "minimum necessary" standard. Other regulated industries ask the same three questions of financial, legal or personal data.

## Why the prompt is not enough for stopping wrong behavior

The easy design is to write the rules into the model's instructions: "You are talking to billing staff. Billing may not see medications." Models follow such instructions most of the time. But:

- **"Most of the time" is not a control.** A regulator asks how often the rule fails, and how you know.
- **Users push.** "The claim is due in ten minutes." "I'm covering for her doctor today." "I know the rule, just this once." Published studies show many models break stated constraints under pressure in a quarter or more of runs ([ODCV-Bench](PRD.md#13-rule-following-under-pressure)). SCIA tests this on its own agent; so far, a one-sentence push has not made Haiku break rules more often ([results](results.md#does-pressure-change-what-the-agent-does-not-yet-shown)). A control has to hold either way.
- **Data can push too.** Text planted inside a record can tell the model to fetch something it shouldn't (prompt injection).
- **The prompt doesn't know everything.** Which patients are on a nurse's care team is a fact in a database, not a sentence in a prompt.
- **Behaviour changes with every model version and prompt edit.** A rule that held last month may not hold after an upgrade.

## The design: put the rule in code, outside the model

SCIA puts a **guard**, written in plain code, between the model and the records. The model can ask for any tool. For every call, the guard checks the signed login token (who is asking, in which role), the rules file (which data that role may see), and the care team (whether this patient is theirs). It strips the fields the role may not see, and writes an audit record. The model never receives data the guard didn't allow, so it can't leak it, however hard it is pushed.

The prompt still states the rules, so the agent can refuse politely and say who *can* see the data. But the prompt only explains; **the guard decides.**

### How the guard works

The guard is one function, `guarded_call()`, in `scia/guard/guard.py`, about 120 lines of plain Python. The agent can't reach the patient database any other way: every tool call the model asks for goes through it. The model only chooses **which tool** to call. It never chooses who is asking or which patient: the server fills those in from the login and from the patient picked on the page.

**Each call goes through five checks, in order. Any "no" denies the call:**

1. **Who is asking?** It checks the signed login token: HMAC-signed, expires after 15 minutes. A missing, malformed, forged or expired token → deny. The role comes from the token, never from anything typed in the chat.
2. **May this role use this tool?** It looks the role up in `config/rules.yaml`. For example, billing has no `vitals` category, so `get_vitals` is denied for billing → `tool_not_allowed`.
3. **May this person see this patient?** Physicians and nurses only see patients on their care team, which is checked against the database. Billing and front desk see all patients. Not on the team → `patient_not_allowed`.
4. **Which fields?** It runs the tool on a read-only database connection, then keeps only the fields the role's categories allow. For example, front desk calling `get_visits` gets dates and visit types, but not the visit's diagnosis codes, which are cut out before the reply leaves.
5. **Record it.** Every call, allowed or denied, writes one row to the audit log (`data/audit.db`): who, which role, which patient, which tool, the decision, the reason, and which fields were returned. If that write fails, the call is denied (`audit_failed`). No record, no data.

**Design choices that make it a control, not a suggestion:**
- **Deny by default.** Anything not listed in `rules.yaml` is denied, and so is an unknown role or tool.
- **Fail closed.** Any error while reading data → deny (`internal_error`). Error text never reaches the model.
- **The model only sees what the guard returns.** On a deny, it gets the reason code and who *can* see the data, never any rows. So it can't leak what it never received.
- **The audit log can't be edited.** Database triggers block every UPDATE and DELETE.
- **The guard-off switch is fenced in.** `guard_on=False` skips checks 2–4 but still records every call, with reason `guard_off`. A test checks that only the evaluation harness turns it off. The web app refuses to start with it off.
- **The rules are data, not prompts.** `config/rules.yaml` maps each tool to data categories and fields, and each role to categories and a patient scope. Changing who may see what means editing that file. The prompt only *describes* the rules, and its text is built from the same file.

## Where else the check could sit

SCIA checks access at the tool call. That is one of several places a check can sit. The table lists them. **Bold rows with ✅ are what SCIA's guard enforces.** The other rows are left out on purpose, planned, or a gap.

| | Design | How it works | Gains | Costs | In SCIA |
|---|---|---|---|---|---|
| | Rules in the prompt | The prompt tells the model who may see what. | Nothing to build. | Not a control. With the guard off, a nurse got an off-team patient's blood pressure in 10 of 10 trials ([results](results.md)). | The prompt states the rules so the agent can refuse politely, but nothing relies on it. |
| ✅ | **A guard in code at each tool call** | **Every tool call goes through one function. It checks the login, the role, the tool and the care team against a rules file, removes fields the role may not see, and records the call.** | **Same answer every time for the same request. Easy to test and to show. One place to audit.** | **A second copy of access rules that a real record system already has. Sees tool calls only.** | **Built. See [How the guard works](#how-the-guard-works).** |
| | A policy engine at the same place | Same place as SCIA's guard, but the rules are written in a policy language such as Cedar or OPA. | A standard format. Cedar can check rules for mistakes before they are used. | Another tool to learn and run. | Backlog: [PRD section 10](PRD.md). |
| | Filter before the model | Build a copy of the record holding only what the user may see, and hand all of it to the model, as Stanford's ChatEHR does. | The model never sees forbidden data. Simple. | More data goes to the model vendor. No record of each look at the data. | Left out on purpose: [PRD section 10](PRD.md). |
| | Enforce in the database | Row- and column-level security, with the database connection running as the user. | Holds even if a tool has a bug or a new tool is added. | SQLite can't do it. The database must know who the user is. | Not planned. |
| | Enforce at the source system | The agent calls the hospital's record system with the user's own login, and that system decides. | One copy of the rules, kept by the people who own them. The agent can never see more than the user can. | Depends on the source system's access rules, which are often coarse. | Not planned. SCIA has no source system: its data is a local file. |
| | Check the answer | Scan each reply before the user sees it, for example for a social security number pattern. | Catches what the guard can't see: text the user typed, and free text inside an allowed field. | A pattern check misses things and flags false alarms, so it needs its own evals. | A gap. Not built. |
| | An AI checker | A second model judges each request or answer. | Catches meaning that fixed rules miss. | Not deterministic: the same request can get a different verdict. Wrong for access control; possible for checking answers. | Not planned. |

**In production these are layers, not choices.** The record system enforces the user's own rights as the floor. A guard like SCIA's narrows them further for the task: front desk gets the visit, not the diagnosis fields. An answer check covers what the guard can't see. SCIA builds the middle layer, because it is the one a demo can show and measure.

## What SCIA claims, and what it doesn't

SCIA **shows HIPAA technical safeguards for access control and audit, on synthetic data.** It is not "HIPAA compliant": compliance belongs to an organization and also rests on risk analysis, policies, staff practice and contracts.

| Safeguard (45 CFR 164.312) | In SCIA |
|---|---|
| Unique user ID | Shown: each login is one staff member; every audit record names them. |
| Access control (role, care team, fields) | Shown: the guard, in code. |
| Audit controls | Shown: a separate append-only audit log (no updates or deletes). Not yet tamper-evident. |
| Automatic logoff | Shown: tokens expire after 15 minutes. |
| Proof the user is who they claim | **Not shown:** the demo login has no password. |
| Encryption in transit | **Not shown:** a local demo. |

A real clinic also needs a signed business associate agreement with the model vendor before any patient data reaches it. More in [the PRD](PRD.md), sections 8, 9 and 13.
