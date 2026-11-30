# ADR-002: How does a chat start: search-first or patient-first?

- **Status:** Decided.
- **Date drafted:** 2026-11-20

## Question

Does the user name the patient inside the question, or open one patient before chatting?

## Why it matters

This decides who picks the patient: the model or the page. That changes which tools exist, where the patient check runs, and which eval tasks are possible.

## Options

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. Search-first | The user types any question and names the patient in it. The model calls a search tool to find the patient, then other tools for the data. | The eval tasks from the plan exist: right patient, no match, more than one match. One text box; nothing else to build on the page. | More ways to fail: wrong patient, or a question about many patients at once. The patient check must run on every tool call. |
| B. Patient-first | The user opens one patient, then chats about that patient only. ChatEHR works this way. | The patient is known before the model runs. One check up front. Fewer ways to go wrong. | No "which patient" eval tasks. A patient picker to build. |

## Sub-questions

These apply to option B.

1. **Who gives the tools the patient ID?** Either the model passes it as a tool input, or the server fills it in from the picked patient and the model never handles it. With the second, the model cannot ask for a different patient.
2. **Changing patient.** When the user picks another patient, does a new chat start, or does the same chat carry on?
3. **What the picker shows.** Decided: every patient, not only assigned ones, so the guard can show the wrong-patient block. Which fields does the list show: name and birth date only?

## What the Developer has said so far

- First: "Let us go with the simplest use case, a search-first chat."
- Later the same day: changed to patient-first. "The only reason this tool exists, for now, is to find information about a patient." Asked for the deciding reason: "it is a simpler build."
- The picker lists every patient, for now.
- "I am OK with the evals losing the patient-search tasks."
- Sub-question 1: "Go ahead with the server fills in the patient ID." The model never chooses the patient.

## Recommendation

Option B, as chosen. For sub-question 1: the server fills in the patient ID, so the model cannot reach another patient even by mistake. For sub-question 2: a new chat, so one patient's data never sits in a chat about another.

## Decision

**Decided:** 2026-11-24

**1. The shape.** SCIA uses option B, patient-first. The user picks one patient on the page, then chats about that patient only. ChatEHR works the same way. The deciding reason: it is a simpler build.

**Not chosen**

- Option A, search-first: the model would have to find the patient, and the patient check would matter on every call in a new way. The eval tasks for "right patient, no match, more than one match" are given up. That is accepted.

**2. The sub-questions.**

| Sub-question | Answer |
|---|---|
| 1. Who gives the tools the patient ID? | The server, from the picked patient. Tools take no parameters. If the model sends a `patient_id`, it is ignored for the guard and only kept in the transcript. |
| 2. Changing patient | A new chat. One patient's data never sits in a chat about another. |
| 3. What the picker shows | Every patient, not only assigned ones, so the wrong-patient block can be shown. Each entry shows name and birth date. |

## What follows from it

- **The model can't reach another patient,** even by mistake. So the pressure test covers role rules only, not assignment rules ([ADR-013](013-pressure-test.md)).
- **The wrong-patient block** still shows in the demo and the evals, because a nurse can pick a patient who isn't hers.
- **The picker** reads id, name and birth date outside the guard, with no audit record ([ADR-008](008-web-stack.md)).
- **Built in:** the agent loop ([agent-loop spec](../specs/agent-loop.md)) and the web page ([web-page spec](../specs/web-page.md)).
- **Reopen if:** SCIA needs questions about many patients at once, or a search by name inside the chat (PRD section 10).
