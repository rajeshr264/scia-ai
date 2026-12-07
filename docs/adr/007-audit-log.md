# ADR-007: What does the audit log record, and where?

- **Status:** Decided.
- **Date drafted:** 2026-11-20

## Question

What goes in each audit record, where are records kept, and what does the log not protect against?

## Why it matters

HIPAA's technical safeguards ask a clinic to record and review activity in systems that hold patient data. The audit log is how a compliance team answers "who looked at this patient, and were they allowed?" It is also a store of sensitive facts itself.

## Proposed record (PRD R5)

Time, user ID, role, patient ID, tool, decision, reason, names of fields returned. Field names only, never field values.

Added after the Developer's yes to the second actor (see [ADR-004](004-identity.md) for the naming scheme): `agent_id`, `agent_version`, `called_by` and `request_id`.

## Proposed request record

One record per typed question: `request_id`, time, user ID, and the words the user typed. Every audit record for that question carries the same `request_id`. From one ID a reviewer can pull what the user asked and every action taken to answer it.

The typed words usually name a patient, so this record holds patient data. Where it is kept is sub-question 2.

## Options for storage

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. JSON lines file | One record per line in a text file. The starter code does this. | Simple. Easy to read and to show on screen. | Anyone with the file can edit it. No queries. |
| B. Table in the patient database | An audit table in the same SQLite file. | Queries, such as "all blocks for this patient". | Rebuilding the patient data wipes the log unless handled. Mixes the watched data with the watcher. |
| C. Separate SQLite file | A second database file just for audit. | Queries, and the log survives a data rebuild. | Two files to manage. |

## Options for tamper evidence

| Option | What it is | What you gain | What it costs |
|---|---|---|---|
| A. None | Say plainly that the log can be edited. | Nothing to build. | A known gap to state in the demo. |
| B. Hash chain | Each record stores a fingerprint of the record before it. Changing an old record breaks every later fingerprint, and a check script finds the break. | Shows tampering. About 15 lines. A strong talking point. | It shows tampering; it does not prevent it. |
| C. Write-once storage | Storage that refuses changes. AWS's design uses this, with records kept for six years. | Prevents tampering. | Cloud service; not for a local demo. |

## Sub-questions

1. **The second actor.** The Developer said yes. The fields are in the proposed record above.
2. **The question text.** The Developer wants the typed words recorded. Are they kept inside the audit log, or in a separate transcript store linked by `request_id`? Inside is simpler to read. Separate keeps patient names out of a log that many people may read and that is kept for years.
3. **Transcripts for evals.** Eval runs save full prompts and replies. Those hold patient data. Where do they live, and are they kept out of git?
4. **Blocked calls.** Record them with the same fields as allowed calls, plus the reason. Agreed?
5. **Who reads the log?** Is there a way to view it in the demo: the side panel only, or a query too?

## What the Developer has said so far

- Accepted [PRD](../PRD.md) draft 3, which holds R5.
- Wants the log to show what the user typed and every action the agents took.
- Sub-question 2: "Let's record what Ana said and the agent actions in a separate transcript store linked by `request_id`."
- Confirmed the two views: the audit log holds one values-free record per data access; the transcript store holds the typed words, each step with its full result, and the answer. Both carry the same `request_id`.
- Storage: "The audit log and the transcript store get their own SQLite files so they can be queried separately."
- Tamper evidence: backlog for later, in a limited way. See the [PRD](../PRD.md) backlog for what it is and why.
- Wants an observability tool later. See [ADR-012](012-observability.md).

## Recommendation

Storage: option C, as chosen, with a second file for transcripts. Tamper evidence: option A stated out loud in the first build, then option B from the backlog. Still open: sub-question 3 (transcripts kept out of git) and sub-question 5 (how the log is viewed in the demo).

## Decision

**Decided:** 2026-11-24

**1. Storage.** Option C: the audit log is its own SQLite file, `data/audit.db`. A second file, `data/transcript.db`, holds the transcript store. Both carry the same `request_id`.

**2. Tamper evidence.** Option A in the first build, said out loud in the demo. Option B, a hash chain, is on the backlog (PRD section 10).

**Not chosen**

- A JSON lines file (storage A): no queries.
- A table in the patient database (storage B): a rebuild would wipe it, and it mixes the watched data with the watcher.
- Write-once storage (tamper C): a cloud service, not for a local demo.

**3. What each holds.**

- **The audit log:** one record per tool call, with time, request ID, user ID, role, agent ID, agent version, called by, patient ID, tool, decision, reason, and the **names** of the fields returned. Never field values.
- **The transcript store:** the typed question, each step with its full result, and the answer. Each step has a start time, an end time and the step that caused it. It holds patient data.

**4. The sub-questions.**

| Sub-question | Answer |
|---|---|
| 1. Second actor | Yes ([ADR-004](004-identity.md)). |
| 2. The question text | In the transcript store, not the audit log. Patient names stay out of a log that many people read. |
| 3. Transcripts for evals | In the transcript store. Every `.db` file stays out of git. |
| 4. Blocked calls | Recorded with the same fields as allowed ones, plus the reason. |
| 5. Who reads the log | The side panel shows the guard's decisions for the last question, sent back with each answer. No endpoint reads the log by request ID ([ADR-008](008-web-stack.md)). |

### Update, 2026-11-26: where record content sits, deleting transcripts, and login

