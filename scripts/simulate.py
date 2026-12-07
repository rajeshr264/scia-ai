"""Run P07 drills against the laptop cluster: one scenario, several, or all (simulation spec).

    uv run scripts/simulate.py --scenario burst-20 --seed 7
    uv run scripts/simulate.py --all --seed 7

Needs kubectl and docker pointed at the laptop k3s. Keys are read from the cluster's
Secrets into this process only, never printed. Fake model only (plan rule A4).

The script turns the workers' fault hooks on (SCIA_FAULTS=1) and slows the fake model for
the drills, then puts both back as git has them unless --leave-drill-env is given.
"""

import argparse
import asyncio
import base64
import json
import os
import shlex
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scia.sim import cluster
from scia.sim.plan import load_config, load_scenarios
from scia.sim.report import render
from scia.sim.runner import Simulator
from scia.triage.activities import load_cases
from scia.triage.worker import connect

FORWARDS = (  # (namespace, service, local port, remote port)
    ("scia-infra", "temporal", 17233, 7233),
    ("scia-infra", "postgres", 15432, 5432),
    ("scia-infra", "jaeger", 16686, 16686),
    ("scia", "scia-web", 18000, 8000),
)
WORKERS = ("scia-llm", "scia-clinical")


class PortForward(threading.Thread):
    """kubectl port-forward that starts again when its pod goes away (Temporal and Postgres
    restart during drills)."""

    def __init__(self, ns: str, svc: str, local: int, remote: int) -> None:
        super().__init__(daemon=True)
        self.args = ["kubectl", "port-forward", "-n", ns, f"svc/{svc}", f"{local}:{remote}"]
        self.stopped = threading.Event()
        self.proc: subprocess.Popen | None = None

    def run(self) -> None:
        while not self.stopped.is_set():
            self.proc = subprocess.Popen(self.args, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
            self.proc.wait()
            time.sleep(1)

    def stop(self) -> None:
        self.stopped.set()
        if self.proc:
            self.proc.terminate()


def secret(ns: str, name: str, key: str) -> str:
    raw = cluster.kubectl("get", "secret", "-n", ns, name, "-o", f"jsonpath={{.data.{key}}}")
    return base64.b64decode(raw).decode()


SLEEP_TOLERANCE_S = 5.0


def keep_awake() -> None:
    """A laptop that sleeps mid-run freezes the cluster's VM; on wake every timer fires at
    once and end states change (seen 2026-12-07). On macOS, hold the system awake while this
    process lives."""
    if sys.platform == "darwin":
        subprocess.Popen(["caffeinate", "-i", "-s", "-w", str(os.getpid())])


def awake_check(result: dict, slept_s: float) -> None:
    """Wall clock minus monotonic clock: the time the host spent asleep in this scenario.
    Any sleep makes the scenario void, so a compare between runs can be trusted."""
    ok = slept_s < SLEEP_TOLERANCE_S
    result["checks"].append({"name": "host_stayed_awake", "passed": ok, "detail": (
        f"wall clock ran {slept_s:.1f} s ahead of the monotonic clock "
        f"(limit {SLEEP_TOLERANCE_S:g} s; more means the laptop slept and the run is void)")})
    result["passed"] = result["passed"] and ok


def drill_env(config_delay: float, on: bool) -> None:
    """SCIA_FAULTS=1 and a slow fake for drills; back to git's values after."""
    for deployment in WORKERS:
        live = cluster.deployment_env(deployment)
        if on:
            want = {"SCIA_FAULTS": "1", "SCIA_FAKE_MODEL_DELAY_S": f"{config_delay:g}"}
            if any(live.get(k) != v for k, v in want.items()):
                cluster.set_env(deployment, want)
                # Old pods must be gone: a task taken by a pod that is shutting down waits
                # for a timeout and shifts that case's timers (seen in the first trial run).
                cluster.wait_ready(deployment, "scia", 2 if deployment == "scia-llm" else 1)
        elif live.get("SCIA_FAULTS") != "0" or "SCIA_FAKE_MODEL_DELAY_S" in live:
            cluster.kubectl("set", "env", f"deployment/{deployment}", "-n", "scia",
                            "SCIA_FAULTS=0", "SCIA_FAKE_MODEL_DELAY_S-")
            cluster.kubectl("rollout", "status", f"deployment/{deployment}", "-n", "scia",
                            "--timeout=240s")


async def main(args: argparse.Namespace) -> int:
    config = load_config(ROOT / "config" / "simulation.yaml")
    scenarios = load_scenarios(ROOT / "sim" / "scenarios")
    if not args.all:
        names = set(args.scenario)
        unknown = names - {s.name for s in scenarios}
        if unknown:
            print(f"unknown scenario(s): {sorted(unknown)}", file=sys.stderr)
            return 2
        scenarios = [s for s in scenarios if s.name in names]
    run_id = args.run_id or f"s{args.seed}-{datetime.now(UTC).strftime('%m%d%H%M')}"
    out = ROOT / "docs" / "devlog" / "sim-runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    forwards = [PortForward(*f) for f in FORWARDS]
    for f in forwards:
        f.start()
    await asyncio.sleep(3)
    pw = secret("scia-infra", "scia-postgres", "POSTGRES_PASSWORD")
    environ = dict(os.environ)
    environ.update({"SCIA_TEMPORAL_ADDRESS": "127.0.0.1:17233",
                    "SCIA_CODEC_KEY": secret("scia", "scia-codec", "SCIA_CODEC_KEY")})
    environ.pop("SCIA_OTLP_ENDPOINT", None)  # the simulator itself sends no spans
    db_url = f"postgresql://scia:{pw}@127.0.0.1:15432/scia"
    started_at = cluster.now()
    print(f"run {run_id}, seed {args.seed}: {len(scenarios)} scenario(s); report in {out}")
    keep_awake()
    drill_env(config.fake_model_delay_s, on=True)
    results = []
    try:
        client = await connect(environ)
        sim = Simulator(client, db_url, config, run_id, args.seed, out,
                        load_cases(ROOT / "data" / "eval" / "scm_cases.jsonl"), args.human)
        for sc in scenarios:
            t0, w0 = time.monotonic(), time.time()
            print(f"[{sc.number:02d}] {sc.name} ...", flush=True)
            result = await sim.run(sc)
            awake_check(result, (time.time() - w0) - (time.monotonic() - t0))
            results.append(result)
            print(f"[{sc.number:02d}] {sc.name}: {'pass' if result['passed'] else 'FAIL'} "
                  f"({time.monotonic() - t0:.0f} s)", flush=True)
            for c in result["checks"]:
                print(f"     {'ok ' if c['passed'] else 'BAD'} {c['name']}: {c['detail']}")
            write(out, run_id, args, started_at, results)
    finally:
        if not args.leave_drill_env:
            drill_env(config.fake_model_delay_s, on=False)
        for f in forwards:
            f.stop()
    write(out, run_id, args, started_at, results)
    passed = all(r["passed"] for r in results)
    print(f"{sum(r['passed'] for r in results)} of {len(results)} scenarios passed; "
          f"report: {out / 'report.md'}")
    return 0 if passed else 1


def write(out: Path, run_id: str, args: argparse.Namespace, started_at: str,
          results: list[dict]) -> None:
    report = {"run": {"run_id": run_id, "seed": args.seed, "started_at": started_at,
                      "finished_at": cluster.now(),
                      "command": "uv run scripts/simulate.py " + shlex.join(sys.argv[1:]),
                      "started": sum(r["started"] for r in results),
                      "already_started": 0},
              "scenarios": results}
    (out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True,
                                                default=str), encoding="utf-8")
    (out / "report.md").write_text(render(report, out), encoding="utf-8")


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--scenario", action="append", default=[], help="name; repeatable")
    which.add_argument("--all", action="store_true")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--run-id", help="default: s<seed>-<MMDDHHMM>; part of every workflow ID")
    p.add_argument("--human", help="a hospitalist ID whose cases the simulated clinicians "
                                   "leave to a person in the web page's inbox")
    p.add_argument("--leave-drill-env", action="store_true",
                   help="keep SCIA_FAULTS=1 and the slow fake on the workers afterwards")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse(sys.argv[1:]))))
