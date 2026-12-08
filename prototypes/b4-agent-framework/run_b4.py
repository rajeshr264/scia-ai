"""Run option (b) of bake-off B4 and measure it: python prototypes/b4-agent-framework/run_b4.py

    uv run --with temporalio-openai-agents --with "openai-agents[litellm]" \\
        prototypes/b4-agent-framework/run_b4.py --run-id b4a --cases 10 --seed 7

Starts the worker as a child process, starts the cases, waits until a model Activity is
running, sends the worker SIGKILL, starts a new worker, and waits for every case. Then
reads Temporal history (model Activity attempts), SCIA's router log (calls the callback
recorded) and the store (record rows and notices). Fake model only. Needs port-forwards to
Temporal (7233) and Postgres, and SCIA_CODEC_KEY and SCIA_DATABASE_URL in the environment.
The report holds IDs and counts only."""

import argparse
import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]

from b4.worker import connect_with, plugin
from b4.workflow import QUEUE, AgentTriageWorkflow
from temporalio.api.enums.v1 import EventType

from scia.provenance import run_provenance
from scia.sim.plan import pick_cases
from scia.store.db import connect
from scia.triage.activities import load_cases
from scia.triage.model import facts_from_case
from scia.triage.rules import rule_screen


def workers_alive() -> int:
    """How many b4 worker processes are running on this machine (0 after a clean kill)."""
    out = subprocess.run(["pgrep", "-f", "m b4.worker"], check=False, capture_output=True,
                         text=True)
    return len(out.stdout.split())


def start_worker(log: Path) -> subprocess.Popen:
    if workers_alive():
        raise SystemExit("a b4 worker is already running; stop it first")
    env = dict(os.environ, PYTHONPATH=f"{ROOT}:{HERE}", SCIA_FAKE_MODEL="on",
               SCIA_FAKE_MODEL_DELAY_S="2")
    # Own process group, so a kill reaches every process the worker runs as.
    proc = subprocess.Popen([sys.executable, "-m", "b4.worker"], cwd=HERE, env=env,
                            stdout=log.open("a"), stderr=subprocess.STDOUT,
                            start_new_session=True)
    for _ in range(120):
        if "b4 worker started" in log.read_text():
            return proc
        time.sleep(0.5)
    raise SystemExit("worker did not start; see " + str(log))


async def model_running(client, wids: list[str]) -> str | None:
    for wid in wids:
        desc = await client.get_workflow_handle(wid).describe()
        for p in desc.raw_description.pending_activities:
            if "model" in p.activity_type.name.lower() and p.state == 2:  # STARTED
                return wid
    return None


async def facts(client, wid: str) -> dict:
    hist = await client.get_workflow_handle(wid).fetch_history()
    names, attempts, failures = {}, Counter(), Counter()
    for e in hist.events:
        if e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED:
            names[e.event_id] = e.activity_task_scheduled_event_attributes.activity_type.name
        elif e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_STARTED:
            a = e.activity_task_started_event_attributes
            attempts[(names[a.scheduled_event_id], a.scheduled_event_id)] = a.attempt
            if a.HasField("last_failure"):
                failures[names[a.scheduled_event_id]] += 1
    by_type: dict[str, list[int]] = {}
    for (name, _), n in sorted(attempts.items(), key=lambda kv: kv[0][1]):
        by_type.setdefault(name, []).append(n)
    return {"attempts": by_type, "retries_after_failure": dict(failures)}


async def main(args: argparse.Namespace) -> int:
    out = ROOT / "docs" / "devlog" / "b4-runs" / args.run_id
    if out.exists():
        raise SystemExit("run ID used before")
    out.mkdir(parents=True)
    log = Path(os.environ.get("TMPDIR", "/tmp")) / f"b4-worker-{args.run_id}.log"
    pool = load_cases(ROOT / "data" / "eval" / "scm_cases.jsonl")
    model_cases = [c for c, v in pool.items() if not rule_screen(facts_from_case(v))]
    cases = pick_cases(args.seed, "b4-agent-framework", args.cases, model_cases)
    prefix = f"b4-{args.run_id}-triage-"
    client = await connect_with(plugin())
    worker = start_worker(log)
    t0 = time.monotonic()
    wids = []
    for c in cases:
        await client.start_workflow(AgentTriageWorkflow.run, c, id=prefix + c, task_queue=QUEUE)
        wids.append(prefix + c)
    kill: dict = {}
    if args.kill:
        for _ in range(240):
            hit = await model_running(client, wids)
            if hit:
                await asyncio.sleep(0.5)  # well inside the 2 s fake call
                os.killpg(worker.pid, signal.SIGKILL)
                worker.wait()
                kill = {"case_running_a_model_call": hit.removeprefix(prefix),
                        "at_s": round(time.monotonic() - t0, 1), "signal": "SIGKILL",
                        "worker_processes_left": workers_alive()}
                break
            await asyncio.sleep(0.2)
        worker = start_worker(log)
    results = {}
    try:
        for wid in wids:
            results[wid] = await client.get_workflow_handle(wid).result()
    finally:  # never leave a worker polling the queue for the next run
        seconds = round(time.monotonic() - t0, 1)
        os.killpg(worker.pid, signal.SIGTERM)
        worker.wait(timeout=30)
    per_case = {}
    with connect(os.environ["SCIA_DATABASE_URL"]) as conn:
        for wid in wids:
            calls = conn.execute("SELECT request_id, cost_usd FROM calls WHERE request_id LIKE ?",
                                 (wid + "/%",)).fetchall()
            writes = conn.execute("SELECT tries FROM triage_results WHERE workflow_id = ?",
                                  (wid,)).fetchall()
            notes = conn.execute("SELECT kind, tries FROM triage_inbox WHERE workflow_id = ?",
                                 (wid,)).fetchall()
            h = await facts(client, wid)
            per_case[wid.removeprefix(prefix)] = {
                "label": results[wid]["label"], "model_calls_seen_by_framework":
                results[wid]["model_calls"],
                "model_activity_attempts": [n for k, v in h["attempts"].items()
                                            if "model" in k.lower() for n in v],
                "retries_after_failure": h["retries_after_failure"],
                "calls_logged_with_cost": len(calls),
                "logged_cost_usd": round(sum(c[1] for c in calls), 8),
                "request_ids": sorted(r[0].removeprefix(wid + "/") for r in calls),
                "record_rows": len(writes), "notices": [k for k, _ in notes],
                "repeated_keys": sum(t - 1 for (t,) in writes) + sum(t - 1 for _, t in notes)}
    report = {"run": {"run_id": args.run_id, "seed": args.seed, "cases": len(cases),
                      "seconds": seconds, "kill": kill, "fake_model": True,
                      "fake_delay_s": 2, "framework": "temporalio-openai-agents 2.0.0, "
                      "openai-agents 0.24.0 with LitellmModel, litellm 1.110.2",
                      **run_provenance()},
              "cases": per_case,
              "totals": {"extra_model_attempts": sum(sum(a - 1 for a in v[
                  "model_activity_attempts"]) for v in per_case.values()),
                  "calls_logged": sum(v["calls_logged_with_cost"] for v in per_case.values()),
                  "duplicate_effects": sum(v["repeated_keys"] for v in per_case.values()),
                  "record_rows": sum(v["record_rows"] for v in per_case.values())}}
    (out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True))
    print(json.dumps(report["run"], indent=1), json.dumps(report["totals"], indent=1))
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--run-id", required=True)
    p.add_argument("--cases", type=int, default=10)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--kill", action="store_true")
    sys.exit(asyncio.run(main(p.parse_args())))
