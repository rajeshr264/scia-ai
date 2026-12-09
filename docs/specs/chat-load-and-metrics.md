# Spec: one command to bring SCIA up on k3s, a long chat-load simulation, and a live metrics dashboard

- **Status:** Approved by the Developer on 2026-12-08. Written by Claude at the Developer's request. Parts A, B and C built on 2026-12-08 (branch `chat-load-a`); Part D waits on open question 1.
- **Changed while building (2026-12-08):** the command is `scripts/sciactl.py`, not `scripts/scia.py`. A file named `scia.py` in `scripts/` hid the `scia` package from every other script there. The load runner sends each chart-review answer to `POST /api/metrics/cites` and keeps only yes or no (column `cited`). The metrics need Postgres, because they join three tables in one database.
- **Asked for:** the web app always runs on k3s. One command brings it up, with a switch for k3s on the Mac or containers on the Proxmox machines (for more concurrent load). The web app shows a long-running simulation of many chats, with live metrics: the chat metrics in the ChatEHR paper, plus tokens and cost. Local models come later.
- **Builds on:** the [k8s runbook](../../k8s/README.md), the router log (`calls`: tokens, seconds, cost, status per request), the audit log, the shared spend ledger, the [use cases](use-cases.md), the [cost per case](cost-tracking.md) work, and the plan's Part D (Proxmox).
- **Build order:** Part A (the command, Mac only) → Part B (chat load) → Part C (dashboard) → Part D (Proxmox, after open question 1). Each part is its own PR.

## Question

Can a viewer open SCIA, start a long simulation of many staff chatting at once, and watch the numbers a hospital would watch: response times, errors, users and sessions, tasks, tokens and cost? And can the same command run it on the Mac for a demo, or on Proxmox for more load?

## The ChatEHR chat metrics, and what SCIA measures for each

From "Adoption and Use of LLMs at an Academic Medical Center" (Shah et al., arXiv 2602.00074, v2, read on 2026-12-08), sections "Monitoring and Evaluation" (methods and results) and Figures 4 to 6. Stanford monitors the chat UI for **system integrity**, **performance** and **impact**.

| ChatEHR metric (paper) | Stanford's figure | SCIA's measure in this spec | Source in SCIA |
|---|---|---|---|
| Response times (Fig. 4 histogram) | Most queries under 20 s; large records up to 50 s | Latency per question: histogram, p50, p95, p99, over time | load table (client side), router `seconds` |
| Errors and time-outs | Counted, no rate given | Error rate by kind: model error (502), store down (503), time-out, paused | load table, router `status` |
| Daily active users; daily and weekly sessions | About 100 daily users; 2,800+ weekly sessions | Active simulated users, sessions started and finished, per minute | load table |
| Data types used per session (Fig. 4) | Over 50% use outside-hospital data; a third use all types | Record kinds read per session (vitals, medications, visits ...), from allowed tool calls | audit log |
| Tokens per query (Fig. 4); total tokens (Fig. 5) | 35% of queries under 120K tokens; 19B tokens in all | Input and output tokens per question (histogram), tokens per minute, total | router `calls` |
| Unique patient records queried per week | 1,500+ a week | Unique patients per run | audit log |
| Most common tasks (Fig. 6) | Summaries 30.3%, record review 27.6% | Task mix, from the script's own task label (not classified by a model) | load table |
| Single-turn against multi-turn (Fig. 6) | About 75% single, 25% multi | The share of each, set by the run and measured | load table |
| User feedback (thumbs) | About 5% give feedback; two-thirds positive | Not simulated (out of scope): an invented thumbs rate would measure nothing | none |
| Unsupported claims in summaries | 2.33 per summary (0.73 hallucinations, 1.60 inaccuracies) | Chart-review answers that pass the `cites_record` grader. A code check, not the paper's method, and the dashboard says so | the check endpoint |
| LLM API cost | About $1,500 a month; $0.16 a query | Cost per question, per session, per minute, total; spend against the cap | router `calls`, spend ledger |

