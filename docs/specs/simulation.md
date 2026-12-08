# Spec: simulation and fault injection (P07)

- **Status:** Draft, written by Claude under the [durable workflows plan](../plans/durable-workflows.md) (P07), which says to build without waiting. Defaults picked by the Developer in the M3 prompt are marked "(default)". The Developer reviews it in the phase PR.
- **Approved** by the Developer on 2026-12-08, in the M4 prompt.
- **Serves:** [PRD](../PRD.md) R21 (simulation) and R22 (survive crashes, no duplicates, every failure explainable); [ADR-019](../adr/019-simulation-and-faults.md).

## Files

| File | What it holds |
|---|---|
| `scia/sim/faults.py` | `Faults` (the worker-side hooks), `init_sim_tables`, `startup_line` |
| `scia/sim/plan.py` | `load_config`, `load_scenarios`, `pick_cases`, `assign_profiles`, `pick_targets`, `max_concurrency`, `alert_fires`, `comparable`, `compare` |
| `scia/sim/cluster.py` | `sigkill`, `scale`, `partition`, `heal`, `deploy_next`, `set_current_version`, `poller_seen` |
| `scia/sim/runner.py` | `Simulator.run(scenario)`, the fault drivers, the evidence and the checks |
| `scia/sim/report.py` | `render(report, base)`: the Markdown run report |
| `scripts/simulate.py` | the one command: `--scenario <name>` (repeatable) or `--all`, `--seed`, `--run-id`, `--human`, `--leave-drill-env` |
| `scripts/sim_compare.py` | prints every difference between two runs' `report.json`; exit 0 and no output when they match |
| `sim/scenarios/NN-<name>.yaml` | the 13 named scenarios |
| `config/simulation.yaml` | drill timers, load targets, the alert threshold, the clinician mix |
| `scia/web/inbox.py`, `scia/web/static/index.html` | the hospitalist inbox panel (P04 T3) |
| `config/rules.yaml` | the `hospitalist` role |

## Rules

1. **Load.** Three modes: `batch` (one nightly workflow), `stream` (keeps `target_open`, 10, of the scenario's cases open) and `burst` (all at once; 20). Cases are model-route cases from `data/eval/scm_cases.jsonl`.
2. **Simulated clinicians, by seeded profile:** `confirm`, `override`, `late`, `never`. They act on events, never on the clock: confirm and override answer when the case's first notice is in the inbox, late answers when its reminder is, never does nothing. `--human <hospitalist ID>` leaves that hospitalist's cases to a person in the web page's inbox.
3. **Fault hooks run only with `SCIA_FAULTS=1`** (default). Off by default: git has `"0"`, and the worker logs `fault hooks off` or `fault hooks ON` at start. The simulator turns them on for a run and back off after, unless `--leave-drill-env`.
4. **Drill replies** come from the fake model, chosen by a fault row: `rate_limit` (LiteLLM `RateLimitError`), `outage` (LiteLLM `ServiceUnavailableError`), `bad_output` (text that is not JSON), `quote_field` (the triage reply quotes a named case field).
5. **Cluster faults.** A crash is `docker kill --signal=KILL` on the container (default), never `kubectl delete pod`. Temporal and Postgres are stopped by scaling to 0 and started by scaling to 1. A partition is a NetworkPolicy plus a DROP rule in the pod's network namespace (rule 5a).
   - 5a. On k3s, a NetworkPolicy does not cut a connection that is already open (its chains accept conntrack ESTABLISHED), so the drill also drops packets to Temporal inside the pod's network namespace. Both are removed on heal. The cut drops only what the pod sends, so the pod can still receive tasks through polls it sent before the cut; each one times out. The retry bound for this scenario is therefore "every attempt but the last ran on the cut pod while it was cut", not "at most one extra attempt".
6. **Faults fire on events, never on wall-clock time** (default). A fault row names a workflow, step, point (`mid_call`, `after_reply`, `before_write`, `after_write`, `after_notify`, `model_call`) and attempt. `kill` and `partition` arm the row with the pod's name and wait there; the simulator acts and releases it. The seed picks which cases and which events.
7. **Step 4 runs the code check and the role guard** (default). The role guard maps each case field to a `rules.yaml` category (`pre_op_note` to diagnoses, `medications` to medications_allergies, `insurance_member_id` to billing). A quote found only in fields the hospitalist may not see is blocked: the case keeps nothing of the model's reply, gets label Maybe and stop reason `guard_blocked`, and goes to a person. Spans and logs carry counts only.
8. **Heartbeats.** Model Activities heartbeat every 2 s from a side thread while the call runs; the heartbeat timeout is 10 s (`CaseSettings.llm_heartbeat_s`). A dead or cut-off model worker is noticed in 10 s, not the 60 s start-to-close.
9. **The run report** gives, per scenario: pass or fail on each check with its proof, time to recover, extra model calls, extra cost, estimated cost of cut-off calls, the most model calls open at once, and the saved trace JSON and Jaeger links for every faulted or failed case. Counts come from Postgres rows, Temporal history and the cost report, not from logs alone.
10. **The hospitalist inbox** lists open cases sent to the logged-in hospitalist (new, or escalated to the lead): case ID, label, reason IDs, kind and time, no patient text. Confirm, or override with a label and a reason, sends the workflow's `review` Update. The role, the case's owner and the reviewer all come from the token and the inbox rows, in code.
11. **Same result twice** (default) means the same pass or fail per check, and the same end state per case: model label, final label, review status, escalation level, stop reason, record rows, and notices by kind. Timings may differ; retry counts may differ only within the bound each check states. Workflow IDs are `sim-<run>-<NN>-triage-<case>`, so a second run really runs.
12. **The open-workflow alert** fires above 20 open triage workflows (D4). `burst-20` shows it silent at 20 and firing at 21.
13. **Payload codec covers failures.** Failure messages are encoded (`DefaultFailureConverterWithEncodedAttributes`). A history search for note text, medication names and model quotes finds none with the codec, and finds each without it (the control).
14. **Worker versioning** (`SCIA_BUILD_ID`, pinned). A new build runs as a second Deployment with its own build ID; `deploy-mid-wait` shows old cases finishing on the old build and new cases on the new one, then sets git's build back as current.

15. **The host stays awake.** The laptop must not sleep during a run; the Developer sets this in the Mac's Energy settings, not the simulator. Each scenario gets a `host_stayed_awake` check: the wall clock may run at most 5 s ahead of the monotonic clock, or the scenario fails as void.

Drill timers (default): reminder 20 s, escalation 40 s, deadline 60 s, from `config/simulation.yaml`. Production timers are unchanged.

## Out of scope

The random chaos mode in ADR-019 option C; drills on more than one node; real model calls (plan rule A4).

## Check

`uv run scripts/simulate.py --all --seed 7` twice, with two run IDs. Every scenario passes, and `uv run scripts/sim_compare.py <run A>/report.json <run B>/report.json` prints nothing and exits 0.
