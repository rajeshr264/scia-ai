# Decision log: Temporal workflow, containers and simulation, 2026-12-04

The Developer's picks on how SCIA moves to Temporal workflows, containers and a simulated clinic.

- **How he picked:** Claude gave a default for each question. The Developer went with every default.
- **Numbering:** the numbers are the Developer's own. There are no picks 2 and 3 in this round.
- **Nothing here is built.** Docs only. Code follows the usual path: spec, tests, then the Developer writes it.

## The picks

| # | Question | Picked | Default or changed |
|---|---|---|---|
| 1 | What story anchors the workflows? | SCM-style surgical triage, modeled on Stanford's published ChatEHR automation (arXiv 2603.17234) | Default |
| 4 | Which roles? | Only the roles the workflows use: scheduler, surgeon, hospitalist, lead hospitalist, anesthesia | Default |
| 5 | What does the README say about the source? | SCIA is modeled on a published design, uses synthetic data, and is not Stanford's system | Default |
| 6 | In what order? | Paper design and laptop Temporal tests before any Proxmox work | Default |
| 7 | Where is the workflow boundary? | One workflow per case; the nightly batch starts one child workflow per case | Default |
| 8 | What does "max 20" mean? | Cap concurrent model calls, and alert above 20 open loops. Never queue a case. | Default |
| 9 | Where does model choice live? | In the workflow, one Activity per model try | Default |
| 10 | Who retries? | Temporal only; LiteLLM retries are off | Default |
| 11 | How are clinical LLM calls made? | Our own LiteLLM Activities, unless a GA agent framework passes the router test | Default |
| 12 | How is patient text kept out of Temporal history? | A payload codec encrypts it | Default |
| 13 | Where does SCIA state live? | Postgres, to be confirmed with the Phase 1 state table | Default |
| 14 | Where does the Temporal server run? | On its own Proxmox VM, with Postgres | Default |
| 15 | Where do the Phase 4 drills run? | On the Proxmox homelab | Default |
| 16 | Which trace backend? | Jaeger; Loki only if time allows | Default |
| 17 | How are traces grouped? | One trace per workflow interaction, joined by workflow ID | Default |
| 18 | How are faults injected? | Seeded, named scenarios, plus one random chaos mode | Default |
| 19 | Which model runs in the drills? | A fake model for failure drills; real models only in cost runs | Default |
| 20 | How is spending capped? | A hard dollar cap per simulation run. The amount is set after the first measured run. | Default |

## Deferred

- **A troubleshooter agent.** Last, and optional.
- **The LLM worker concurrency number.** Set after the first real run.
