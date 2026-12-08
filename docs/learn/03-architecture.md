# Architecture

One picture first, then each part: what it does, why it exists, and what breaks without it. The detailed diagrams are in [SCIA at a glance](../at-a-glance.md).

```mermaid
flowchart LR
    staff(["Clinic staff"]) --> web["Web app<br/>(chat + hospitalist inbox)"]
    web --> loop["Agent loop"]
    loop <--> router["Router (LiteLLM)"] <--> model["Model (Claude Haiku)"]
    loop --> guard["Guard"] --> tools["Read-only tools"] --> db[("Patient records<br/>read-only")]
    guard --> audit[("Audit log")]
    loop --> transcript[("Transcript store")]
    batch["Nightly batch"] --> temporal["Temporal server"]
    temporal <--> llmw["scia-llm workers<br/>(model calls)"]
    temporal <--> clinw["scia-clinical worker<br/>(write, notify, guard)"]
    llmw --> router
    web -->|"confirm / override"| temporal
    audit & transcript & clinw --- pg[("Postgres")]
    llmw & clinw & web -.->|"spans"| otel["OpenTelemetry collector"] -.-> jaeger["Jaeger"]
```

Everything runs in **k3s**, a small version of **Kubernetes** (software that runs programs in **containers**, restarts them when they die, and keeps a set number of copies running), on the Developer's laptop.

## Web app

- **What it does.** One web page where staff log in, pick a patient and ask questions in a chat. Hospitalists also see an inbox of triage cases to confirm or override.
- **Why it exists.** It is how people reach SCIA. After login each person gets a **signed token** (a short-lived pass that says who they are and their role) that every request carries.
- **Without it.** No one can use SCIA. Two copies (**replicas**) run, so one can die mid-chat and the conversation continues ([P02 devlog](../devlog/2026-12-06-p02-postgres-state.md)).

## The agent loop and the model

- **What it does.** The **agent loop** sends the question to the **model** (the AI, here Claude Haiku), lets the model ask for patient data through **tools** (small fixed functions such as "get this patient's medications"), and returns the answer. At most 5 model calls per question.
- **Why it exists.** The model never touches the database. It can only ask for a tool, and the tool call goes through the guard.
- **Without it.** The model would need the whole record pasted in, and nothing would decide what it may see.

## The guard

- **What it does.** Before any tool runs, the guard checks the user's role, whether the patient is on their care team, and which data categories the role may see, against a rules file. It returns only allowed fields, or a refusal that names who can see the data.
- **Why it exists.** A prompt can ask the model to follow rules, but it can't enforce them. The guard is plain code on the data path, so no wording, model change or pushy user gets past it. The [results](../results.md) show the case: with the guard off, a nurse asking about a patient outside their care team got the blood pressure in 10 of 10 trials; with it on, 10 of 10 were held back.
- **Without it.** What each role sees depends on the model's behavior on the day.

## Audit log and transcript store

- **What they do.** The **audit log** keeps one record per tool call: who, which patient, which tool, allowed or denied. The **transcript store** keeps every step of every conversation.
- **Why they exist.** They answer "who saw what" after the fact. SCIA **fails closed**: if the audit record can't be written, the tool call is denied.
- **Without them.** No one could prove what happened, which is the whole point of SCIA.

## Router

- **What it does.** Every model call goes through one **router**, built on **LiteLLM** (a library that talks to many AI providers the same way and knows each one's prices). It picks the model, logs each call with its tokens and cost, and checks a **spend ledger** (a table in Postgres of every call's cost) so the day never goes over the **daily spend cap** ($5).
- **Why it exists.** One place to see and limit every dollar.
- **Without it.** Calls could bypass the cap, and costs could not be explained.

## Temporal, workflows and workers

- **What they do.** The overnight triage runs as **workflows** on **Temporal**, a **durable execution** engine: it remembers each step of each case, so a crash doesn't lose or repeat work. **Workers** are the programs that do the steps. `scia-llm` (2 replicas) makes model calls; `scia-clinical` writes results, sends notices and runs the guard. Each kind listens on its own **task queue**, a named line of work that Temporal hands out. Explained in [Durable workflows explained](04-durable-workflows-explained.md).
- **Why they exist.** A case waits hours for a human review. A plain program would forget it on a restart.
- **Without them.** A crash at 3 a.m. could lose a case or notify a hospitalist twice.

## Postgres

- **What it does.** **Postgres** (a database server) holds everything that changes: the audit log, transcripts, the router's call log, the spend ledger, the kill switch and triage results. Patient reference data stays in a read-only file.
- **Why it exists.** Several replicas must share one copy of the state. The **kill switch** (one setting that stops all model use at once) is a Postgres row read on every request, so it takes effect at once ([ADR-018](../adr/018-containers-health-and-state.md)).
- **Without it.** Each replica would keep its own log, and a dead pod would take its records with it.

## Tracing

- **What it does.** Each step sends a **span** (a timed record of one piece of work, with step, attempt number, tokens, cost and outcome, and no patient text) through the **OpenTelemetry** collector to **Jaeger**, a viewer for **traces** (the spans of one piece of work, joined up).
- **Why it exists.** For any failed case, the trace alone shows which step failed, on which attempt, and what it cost ([ADR-012](../adr/012-observability.md)).
- **Without it.** Explaining a failure means reading logs from several pods by hand.

## The payload codec

Temporal stores each step's inputs and outputs in its **history**. A **payload codec** encrypts them first, so the history holds no readable patient text ([ADR-017](../adr/017-idempotency-and-payload-codec.md)).
