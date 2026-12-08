# ADR-009: When does Temporal come in, and for what?

- **Status:** Decided.
- **Date drafted:** 2026-11-20

## Question

What job does Temporal do in a design about data privacy, and when is it added?

## Why it matters

Temporal runs long tasks that must not be lost: it saves each step, so a task resumes after a crash or a wait. It costs a server to run and a new way of writing code. It should come in only where SCIA has a task like that.

## Jobs Temporal could do

| Job | What it is | Why Temporal fits | When SCIA needs it |
|---|---|---|---|
| A. Waiting for a human yes | Emergency access to an unassigned patient, or an edit to a record, pauses until a second person approves. The wait may last hours. | The paused request survives restarts. Temporal's history records who approved and when. | When emergency access or editing is added. |
| B. Eval runs | Hundreds of model calls that take a long time. | A run that dies resumes where it stopped instead of starting over. | When eval runs get long enough to hurt. |
| C. The chat turn | One question and its tool calls. | Little. A chat turn is short; if it fails, the user asks again. | Not needed. |

## What to leave room for now

The guard returns allow or deny today. Job A adds a third answer: needs approval. Writing the guard so a third answer can be added later costs nothing now.

## What the Developer has said so far

- Unsure at first whether Temporal belongs from day one.
- Then: "Yes, Temporal later."

## Recommendation

Later, starting with job A, together with emergency access. Without a waiting step, Temporal adds nothing to the privacy story.

## Decision

**Decided:** 2026-11-24

**1. When.** Later. Nothing in SCIA today is a long task that must survive a crash or a wait.

**2. For what.** Job A first: waiting for a human yes, together with emergency access to an unassigned patient. Without a waiting step, Temporal adds nothing to the privacy story.

**Not chosen**

- Job B, eval runs: 270 trials take under an hour. A run that dies can be started again.
- Job C, the chat turn: a question is short, and the user can ask again.

### Update, 2026-11-26: record editing is planned, and still needs no Temporal

Picked by the Developer on 2026-11-26 from the design review ([decision log](../devlog/2026-11-26-design-review-decisions.md)). Drafted by Claude for his review. Not built unless a line says so.

This ADR says to reopen "when emergency access or record editing is planned". Record editing is now planned ([ADR-015](015-writes.md)), so the question was looked at again.

- **Still later, and not for writes.** The write goes through the chat, and the confirm is in the page and immediate: the person who asked presses Confirm. Nothing waits, so nothing must survive a crash or a long wait.
- **The guard's third answer, "needs approval", stays unbuilt.** It is for an approval by someone other than the user, such as emergency access. That is the first job that would need Temporal.

### Update, 2026-12-06: durable workflows with Temporal for surgical triage

Picked by the Developer on 2026-12-04 ([decision log](../devlog/2026-12-04-temporal-containers-simulation-decisions.md)) and set as D3, D4, D6, D7 and D10 in the [durable workflows plan](../plans/durable-workflows.md) of 2026-12-05. Drafted by Claude for his review. Serves [PRD](../PRD.md) R20 to R22.

This ADR said to bring Temporal in for the first job that must wait for a person. SCM-style surgical triage is that job: each case waits for a hospitalist to confirm or override, with a reminder, an escalation and a deadline at surgery time ([PRD](../PRD.md) section 2, use case 2). So Temporal comes in now, for that.

- **One workflow per case (D3).** A nightly batch workflow starts one child workflow per case. The workflow ID is the case ID, so a rerun never duplicates a case.
- **"Max 20" (D4).** Cap concurrent model calls; alert above 20 open workflows; never queue or delay a case.
- **Retries (D6).** Temporal owns them; LiteLLM retries are off ([ADR-016](016-cost-per-case.md)).
- **Model calls (D7).** SCIA's own LiteLLM Activities, one per call. A GA agent framework only if its model calls can go through LiteLLM (bake-off B4).
- **Where the server runs (D10).** On its own machine later (a Proxmox VM). For now, the Temporal dev server as a k3s workload on the laptop: built in P01 ([cluster services](../specs/cluster-services.md)).
- **The guard's third answer** ("needs approval") is still not built. Triage's wait is for a review of a model result, not for access; the guard still answers allow or deny.
- Side effects and history are in [ADR-017](017-idempotency-and-payload-codec.md).

### Update, 2026-12-07: worker versioning and heartbeats in use (P07)

Built by Claude in P07 for the Developer's review; nothing here is decided until he reviews it. Spec: [simulation](../specs/simulation.md), rules 8 and 14.

- **Worker versioning, pinned.** The workflow workers run with a build ID (`v1` in git) under the Worker Deployment `scia-triage`. A case stays on the build it started on. New code runs as a second Deployment with a new build ID, made current with `temporal worker deployment set-current-version`. The drill `deploy-mid-wait` showed old cases finishing on the old build and new ones on the new build ([runbook](../../k8s/README.md)).
- **Heartbeats on model Activities.** A 10 s heartbeat timeout, beats every 2 s while the call runs. A worker that dies or loses its network is noticed in about 10 s instead of the 60 s start-to-close.
- **The open-workflow alert** (D4) is a count of open triage workflows from Temporal's visibility store, firing above 20. It is in the simulator for now, not a deployed alert.

_Accepted by the Developer on 2026-12-08, in the M4 prompt._


- **No Temporal code or server for now.**
- **The guard keeps room for a third answer,** "needs approval", next to allow and deny. Nothing is built for it yet.
- **Reopen when:** emergency access or record editing is planned, or eval runs grow long enough that a restart hurts.

### Update, 2026-12-08: bake-off B1 measured (fake model)

Claude built option (b), a careful plain worker on a Postgres job table, and ran the P07 scenarios against it with seed 7 ([memo](../decisions/memos/b1-durable-engine.md), run `b1a`).
- **Safety:** both options lost no case and made no duplicate write or notify.
- **Pinning:** option (b) failed the deploy-while-waiting scenario, because it has no version pinning.
- **Code:** option (b) needs 475 lines of its own engine and worker code; Temporal needs 317.

The provisional default stays **Temporal**. This note is a proposal for the Developer's review, not a decision.

### Update, 2026-12-08: bake-off B4 measured (fake model)

The model calls can go through LiteLLM in `temporalio-openai-agents` 2.0.0 (GA), using `LitellmModel`, which the Agents SDK calls beta. So Claude built the triage steps on it ([memo](../decisions/memos/b4-agent-framework.md), run `b4c`).
- **Durability:** a SIGKILL repeated only the calls that were cut off, with no duplicate effects.
- **Router:** its calls bypass SCIA's router, so the spend cap is not checked before them, and cost is logged only through a callback SCIA adds.

The provisional default for D7 stays **SCIA's own LiteLLM Activities**. This is a proposal for the Developer's review.

