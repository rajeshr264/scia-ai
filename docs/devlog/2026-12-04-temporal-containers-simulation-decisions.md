# Decision log: Temporal workflow, containers and simulation, 2026-12-04

The Developer's picks on how SCIA moves to Temporal workflows, containers and a simulated clinic.

- **How he picked:** Claude gave a default for each question. The Developer went with every default.
- **Nothing here is built.** Docs only. Code follows the usual path: spec, tests, then the Developer writes it.

## The picks

| # | Question | Picked | Default or changed |
|---|---|---|---|
| 1 | What story anchors the workflows? | SCM-style surgical triage, modeled on Stanford's published ChatEHR automation (arXiv 2603.17234) | Default |
| 2 | Which roles? | Only the roles the workflows use: scheduler, surgeon, hospitalist, lead hospitalist, anesthesia | Default |
| 3 | What does the README say about the source? | SCIA is modeled on a published design, uses synthetic data, and is not Stanford's system | Default |
| 4 | In what order? | Paper design and laptop Temporal tests before any Proxmox work | Default |
| 5 | Where is the workflow boundary? | One workflow per case; the nightly batch starts one child workflow per case | Default |
| 6 | What does "max 20" mean? | Cap concurrent model calls, and alert above 20 open loops. Never queue a case. | Default |
| 7 | Where does model choice live? | In the workflow, one Activity per model try | Default |
| 8 | Who retries? | Temporal only; LiteLLM retries are off | Default |
| 9 | How are clinical LLM calls made? | Our own LiteLLM Activities, unless a GA agent framework passes the router test | Default |
| 10 | How is patient text kept out of Temporal history? | A payload codec encrypts it | Default |
| 11 | Where does SCIA state live? | Postgres, to be confirmed with the Phase 1 state table | Default |
| 12 | Where does the Temporal server run? | On its own Proxmox VM, with Postgres | Default |
| 13 | Where do the Phase 4 drills run? | On the Proxmox homelab | Default |
| 14 | Which trace backend? | Jaeger; Loki only if time allows | Default |
| 15 | How are traces grouped? | One trace per workflow interaction, joined by workflow ID | Default |
| 16 | How are faults injected? | Seeded, named scenarios, plus one random chaos mode | Default |
| 17 | Which model runs in the drills? | A fake model for failure drills; real models only in cost runs | Default |
| 18 | How is spending capped? | A hard dollar cap per simulation run. The amount is set after the first measured run. | Default |

## Deferred

- **A troubleshooter agent.** Last, and optional.
- **The LLM worker concurrency number.** Set after the first real run.

## Update, 2026-12-06: the plan's decisions D1 to D16

The Developer's [durable workflows plan](../plans/durable-workflows.md) of 2026-12-05 restates these picks as D1 to D16, with a few changes. Recorded by Claude on 2026-12-06. Where a D changes a pick above, the pick stays in the table above, so the history is visible.

| D | Decision | Pick above | Same or changed |
|---|---|---|---|
| D1 | Story anchor: SCM-style surgical triage, modeled on the published ChatEHR automation | 1 | Same |
| D2 | Roles: only those the workflows use (scheduler, surgeon, hospitalist, lead hospitalist, anesthesia), plus the chat roles | 2 | Same, with the chat roles kept |
| D3 | One workflow per case; a nightly batch starts one child workflow per case | 5 | Same |
| D4 | "Max 20": cap concurrent model calls, alert above 20 open workflows, never queue or delay a case | 6 | Same |
| D5 | One model for now (the Haiku model in use), through LiteLLM; each model call its own Activity. Routing is backlog until the model evals | 7 | **Changed:** pick 7 put model choice in the workflow; routing now waits for evals |
| D6 | Retries owned by Temporal only; LiteLLM retries off | 8 | Same |
| D7 | Clinical LLM calls are SCIA's own LiteLLM Activities; a GA agent framework only if its calls go through LiteLLM (bake-off B4) | 9 | Same, with the test named |
| D8 | A payload codec encrypts workflow payloads in Temporal history | 10 | Same |
| D9 | Changing state (audit, transcript, router, readings) moves to Postgres; reference data stays read-only | 11 | **Confirmed**, and built in P02 |
| D10 | Temporal server on its own machine later (Proxmox VM); for now the dev server as a k3s workload on the laptop | 12 | **Changed:** a laptop step first; built in P01 |
| D11 | Trace backend Jaeger; one trace per workflow interaction, joined by workflow ID | 14, 15 | Same |
| D12 | Faults: seeded, named scenarios plus one random chaos mode | 16 | Same |
| D13 | A fake model for drills; real models only in marked runs; a daily spend cap ($5 a day, plan rule A4) | 17, 18 | **Changed:** a daily cap of $5 in place of a per-run cap set later |
| D14 | `/ready` uses read-only checks, no write locks, no model calls; `scia.db` mounted read-only; LiteLLM pinned, price list checked | (new) | New; built in E1, E2 and P01 |
| D15 | SCIA fails closed: a tool call that can't be audited is denied | (new) | New in this log; built since module 10, checked against Postgres in P02 |
| D16 | Code and tests are written by Claude Code, including code waiting in snippet blocks; the Developer owns specs, architecture decisions, paid-run approvals and docs | (new) | **Changes** "the Developer writes it" at the top of this log; CLAUDE.md updated |

Pick 3 (the README line about the source), pick 4 (the order of work) and pick 13 (Phase 4 drills on the Proxmox homelab) are not restated; the plan keeps them in Part A rule 10, Part C's order and Part D.
