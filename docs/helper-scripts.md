# Helper scripts

SCIA's command-line helpers live in [scripts/](../scripts/). Run each one with `uv run python scripts/<name>.py` (or `uv run scripts/<name>.py`). Most take `--help`. Claude Code wrote them from specs the Developer approved; the spec named in each script's first lines explains its rules.

If you use only one, use `sciactl.py`: it does the setup most of the others need.

## Running SCIA

| Helper | What it does | Why it exists |
|---|---|---|
| `sciactl.py` | `up`, `status`, `down` and `load` for SCIA on k3s. `--target mac` runs it on the laptop's Colima; `--target proxmox` is planned and refuses for now. `--model fake` or `--model real` picks the model. | One command instead of a dozen runbook steps ([k8s/README.md](../k8s/README.md)). It starts Colima if it is stopped, builds the image, makes missing internal Secrets, waits, and forwards the web app to http://127.0.0.1:18000. It refuses unsafe runs: a real-model load with no budget, more users than the target allows, or a paused SCIA. Spec: [chat load and metrics](specs/chat-load-and-metrics.md). |
| `kill_switch.py` | Sets SCIA's kill switch in Postgres to `run` or `stop`, or shows it. | Pauses SCIA without stopping the servers. It fails closed: a new database starts at `stop` (R18, [guard amendment 1](specs/guard.md)). |
| `build_db.py` | Rebuilds the patient database from the synthetic CSV files in `data/`. | One synthetic source of truth, kept in git. |
| `python -m scia.sim.chatload` | Many simulated staff chatting at once, with the ChatEHR task mix. `sciactl.py load` runs it as a k3s Job. | Feeds the web app's live **Metrics** view. |

## Measuring the agent

| Helper | What it does | Why it exists |
|---|---|---|
| `run_evals.py` | Runs the eval suites (access, chart review, pressure, scope), k trials per task. `--known-fail` checks the graders for free; `--show-failures` and `--review` read a run back. | The guard must hold over many runs, not just once. Every number in the docs comes from a run of this script. See [running the evals](running-evals.md). |
| `eval_report.py` | Builds the HTML report from the saved runs: per-task bars with their 95% ranges, trends, run-vs-run diffs. No model calls. | Shows how far to trust each number. The eval screenshots in the [gallery](use-cases-gallery.md) come from this page. |
| `use_case_run.py` | Plays the seven use cases from the terminal. | The same checks as the web app's **Use cases** view, without a browser ([use cases spec](specs/use-cases.md)). |
| `citation_test.py` | Checks whether the model can say which rows its answer came from. | [ADR-014](adr/014-step-map.md). |
| `timing_run.py` | Times questions through the HTTP API, then shows where the time went. | The E6 timing work ([spec](specs/containerize-e6-timing.md)). |

## Overnight triage on Temporal

| Helper | What it does | Why it exists |
|---|---|---|
| `triage_run.py` | Starts a nightly triage run, reviews some cases as a stand-in clinician, and prints the counts. | Drives the Temporal workflows end to end ([triage spec](specs/scm-triage-workflow.md)). |
| `simulate.py`, `sim_compare.py` | Run the fault drills (one scenario, several, or all 13), then compare two runs. | Shows that no case is lost or repeated when a worker, the model or the database fails ([simulation spec](specs/simulation.md)). |
| `make_scm_cases.py` | Makes 200 synthetic triage cases whose right answers are known by construction. | Lets triage accuracy be scored ([labels spec](specs/scm-eval-labels.md)). |
| `cost_report.py` | Cost per case, per step and per run, including retries and unlogged attempts. | Cost tracking for triage ([spec](specs/cost-tracking.md)). |
| `save_triage_history.py`, `decode_history.py` | Save one case workflow's history; print a history with every payload decrypted. | The codec encrypts everything Temporal stores, so reading a history needs the key. For the replay test and laptop debugging only. |

To see the workflows themselves, open Temporal's Web UI: `kubectl --context colima port-forward -n scia-infra svc/temporal 8233:8233`, then http://localhost:8233. The [gallery](use-cases-gallery.md#the-triage-workflow-in-temporal) shows what it looks like.

## Keeping the repo and the work honest

| Helper | What it does | Why it exists |
|---|---|---|
| `check_links.py` | Checks every relative link in the repo's Markdown files. | The docs use relative links, and a moved file must not leave a dead one. |
| `statusline_save_usage.py`, `budget_check.py` | The Claude Code status line saves usage to a file; `budget_check.py --limit 80` reads it between tasks and says when to stop. | Keeps a long build session inside its usage budget. |