SCIA adds its own: guard decisions per minute (allowed, denied by reason), and the model each question used (so a local model's run reads the same way later).

## Part A. One command: `scripts/sciactl.py`

| Command | What it does |
|---|---|
| `uv run scripts/sciactl.py up --target mac` | Starts Colima with k3s (4 CPUs, 8 GiB) if it is not running; builds `scia:dev`; applies the namespaces, Secrets check, ConfigMap, Postgres, Temporal, collector, Jaeger, the web app and the workers, by the runbook; waits until ready; forwards the web app to `127.0.0.1:18000`; prints the URL |
| `uv run scripts/sciactl.py up --target proxmox` | The same against the Proxmox cluster (Part D). Until it is set up, it stops with a message naming what is missing |
| `--model fake\|real` | Sets `SCIA_FAKE_MODEL` on the web pods. Default `fake`, as git has it today. `local` comes with B2 |
| `uv run scripts/sciactl.py status --target ...` | Pods, the kill switch, the model setting, today's spend |
| `uv run scripts/sciactl.py down --target ...` | Stops the port-forward and scales SCIA to zero. Leaves data and Postgres in place |

Files: `scripts/sciactl.py`; `config/targets.yaml` (per target: kubeconfig context, image route, node count, the load limits in rule B5); `tests/test_sciactl.py`, with `kubectl` and `docker` replaced by a recorder. No secret is ever printed or written to a file. Secrets must already exist in the cluster, and the command says which are missing.

## Part B. The chat-load simulation

A load run starts many simulated staff, each holding chat sessions with SCIA over a long period, through the same `/api/login` and `/api/ask` as a person.

| File | What it holds |
|---|---|
| `scia/sim/chatload.py` | `plan_sessions(config: LoadConfig, seed: int) -> list[PlannedSession]`: who, which patient, which questions, when (Poisson arrivals). `run_load(config, post, clock) -> LoadSummary`: plays the plan with up to `users` sessions at once and records one row per question |
| `config/chat_load.yaml` | The task mix (rule B2), the share of multi-turn sessions, think time between questions, and the default run sizes |
| `k8s/job-chat-load.yaml` | The run as a Kubernetes Job inside the cluster, so load scales with the target and the Mac's port-forward is not in the path |
| `scripts/sciactl.py load` | `--users 10 --minutes 30 --model fake\|real --budget 1.00 --seed 7 --run-id ...`: starts the Job, follows it, prints the summary |
| Postgres table `chat_load` | Per question: run ID, session ID, turn number, simulated user and role, patient ID, task label, start time, client-side seconds, HTTP status, `request_id`. No question or answer text |
| `tests/test_chatload.py` | The plan is the same for the same seed; the mix and multi-turn share match the config within tolerance; concurrency never passes `users`; the run stops at `--budget`; no text in the table |

### Rules

1. **Same path as a person.** Every simulated question goes through login, the guard, the audit log, the router and the spend ledger. Nothing skips the guard to go faster.
2. **Questions come from scripts, not a model.** The task mix is drawn from the use cases, the eval tasks (summaries, record review, held-back data, off-topic, pressure) and chart reviews, each with a task label. Default mix: about 30% summaries and 28% record review, like the paper's top two tasks, then the rest. About 75% single-turn sessions and 25% multi-turn, as in the paper. The Developer can change the mix in the file.
3. **Model.** `fake` by default: free and repeatable, with a fixed delay so latency curves are not flat. `real` goes through the router and the ledger. Every real run must give `--budget`. The run stops itself when its own spend reaches the budget, and the $5 daily cap still stops all callers. The dashboard shows both. `local` comes after B2.
4. **Rough cost of a real run** (Claude Haiku 5.5; about $0.0004 a question, from the 2026-12-05 timing run; chart reviews cost more): 10 users × 1 question a minute × 30 minutes ≈ 300 questions ≈ $0.12 to $0.25. An estimate is printed before any real run starts.
5. **Limits per target.** The Mac: up to 20 simulated users (2 web pods, 2 model workers). Proxmox: set in `config/targets.yaml` after it is measured. A run asking for more than its target's limit is refused.
6. **No patient text** in the load table, logs or the dashboard. Labels, IDs, counts, tokens, seconds and dollars only.
7. **One load run at a time per cluster.** Load runs and fault drills don't mix (use-cases spec, rule B5).
8. **The kill switch wins.** If SCIA is paused, the run records `paused` answers, stops, and says so.

## Part C. The live metrics dashboard

A **Metrics** view in the web app, refreshed every 5 seconds while a run is live, and after it ends for the run picked from a list.

| File | What it holds |
|---|---|
| `scia/web/metrics.py` | `run_metrics(target, run_id: str, since: str \| None) -> dict`: every number in the table above for one run, from `chat_load`, the router log and the audit log. Route `GET /api/metrics/runs` (the list) and `GET /api/metrics?run_id=...` |
| `scia/web/static/index.html` | The Metrics view: stat tiles (active users, sessions, questions, errors, p50 and p95 latency, tokens, cost, spend against budget and cap) and charts over time (latency, questions and errors per minute, tokens and cost per minute), plus histograms (latency, tokens per question) and breakdowns (tasks, single against multi-turn, record kinds, guard decisions). Drawn as inline SVG, so nothing is loaded from outside the server (the page's existing rule) |
| `tests/test_metrics_api.py` | Each number against a seeded run whose answers are known; no patient text in any response; a token is needed |

### Rules

1. **Every number traces to a table.** The dashboard computes nothing the API doesn't return, and the API reads only stored rows. The same run gives the same numbers after it ends.
2. **ChatEHR's figure beside SCIA's.** Each metric that has a paper figure shows it in small text, with the note that SCIA's numbers come from synthetic load, not clinicians.
3. **Who can see it.** Any logged-in user. It holds counts only. See open question 3.

## Part D. Proxmox (after open question 1)

Same manifests, a different kubeconfig context and an image route that doesn't depend on Colima's Docker: a small registry on the cluster, or `k3s ctr images import` over SSH. Temporal on its own VM, as the plan's D10 says. The plan's Part D pod-layer drills stay out of this spec.

## Out of scope

- Simulated thumbs-up and thumbs-down feedback, and estimating unsupported claims with a model judge (cost, and it would grade with the same kind of model it grades).
- Local models (after B2), autoscaling, multi-region.
- Starting a load run from the page. The command line starts it and the page watches. See open question 4.
- Changing the $5 daily cap.

## Check

On the Mac: `uv run scripts/sciactl.py up --target mac` brings SCIA up from a stopped Colima and prints the URL. `uv run scripts/sciactl.py load --users 10 --minutes 10 --model fake --seed 7` runs to the end. The Metrics view shows that run live, and its totals (questions, sessions, tokens, cost, p50 and p95) match a direct SQL query over `chat_load` and `calls` for the run. The same seed gives the same plan. `uv run pytest tests/test_sciactl.py tests/test_chatload.py tests/test_metrics_api.py` passes.

## Open questions for the Developer

Approved on 2026-12-08 with these left open. Until the Developer answers, the defaults stand: Part D waits; every real run gives its own `--budget`; any logged-in user sees the dashboard; runs start from the command line; use-cases Part B waits.


1. **Proxmox.** How many VMs, and their CPU and memory? Is k3s on them already, or should Part D install it? How do I reach them (a kubeconfig context name, SSH host names)? Where should images go: a registry on the cluster, or imported over SSH? No addresses or keys go in git; they stay in your environment.
2. **Real-model load.** What budget per long run? A 30-minute, 10-user run is about $0.12 to $0.25, and an hour at 20 users about $1. The $5 daily cap stays.
3. **Who sees the dashboard.** Any logged-in user (the default here), or only on a separate address that you open yourself?
4. **Starting a run from the page.** The command line starts it here. A Start button in the page would let any viewer spend money on a real run. Keep it on the command line?
5. **The use-cases spec, Part B (fault drills from the page).** Hold it until this is built, so the two share one runner design?

## Note for the Developer

The PRD gives the paper's unsupported-claims figures as 0.74 hallucinations and 1.75 inaccuracies (2.49 claims per summary). The paper's v2 (30 April 2026) says 0.73 and 1.60 (2.33), and 50% of summaries with one or none. By the repo's rule, I haven't changed the number in the PRD by hand. Which version should the docs follow?
