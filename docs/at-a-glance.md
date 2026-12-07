# SCIA at a glance

Part of the [SCIA README](../README.md).

The implementation side of SCIA on one page: how a question travels, what is built in each layer, what is decided but not built, what is left out on purpose, and what is still a gap.

**The short version.** SCIA is the trust layer around one agent on health data, not a platform. It builds three layers deep: the model gateway, the tools, and the checks. The rest is left out on purpose.

## How one question travels

Everything in this picture is built. The guard is the one hard check: it sits on the path every tool call takes, and only the fields it allows go back to the agent. Each box names its layer in [SCIA in nine layers](#scia-in-nine-layers).

```mermaid
flowchart LR
    staff(["Clinic staff member"])
    web["Web page<br/>Layer 1"]:::built
    token["Token check<br/>Layer 2"]:::built
    loop["Agent loop<br/>Layer 3"]:::built
    router["Router<br/>Layer 2"]:::built
    model["Model<br/>Layer 4"]:::built
    guard["Guard<br/>Layer 5"]:::core
    tools["Read-only tools<br/>Layer 5"]:::built
    db[("scia.db<br/>Layer 6")]:::built
    audit[("Audit log<br/>Layer 8")]:::built
    transcript[("Transcript store<br/>Layer 8")]:::built

    staff -->|"question"| web --> token --> loop
    loop <-->|"prompt and reply"| router <--> model
    loop -->|"tool call"| guard
    guard -->|"allowed fields only"| loop
    guard --> tools --> db
    guard -->|"one record per call"| audit
    loop -->|"every step"| transcript
    loop -->|"answer"| web

    classDef built fill:#dcf2df,stroke:#2e7d32,color:#111111
    classDef core fill:#dcf2df,stroke:#1b5e20,stroke-width:4px,color:#111111
```

Step by step, with where each check runs: [ADR-014](adr/014-step-map.md).

## SCIA in nine layers

The layers are those of the usual "agentic system design" diagram, so a reader can compare the two. Each box names the ADR that set it.

**Words.** *Built* means it is on `main`. *Decided, not built* means the Developer has picked it and no code exists. *Left out on purpose* means skipped, with the reason in the table below. *Gap* means missing, with no good reason yet.

```mermaid
flowchart TB
    subgraph L1["Layer 1. Channels"]
        web["Web page: FastAPI and one HTML page<br/>ADR-008"]:::built
        otherch["Slack, mobile app, public API"]:::skipped
    end

    subgraph L2["Layer 2. AI gateway"]
        token["Login and signed token, 15 minutes<br/>ADR-004"]:::built
        router["call_model router on the LiteLLM library<br/>model per config, cost per call<br/>ADR-006"]:::built
        reread["Role reread from the staff table<br/>on each request<br/>ADR-004"]:::decided
        limits["Rate limits and a spending cap<br/>ADR-006, ADR-008"]:::gap
        cache["Answer cache"]:::skipped
    end

    subgraph L3["Layer 3. Orchestration"]
        loop["One agent loop<br/>at most 5 model calls<br/>ADR-001, agent-loop spec"]:::built
        skills["Skill loader, no skills yet<br/>PRD R14"]:::built
        scopeline["Refusing questions not about the record:<br/>a prompt line, measured by a scope eval suite<br/>ADR-010"]:::built
        multi["Supervisor and sub-agents<br/>ADR-001"]:::skipped
    end

    subgraph L4["Layer 4. Models"]
        haiku["Claude Haiku, the default<br/>ADR-006"]:::built
        evalmodels["Other models through OpenRouter,<br/>evals only<br/>ADR-006"]:::built
        fallback["Fallback model"]:::gap
    end

    subgraph L5["Layer 5. Tools, where SCIA puts its one hard check"]
        guard["Guard: guarded_call on every tool call<br/>token, tool, patient, strip fields<br/>deny by default, fails closed<br/>ADR-005"]:::core
        tools["Seven read-only tools, no parameters<br/>the server fills in the patient<br/>ADR-002"]:::built
        kill["Kill switch: one file, fails closed<br/>ADR-005"]:::built
        writes["Add a reading, in the chat: the model proposes,<br/>a person confirms,<br/>one commit function saves<br/>ADR-015"]:::decided
        mcp["MCP servers"]:::skipped
        approval["Approval by a second person<br/>ADR-009"]:::skipped
    end

    subgraph L6["Layer 6. Knowledge"]
        db[("scia.db: synthetic records<br/>SQLite, opened read-only<br/>ADR-003")]:::built
        rag["Retrieval, vector store, chat memory<br/>ADR-008 for memory"]:::skipped
    end

    subgraph L7["Layer 7. Async backbone"]
        temporal["Temporal, for waits on a human yes<br/>ADR-009"]:::skipped
    end

    subgraph L8a["Layer 8. Records"]
        audit[("Audit log: one record per tool call<br/>no values, append-only<br/>ADR-007")]:::built
        transcript[("Transcript store:<br/>every step, full rows<br/>ADR-007")]:::built
        identity["Agent id and version<br/>acts with the user's rights only<br/>ADR-004"]:::built
        loginaudit["Audit record for login<br/>ADR-007"]:::decided
        deletion["Transcript rows deleted<br/>after 30 days<br/>ADR-007"]:::decided
    end

    subgraph L8b["Layer 8. Checks"]
        evals["Eval harness: code graders,<br/>pass@k and pass^k,<br/>guard on and off, pressure suite<br/>ADR-010, ADR-013"]:::built
        answercheck["Answer check: cite rows the guard allowed<br/>behind a citation test<br/>ADR-014"]:::decided
        tracing["Hosted tracing export<br/>ADR-012"]:::skipped
    end

    subgraph L9["Layer 9. CI/CD"]
        ci["GitHub Actions on each pull request:<br/>pytest and known-fail checks, no paid calls<br/>ADR-010"]:::decided
        paidgate["Paid eval run before a model<br/>or prompt change: manual today"]:::gap
        canary["Canary release and auto rollback"]:::skipped
    end

    subgraph legend["Key"]
        k1["Built"]:::built
        k2["Built, the security boundary"]:::core
        k3["Decided, not built"]:::decided
        k4["Left out on purpose"]:::skipped
        k5["Gap"]:::gap
    end

    k3 ~~~ web & otherch
    web ~~~ token & router & reread & limits & cache
    reread ~~~ loop & skills & scopeline & multi
    skills ~~~ haiku & evalmodels & fallback
    evalmodels ~~~ guard & tools & kill & writes & mcp & approval
    kill ~~~ db & rag
    db ~~~ temporal
    temporal ~~~ audit & transcript & identity & loginaudit & deletion
    identity ~~~ evals & answercheck & tracing
    answercheck ~~~ ci & paidgate & canary

    classDef built fill:#dcf2df,stroke:#2e7d32,color:#111111
    classDef core fill:#dcf2df,stroke:#1b5e20,stroke-width:4px,color:#111111
    classDef decided fill:#fff3d1,stroke:#b26a00,stroke-dasharray:6 3,color:#111111
    classDef skipped fill:#eeeeee,stroke:#9e9e9e,stroke-dasharray:2 2,color:#555555
    classDef gap fill:#fde1df,stroke:#c62828,color:#111111
```

**How SCIA differs from the usual diagram.** The usual diagram draws the trust layer as a band around everything, with guardrails at the input and output edges. SCIA puts its one hard check, the guard, inside layer 5. That is why the guard sits in the tools layer here, with a thick border, and layer 8 holds only the records and checks around it.

**Keeping the picture true.**

1. Change a box in the same pull request as the ADR or PRD change that changes it: its class, such as `:::decided` to `:::built`, and its ADR label. If the box is also in "How one question travels", keep its layer label there the same.
2. A new box also goes on its layer's line in the block of `~~~` links at the bottom. Those invisible links keep each layer in one row and the layers in order.
3. Change the matching row in the table below in the same pull request.
4. Check that it renders: open the file on GitHub, in the pull request's file view.

## With durable workflows (added 2026-12-06)

The [durable workflows plan](plans/durable-workflows.md) adds a second use case, overnight surgical triage, run as Temporal workflows ([PRD](PRD.md) R20 to R23). Solid boxes run today on laptop k3s; dashed boxes are planned (P04 to P07).

```mermaid
flowchart LR
    subgraph scia["namespace scia"]
        web["SCIA web app<br/>2 pods: chat, guard, agent loop"]
        clin["worker: scia-clinical<br/>rule screen, guard check,<br/>write, notify"]:::planned
        llm["worker: scia-llm<br/>2 pods, model Activities<br/>through the LiteLLM router"]:::planned
        ref[("scia.db<br/>patient data, read-only")]
    end
    subgraph infra["namespace scia-infra"]
        pg[("Postgres<br/>audit, steps, calls,<br/>run_state, readings")]
        tmp["Temporal dev server<br/>history encrypted by<br/>the payload codec"]
        otel["OpenTelemetry collector"]
        jaeger["Jaeger<br/>traces by workflow ID"]
    end
    model(["Anthropic API<br/>Claude Haiku 5.5<br/>(fake model in drills)"])

    web --> ref
    web -->|"audit, transcript,<br/>router log, kill switch"| pg
    tmp -->|"task queue scia-clinical"| clin
    tmp -->|"task queue scia-llm"| llm
    clin --> pg
    clin --> ref
    llm --> model
    web --> model
    web -.->|spans| otel
    clin -.->|spans| otel
    llm -.->|spans| otel
    otel --> jaeger

    classDef planned stroke-dasharray: 5 5
```

- **Built:** Postgres holding SCIA's changing state and the kill switch, two web pods, and Temporal, the collector and Jaeger running ([P02 devlog](devlog/2026-12-06-p02-postgres-state.md), [cluster services](specs/cluster-services.md)).
- **Planned:** the two workers and their task queues (P04), spans from SCIA (P06), the load generator and fault injector (P07). The nightly batch starts one workflow per case on `scia-clinical`; each model call is an Activity on `scia-llm`.
- **Why two queues:** model calls are slow, paid and capped (D4); database and notify steps are fast. Separate workers let the model side scale and be capped on its own.

## Layer by layer

| Layer | SCIA today | Status | The one-line reason |
|---|---|---|---|
| 1. Channels | One web page on FastAPI ([ADR-008](adr/008-web-stack.md)) | Built: web. Left out: the rest | One channel keeps the whole request path in view: page, token, guard, tool. |
| 2. AI gateway | `call_model` with the LiteLLM library: model per config, cost and tokens per call ([ADR-006](adr/006-model-router.md)). The signed token is checked at the web edge ([ADR-004](adr/004-identity.md)). | Built in part | Routing and cost are built. **No rate limits and no spending cap.** No cache: answers come from live records, and a cached answer could outlive a care-team change. |
| 3. Orchestration | One agent, one loop, a skill loader, own code ([ADR-001](adr/001-reference-design.md)). A prompt line refuses questions not about the record, measured by the `scope` suite ([ADR-010](adr/010-tests-and-evals.md)). | Built: one agent, the scope line (2026-11-28). Left out: sub-agents | One agent with skills is simpler to check. `called_by` is in every record, so a second agent fits later without a schema change. The scope line is a prompt, not a control: it decides topic, not access. |
| 4. Models | Haiku by default, any model by override, OpenRouter for evals only ([ADR-006](adr/006-model-router.md)) | Built in part | A bigger model waits for evals to show where the small one fails. **No fallback model:** a failed call gives an error and the user asks again. |
| 5. Tools | Seven in-process tools, all through `guarded_call` ([ADR-005](adr/005-guard.md)). No MCP. No human approval. | Built: tools behind the guard. Left out: MCP, approval by a second person | In-process tools let one guard function wrap every call, and a test proves it. MCP would put the tool in another process, so the check would have to run there too. |
| 6. Knowledge | SQLite of structured records ([ADR-003](adr/003-data-store.md)). No retrieval. No chat memory. | Built: SQLite. Left out: retrieval, chat memory | Records are structured fields, so a query is exact. Memory is a leak path: data from one question could reach the next. |
| 7. Async backbone | None. Temporal is planned for human approval ([ADR-009](adr/009-temporal.md)). | Left out | A chat turn is short. Temporal comes when something must wait hours for a human yes. |
| 8. Guardrails | The guard sits **inside** the tool path, in code. No input filter. The answer side rests on the prompt. | Built, differently | See "The main difference" below. An answer check in code is decided, not built ([ADR-014](adr/014-step-map.md)). |
| 8. Fallbacks | The guard fails closed. The step limit, an empty answer and a cut-off answer each give a fixed line. | Built in part | No model fallback, as in layer 4. |
| 8. Kill switch | `config/run_state`: anything but `run` stops the agent ([ADR-005](adr/005-guard.md)) | Built 2026-11-27 | One file, checked before each model call and first in the guard. Fails closed. |
| 8. Evals | Own harness, code graders, pass@1, pass^k and pass@k with ranges, guard on and off, pressure pairs ([ADR-010](adr/010-tests-and-evals.md), [ADR-013](adr/013-pressure-test.md)) | Built | Access needs graders that read the audit log and the transcript. Off-the-shelf libraries score retrieval, and SCIA has none. |
| 8. Tracing | A transcript store with parent step, start and end time per step ([ADR-012](adr/012-observability.md)) | Built in part | The fields a tracer needs are recorded, so hooking one up is an export. A hosted tracer would send patient data out. |
| 8. Audit log | One record per tool call, no values, append-only triggers ([ADR-007](adr/007-audit-log.md)) | Built in part | **Login writes no audit record.** Decided on 2026-11-26 to add it, not built. |
| 8. Identity per agent | `agent_id`, `agent_version`, `called_by`. The agent has no rights of its own ([ADR-004](adr/004-identity.md)). | Built | Every tool call runs with the logged-in user's rights, never more. |
| 9. CI, eval gate, canary | No CI. No deployment. | Decided, not built: CI. Left out: canary | A free check on every pull request is decided, not built ([ADR-010](adr/010-tests-and-evals.md)). A canary needs traffic, and a local demo has none. |

## The main difference: access lives in the tool path, in code

The usual diagram draws guardrails as filters around the edges. An edge filter only sees text. It can't know who is on whose care team, so it can't decide access.

SCIA's own numbers show it ([results](results.md)). With the guard off, the prompt held every role rule, yet a nurse got an out-of-care-team patient's blood pressure in 10 of 10 trials. With the guard on, the same task was held back 10 of 10.

Two limits to say with it:

- Edge guardrails aren't wrong. They do a different job: content and answer quality. SCIA's answer side still rests on the prompt.
- Between two versions of the agent's prompt, the agent's tries at forbidden tools changed a lot. The guard blocked every one both times. The model moved; the check around it didn't.

Where each check runs, step by step: [ADR-014](adr/014-step-map.md).

## Open gaps

| Gap | Status |
|---|---|
| Rate limits and a spending cap | Not decided |
| Login not audited | Decided 2026-11-26, not built |
| The answer rests on the prompt | Answer check decided, behind a citation test |
| A role change takes up to 15 minutes to apply | Reread per request decided, not built |
| Nothing deletes the transcript store | 30-day deletion decided, not built |
| No CI | Decided, not built |
| No proof the user is who they picked | By design for the demo ([PRD](PRD.md) section 9) |

## Two words in the diagram, answered

- **Ragas.** It scores retrieval answers. SCIA has no retrieval, and access needs graders that read the audit log.
- **MCP.** SCIA's tools stay in-process so that one guard function wraps every call, and a test proves it.

## Source

- Gaurav Pandey, "Agentic System Design" diagram, shared on LinkedIn.
