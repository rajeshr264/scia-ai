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
