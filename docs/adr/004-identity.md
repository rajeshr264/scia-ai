# ADR-004: How does SCIA know who is asking?

- **Status:** Decided.
- **Date drafted:** 2026-11-20

## Question

How does a staff member log in, what proves who they are on each request, and whose rights does the assistant use?

## Why it matters

Every guard decision starts from "who is asking". HIPAA's technical safeguards ask for a unique user ID. The starter code has only a role typed on the command line, so its audit log cannot say who looked.

## Options for login

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. Role flag | The role is typed when the program starts, as in the starter code. | Nothing to build. | No user. Anyone can claim any role. Nothing to show in a web page. |
| B. Pick list and signed token | The user picks their name from a list. No password. The server issues a signed token holding the user ID and role. A signed token is a small piece of text the server stamps with a secret; if anyone changes it, the stamp no longer matches. | A unique user on every request and in every audit record. The token check is real and testable. | It does not prove the person is who they picked. That must be said out loud in the demo. |
| C. Real login | A login server with passwords, such as a local Keycloak. | Proves who the user is. | A server to run and configure. Days, not hours. |

## Sub-questions

1. **Token format.** A JWT is the common standard format for a signed token. Use a JWT library, or sign a small token yourself with Python's built-in tools? The first is what production does. The second lets you explain every line.
2. **Lifetime.** How long does a token last? An expiry gives automatic logoff, one of the HIPAA safeguards.
3. **Whose rights does the assistant use?** Proposed: the assistant has no rights of its own. Every tool call runs with the logged-in user's rights, never more.
4. **The second actor.** When a nurse asks a question, the software that fetches the data is SCIA's assistant, not the nurse's own hands. Should the audit record name both: the user who asked, and the assistant that fetched? See [ADR-007](007-audit-log.md).
5. **Agent names.** If more agents come later, each needs a name the log and the rules can use. See the proposed scheme below.

## Proposed agent naming scheme

An agent is a program that takes a task, asks a model, and calls tools. SCIA has one today. The scheme keeps three facts in three separate fields, not in one long name.

| Field | What it says | Example |
|---|---|---|
| `agent_id` | Which agent, named for its job | `scia.records-assistant` |
| `agent_version` | Which version of that agent's code and prompt | `1` |
| `model` | Which model it ran on | the model's own name |

Rules for `agent_id`:

1. **Name the job, not the model or the tool.** Models change; the job stays.
2. **One name, one set of rights.** If two agents need different rights, they get different names, because rules attach to names.
3. **Never reuse a name for a different job.** Old log records must keep their meaning.
4. **Form:** `scia.` then the job in lowercase words joined by hyphens.
5. **Version and model stay out of the name.** They change often and have their own fields.

Three more fields record who started the work and how it was handed on:

| Field | What it says |
|---|---|
| `user_id` | The person who asked. |
| `called_by` | The agent that handed this work on. Empty when the user asked directly. |
| `request_id` | One ID for the typed question and every action taken to answer it. |

With one agent, `called_by` is always empty. With several, following `called_by` from record to record gives the chain from the user's question to the last action.

Later, an agent's rights are the user's rights narrowed by the agent's own limit, never widened.

Production form: each agent gets a unique identifier written as a web-style address, such as a SPIFFE ID, and a credential that proves it. The chain travels in the token itself. SCIA keeps plain text names and no agent credentials.

## What the Developer has said so far

- Login by "a fake token".
- Users and their roles are generated in a file. The user picks their name from a predefined list on the web page.
- No admin role for now.
- Second actor: yes. "If we move to a multi-agent workflow, it is good to record what 'Ana' asked by typing the words and what are all the actions that the agents took."
- Wants an agent naming scheme, because there may be several agents later.
- "Let's build one agent."

## Recommendation

Option B. For sub-question 3: yes, the user's rights and never more. For sub-question 4: yes; it is one extra field and it is the part of identity that agents changed.

## Decision

**Decided:** 2026-11-24

**1. Login.** SCIA uses option B: the user picks their name from a list, with no password. The server issues a signed token holding the user ID and role. The demo says out loud that this doesn't prove the person is who they picked.

**Not chosen**

- Option A, a role flag: there is no user, so the audit log can't say who looked.
- Option C, a real login server: days of work, not hours.

**2. The sub-questions.**

| Sub-question | Answer |
|---|---|
| 1. Token format | A small token signed with Python's own `hmac` (HMAC-SHA256), not a JWT library. Every line can be explained. |
| 2. Lifetime | 15 minutes, with no renewal. This is the "automatic logoff" safeguard. |
| 3. Whose rights | The user's, never more. The assistant has no rights of its own. |
| 4. Second actor | Yes. Every audit record names both the user and the assistant. |
| 5. Agent names | The naming scheme above. The one agent is `scia.records-assistant`, version `1`. |

**3. Rules kept.**

- The role in a token comes from the staff table, never from the page or the question.
- No admin role for now.
- One agent. `called_by` stays empty until a second agent exists.

### Update, 2026-11-26: the role is reread on each request

Picked by the Developer on 2026-11-26 from the design review ([decision log](../devlog/2026-11-26-design-review-decisions.md)). Drafted by Claude for his review. Not built unless a line says so.

- **The gap.** The guard reads the care team live on every tool call. The role is different: it sits in the token, signed at login and good for 15 minutes. A role changed in the staff table takes up to 15 minutes to apply.
- **The pick.** On each request the server rereads the role from the staff table and uses that one. A staff member who is no longer in the table is denied. It costs one query per request.
- **Not chosen:** leaving the window and writing it down.
- **Two tests, with the fake model, no paid calls:**
  1. A nurse on the care team asks a question and the vitals call is allowed. Her care-team row is deleted in a copy of the database. She asks again with the same token. The call is denied as `patient_not_allowed`, and the audit log shows both decisions. This already holds today; the test writes it down.
  2. Her role is changed between two questions. The second question runs with the new role.
- **Login gets an audit record** ([ADR-007](007-audit-log.md)).

## What follows from it

- **Every guard decision starts from the token.** A missing, broken, altered or expired token is denied before anything else (R2, R4).
- **The audit log and the transcript** carry `user_id`, `role`, `agent_id`, `agent_version`, `called_by` and `request_id` ([ADR-007](007-audit-log.md)).
- **The secret** comes from `SCIA_TOKEN_SECRET`, at least 32 bytes. The server won't start without it.
- **Built in:** the [token spec](../specs/token.md) and the [staff-and-care-team spec](../specs/staff-and-care-team.md).
- **Reopen if:** SCIA needs a real login, or a second agent with its own limits on rights.

## Sources

- 45 CFR 164.312, Technical safeguards: https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.312
- "Identity Management for Agentic AI" (arXiv 2510.25819): https://arxiv.org/pdf/2510.25819
- NIST NCCoE, Software and AI Agent Identity and Authorization: https://www.nccoe.nist.gov/projects/software-and-ai-agent-identity-and-authorization
- IETF draft, "AI Agent Authentication and Authorization": https://datatracker.ietf.org/doc/html/draft-klrc-aiagent-auth
- Red Hat, "Wiring zero trust identity for AI agents": https://next.redhat.com/2026/06/10/wiring-zero-trust-identity-for-ai-agents-spiffe-token-exchange-and-kagenti/
