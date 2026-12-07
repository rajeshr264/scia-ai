# ADR-017: How do side effects happen once, and how is patient text kept out of workflow history?

- **Status:** Decided (D8), 2026-12-05, from the Developer's [durable workflows plan](../plans/durable-workflows.md). Drafted by Claude on 2026-12-06; the Developer reviews it. Nothing is built.
- **Date drafted:** 2026-12-06
- **Serves:** [PRD](../PRD.md) R20 (triage workflow), R22 (operational goals: no duplicate side effects), section 9 (HIPAA claims).

## Question

Temporal retries an Activity after a crash, and replays workflow code from history. How does SCIA make sure a result is written once and a hospitalist is notified once? And Temporal stores every input and output in its history: how does patient text stay out of it?

## Why it matters

A duplicate note or a second page to a hospitalist is a real harm in a hospital. Workflow history is a second copy of the data, kept by a different server; storing patient text there in clear would undo the work of the guard and the audit log.

## Options

| Topic | Option | Gain | Cost |
|---|---|---|---|
| Side effects | A. Hope retries are rare | Nothing to build | Duplicates after every crash drill |
| | B. **Idempotency key per step:** workflow ID + step name; the write and the notify refuse a key they have seen | One effect per step, whatever the retries | A unique key column on each target |
| History | A. Clear text | Easy debugging | Patient text on the Temporal server |
| | B. **Payload codec:** encrypt every payload before it leaves the worker | History holds ciphertext only | Key handling; a local decoder for debugging |
| | C. Pass only IDs, read data inside Activities | Little in history | Still leaks results and model output |

## Decision

1. **Idempotency keys (B).** Every side effect, the record write and the hospitalist notify, takes the key workflow ID + step. The workflow ID is the case ID, so a rerun of the nightly batch starts no second workflow for the same case (D3).
2. **Payload codec (B, D8).** Workflow payloads are encrypted in Temporal history. The key is never in git. How to view decrypted data locally for debugging is documented with the codec (P04 task 7).
3. **IDs where they are enough (C) as well:** an Activity that can read by ID does, so less passes through history at all.

## What follows from it

- P04 builds both; its gate checks that history shows no readable patient text, and that a worker kill duplicates no write or notify.
- P07 drill `worker-dies-after-model-reply` checks the repeated call is counted, and the write happens once.
- **Reopen if:** the codec key handling needs a key service SCIA can't run on a laptop.