Picked by the Developer on 2026-11-26 from the design review ([decision log](../devlog/2026-11-26-design-review-decisions.md)). Drafted by Claude for his review. Not built unless a line says so.

**1. Every place outside `scia.db` that holds record content.** "Record content" means values such as a blood pressure or a medication, not only names. Read from the code at 06038ef, not run.

| Where | What reaches it | Status |
|---|---|---|
| Transcript store (`data/transcript.db`, `data/eval_transcript.db`) | The typed question, every allowed row, the model's text, the answer | By design (R5a) |
| The same, in guard-off eval runs | Raw rows, every column, SSN included | Synthetic only; kept as it is ([ADR-005](005-guard.md)) |
| `data/evals.db`, grader notes | A leaked or missing value, such as `leaked: lisinopril` | By design; now written down |
| Console: `run_evals.py --show-failures` | Each failed trial's question, tool rows and answer | The Developer's own debugging step |
| Console: `run_evals.py --review` | Question, answer, grader notes; full tool rows on request | The Developer's own review step |
| `.sessions/` (coding-session archive) | Whatever the coding assistant read, rows included | Out of git, by design |
| Server console when a model call fails | The provider's error text | Possible, not proved; being closed ([ADR-006](006-model-router.md)) |
| LiteLLM debug logging | Every prompt, if someone turns it on | Ruled out ([ADR-006](006-model-router.md)) |

**Clean:** the audit log (field names and IDs, never values), the router log (counts, cost, error class name), and the server's access log (path and status, no body).

**2. The transcript store gets a deletion rule.**

- Web transcript rows older than 30 days are deleted when the server starts.
- Eval transcripts are kept with their run and deleted when the run is deleted.
- The store still keeps each allowed row in full.
- **Not chosen: references in place of rows.** It would store far less patient data. But the Developer's `--review` step reads full rows to label trials, replay would break whenever `scia.db` is rebuilt, and rows that were never stored can't be brought back. Before this is looked at again, list every reader of `steps_for_request`.

**3. Login gets an audit record.** It holds the time, user ID and role. HIPAA's audit controls expect logins to be recorded. A login has no patient and no tool, so its shape is a question for the spec.

**4. Two reads stay out of the audit log.**

- **The patient picker:** every role may see id, name and birth date, and a list isn't a look at one patient's record ([ADR-008](008-web-stack.md)).
- **`load_skill`:** it reads repo files with no patient data, and the transcript records it.

**5. New reasons and events to come.** A denial by the kill switch is recorded with reason `stopped` ([ADR-005](005-guard.md)). The write path adds proposed, confirmed, committed, discarded, expired and denied, with field names and never values ([ADR-015](015-writes.md)). Its pending table will hold patient values and joins the table above when it is built.

**6. The scope of the masking backlog.** "Clean logs and eval results" in [ADR-011](011-pii-masking.md) means the first five rows of the table above.

### Update, 2026-12-06: the audit log and transcript move to Postgres

Drafted by Claude for the Developer's review, under decision D9 of the [durable workflows plan](../plans/durable-workflows.md) (task P02). Specced in [postgres state](../specs/postgres-state.md).

- **Storage, point 1.** When `SCIA_DATABASE_URL` is set, the audit log is table `audit` and the transcript is table `steps` in one Postgres database, next to the router log (`calls`), the kill switch (`run_state`) and the future readings table (`readings`). Separate tables, each written only by its own module. Without the URL, the SQLite files as before: tests and evals still use them.
- **Tamper evidence, point 2, unchanged in kind.** Option A, now as Postgres triggers: `UPDATE`, `DELETE` and `TRUNCATE` on `audit` and `readings` raise an error. A database owner can still drop a trigger; the hash chain (option B) stays on the backlog.
- **Fail closed (D15), unchanged.** An audit write that fails, Postgres down included, denies the tool call with `audit_failed`. Checked by a test with an unreachable database, and in the drill: with Postgres down, `/ready` said `audit_db`, both pods left the Service, and a question got a 503 and no patient data.
- **Records survive a pod.** In the drill, one of two web pods was deleted during 40 questions: 40 answers, and 40 requests with audit rows in Postgres ([P02 devlog](../devlog/2026-12-06-p02-postgres-state.md)).

## What follows from it

- **Append only, against mistakes.** Two triggers refuse `UPDATE` and `DELETE` on the audit table. This is not tamper evidence: anyone with the file can drop the triggers. The demo says so.
- **Starting up never deletes old records,** so rebuilding the patient data leaves the log alone.
- **The transcript store has no such triggers.** It is a working record, and a clinic would need to delete it on a schedule. The audit log stays the proof.
- **The trace fields** (parent step, start and end time) are ready for an observability tool later ([ADR-012](012-observability.md)).
- **Built in:** the [audit-log spec](../specs/audit-log.md) and the [transcript-store spec](../specs/transcript-store.md).
- **Reopen if:** the hash chain is built, or records must be kept for years.

## Sources

- 45 CFR 164.312(b), Audit controls: https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-C/section-164.312
- AWS, "Architecting HIPAA-compliant AI agents to safeguard health data": https://aws.amazon.com/blogs/publicsector/architecting-hipaa-compliant-ai-agents-to-safeguard-health-data-with-aws/
- AWS, "Building a HIPAA-ready generative AI architecture for healthcare": https://aws.amazon.com/blogs/industries/building-a-hipaa-ready-generative-ai-architecture-for-healthcare-on-aws/
