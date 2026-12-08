"""Run the P07 scenarios against option (b), the plain worker on a Postgres job table.

    uv run prototypes/b1-durable-engine/simulate_b1.py --all --seed 7 --run-id b1a

Same scenario files, seed, case picks, clinician profiles, fault rows, hooks and checks as
scripts/simulate.py. Only the parts that talk to Temporal are swapped for the job table:
starting cases, counting open ones, sending a review, the deploy, the partition (cut from
Postgres, option (b)'s only dependency) and the per-step facts (attempts, builds, retry
reasons, read from b1_jobs and b1_attempts instead of workflow history).

Scenario 4, temporal-server-down, is N/A: option (b) has no Temporal. Its single dependency
is Postgres, which scenario 5 stops."""

import argparse
import asyncio
import contextlib
import json
import logging
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(HERE)]

import simulate as base
from b1jobs import engine

from scia.sim import cluster, runner
from scia.sim.plan import load_config, load_scenarios, pick_targets
from scia.sim.runner import Ctx, Simulator
from scia.triage.activities import load_cases

log = logging.getLogger("b1.sim")
APP = {"scia-llm": "b1-llm", "scia-clinical": "b1-clinical"}
REPLICAS = {"b1-llm": 2, "b1-clinical": 1}
NOT_APPLICABLE = {
    "temporal-server-down": "option (b) has no Temporal server; its one dependency is "
                            "Postgres, stopped in postgres-down",
}

# The checks read worker logs and traces by app and service name: point them at option (b).
_logs_since = cluster.logs_since
cluster.logs_since = lambda app, since, ns=cluster.APP_NS: _logs_since(APP.get(app, app), since, ns)
runner.SERVICES = ("b1-worker-llm", "b1-worker-clinical")


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ") if t else None


def postgres_ips() -> list[str]:
    svc = cluster.kubectl("get", "svc", "-n", cluster.INFRA_NS, "postgres", "-o",
                          "jsonpath={.spec.clusterIP}")
    pod = cluster.kubectl("get", "pod", "-n", cluster.INFRA_NS, "postgres-0", "-o",
                          "jsonpath={.status.podIP}")
    return [ip for ip in (svc.strip(), pod.strip()) if ip]


def cut(pod: str) -> str:
    """DROP every packet the pod sends to Postgres, in the pod's own network namespace."""
    at = cluster.now()
    for ip in postgres_ips():
        cluster._pod_netns_iptables(pod, "-I", "OUTPUT", "-d", ip, "-j", "DROP")
    return at


def heal(pod: str) -> str:
    at = cluster.now()
    for ip in postgres_ips():
        cluster._pod_netns_iptables(pod, "-D", "OUTPUT", "-d", ip, "-j", "DROP", check=False)
    return at


class B1Simulator(Simulator):
    def __init__(self, db_url: str, *args: Any) -> None:
        super().__init__(None, db_url, *args)  # type: ignore[arg-type]
        engine.init_tables(db_url)

    # --- load and counts -----------------------------------------------------------------

    async def start_cases(self, ctx: Ctx, case_ids: list[str], mode: str) -> None:
        settings = self.settings()
        for case_id in case_ids:
            if mode == "stream":
                while await self.open_in(ctx) >= self.config.target_open:
                    await asyncio.sleep(1)
            await asyncio.to_thread(engine.start_case, self.db, ctx.wid(case_id), case_id,
                                    f"sim-{ctx.run_id}", settings)

    async def open_in(self, ctx: Ctx) -> int:
        return self.q("SELECT COUNT(*) FROM b1_cases WHERE workflow_id LIKE ? AND stage"
                      " NOT IN ('closed', 'failed')", (ctx.prefix + "%",))[0][0]

    async def open_all(self) -> int:
        return self.q("SELECT COUNT(*) FROM b1_cases WHERE stage NOT IN ('closed', 'failed')"
                      )[0][0]

    async def wait_idle(self, timeout_s: float = 300) -> None:
        for _ in range(int(timeout_s)):
            with contextlib.suppress(Exception):
                if await self.open_all() == 0:
                    return
            await asyncio.sleep(1)
        raise TimeoutError("option (b) cases still open before the scenario")

    async def _review(self, ctx: Ctx, case_id: str, profile: str, hospitalist: str) -> None:
        if self.human and hospitalist == self.human:
            ctx.reviews[case_id] = "left to a person"
            return
        decision = ("override", "Maybe", "drill: simulated override") \
            if profile == "override" else ("confirm", None, None)
        try:
            await asyncio.to_thread(engine.review, self.db, ctx.wid(case_id), hospitalist,
                                    *decision)
            ctx.reviews[case_id] = profile
        except Exception as err:  # noqa: BLE001 - try again on the next pass
            log.debug("review not sent yet: %s", type(err).__name__)

    # --- faults ----------------------------------------------------------------------------

    async def kill_when_armed(self, ctx: Ctx, app: str, label: str = "") -> None:
        app = APP.get(app, app)
        await self.wait_for(lambda: self.armed(ctx, "kill"), 240, "the kill hook")
        fault_id, wid, step, pod, _ = self.armed(ctx, "kill")[0]
        before = cluster.restarts(pod)
        at = cluster.sigkill(pod)
        self.release(fault_id)
        ctx.fault.setdefault("kills", []).append(
            {"pod": pod, "at": at, "step": step, "case": wid.rsplit("-triage-", 1)[1],
             "point": label or ctx.sc.fault.get("point"), "restarts_before": before})
        await asyncio.sleep(3)
        cluster.wait_ready(app, cluster.APP_NS, REPLICAS[app])

    async def drive_deploy(self, ctx: Ctx) -> None:
        """Option (b) has no worker versioning: a rollout replaces every worker, and cases
        already waiting run their remaining steps on the new code."""
        new = f"{ctx.run_id}-v2"
        ctx.fault.update({"old_build": "v1", "new_build": new})
        await self.start_cases(ctx, ctx.first, "batch")
        want = {ctx.wid(c) for c in ctx.first}
        await self.wait_for(lambda: want <= set(self.inbox_kinds(ctx)), 240,
                            "the first cases to wait for review")
        for app in REPLICAS:
            await asyncio.to_thread(cluster.set_env, app, {"B1_BUILD": new})
        ctx.fault["deployed_at"] = cluster.now()
        await self.start_cases(ctx, ctx.later, "burst")

    async def drive_partition(self, ctx: Ctx) -> None:
        f = ctx.sc.fault
        ctx.targets = pick_targets(self.seed, ctx.sc.name, ctx.first, 1)
        self.plan_fault(ctx, 1, ctx.wid(ctx.targets[0]), f["step"], f["point"], 1,
                        "partition")
        await self.start_cases(ctx, ctx.first, "batch")
        await self.wait_for(lambda: self.armed(ctx, "partition"), 240, "the partition hook")
        fault_id, _, _, pod, _ = self.armed(ctx, "partition")[0]
        ctx.fault.update({"pod": pod, "cut_at": cut(pod), "cut_from": "postgres"})
        await asyncio.sleep(3)
        self.release(fault_id)  # the cut pod reads this only after the heal
        await asyncio.sleep(float(f["seconds"]))
        ctx.fault["healed_at"] = heal(pod)
        healed = ctx.fault["healed_at"]
        await self.wait_for(lambda: self.seen(pod) > healed, 180,
                            "the healed pod to reach Postgres again")
        ctx.fault["poller_back_at"] = self.seen(pod)
        await self.start_cases(ctx, ctx.later, "burst")

    def seen(self, pod: str) -> str:
        rows = self.q("SELECT seen_at FROM b1_workers WHERE pod = ?", (pod,))
        return _iso(rows[0][0]) or "" if rows else ""

    async def after(self, ctx: Ctx) -> None:
        if ctx.sc.fault["kind"] == "partition":
            heal(ctx.fault.get("pod", ""))
        if ctx.sc.fault["kind"] == "deploy" and ctx.fault.get("old_build"):
            for app in REPLICAS:
                await asyncio.to_thread(cluster.set_env, app, {"B1_BUILD": "v1"})
            ctx.fault["restored_at"] = cluster.now()
        if ctx.sc.fault["kind"] == "outage":
            with contextlib.suppress(Exception):
                self.x("UPDATE sim_faults SET done_at = ? WHERE run_id = ? AND done_at IS NULL",
                       (cluster.now(), ctx.fault_run))

    # --- per-step facts, from the job tables --------------------------------------------

    async def history_facts(self, wid: str) -> dict[str, Any]:
        facts: dict[str, Any] = {"attempts": {}, "builds": [], "start": None,
                                 "retry_failures": Counter()}
        case = self.q("SELECT started_at, stage FROM b1_cases WHERE workflow_id = ?", (wid,))
        if not case:
            return facts
        facts["start"], facts["status"] = _iso(case[0][0]), case[0][1]
        for step, attempt in self.q("SELECT step, attempt FROM b1_jobs WHERE workflow_id = ?",
                                    (wid,)):
            facts["attempts"][step] = max(facts["attempts"].get(step, 0), attempt)
        for step, build, outcome, error in self.q(
                "SELECT j.step, a.build, a.outcome, a.error_type FROM b1_attempts a JOIN"
                " b1_jobs j ON j.id = a.job_id WHERE j.workflow_id = ? ORDER BY a.started_at",
                (wid,)):
            if build not in facts["builds"]:
                facts["builds"].append(build)
            if outcome in ("error", "lease_expired"):
                facts["retry_failures"][f"{step}:{error}"] += 1
        return facts


def drill_env(delay: float, on: bool) -> None:
    for app, n in REPLICAS.items():
        live = cluster.deployment_env(app)
        want = ({"SCIA_FAULTS": "1", "SCIA_FAKE_MODEL_DELAY_S": f"{delay:g}"} if on
                else {"SCIA_FAULTS": "0"})
        if any(live.get(k) != v for k, v in want.items()) or (
                not on and "SCIA_FAKE_MODEL_DELAY_S" in live):
            args = [f"{k}={v}" for k, v in want.items()]
            if not on:
                args.append("SCIA_FAKE_MODEL_DELAY_S-")
            cluster.kubectl("set", "env", f"deployment/{app}", "-n", "scia", *args)
            cluster.kubectl("rollout", "status", f"deployment/{app}", "-n", "scia",
                            "--timeout=240s")
            cluster.wait_ready(app, "scia", n)


async def main(args: argparse.Namespace) -> int:
    config = load_config(ROOT / "config" / "simulation.yaml")
    scenarios = load_scenarios(ROOT / "sim" / "scenarios")
    if not args.all:
        scenarios = [s for s in scenarios if s.name in set(args.scenario)]
    run_id = args.run_id
    out = ROOT / "docs" / "devlog" / "sim-runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    forwards = [base.PortForward(*f) for f in base.FORWARDS if f[1] != "temporal"]
    for f in forwards:
        f.start()
    await asyncio.sleep(3)
    pw = base.secret("scia-infra", "scia-postgres", "POSTGRES_PASSWORD")
    db_url = f"postgresql://scia:{pw}@127.0.0.1:15432/scia"
    started_at = cluster.now()
    print(f"option (b) run {run_id}, seed {args.seed}: {len(scenarios)} scenario(s)")
    drill_env(config.fake_model_delay_s, on=True)
    results: list[dict[str, Any]] = []
    try:
        sim = B1Simulator(db_url, config, run_id, args.seed, out,
                          load_cases(ROOT / "data" / "eval" / "scm_cases.jsonl"), None)
        for sc in scenarios:
            if sc.name in NOT_APPLICABLE:
                results.append({"number": sc.number, "name": sc.name, "what": sc.what,
                                "not_applicable": NOT_APPLICABLE[sc.name], "passed": True,
                                "checks": [], "started": 0, "closed": 0, "cases": {},
                                "fault": {}, "traces": {}, "notes": []})
                print(f"[{sc.number:02d}] {sc.name}: N/A ({NOT_APPLICABLE[sc.name]})")
                continue
            t0, w0 = time.monotonic(), time.time()
            print(f"[{sc.number:02d}] {sc.name} ...", flush=True)
            result = await sim.run(sc)
            base.awake_check(result, (time.time() - w0) - (time.monotonic() - t0))
            result["seconds"] = round(time.monotonic() - t0)
            results.append(result)
            print(f"[{sc.number:02d}] {sc.name}: {'pass' if result['passed'] else 'FAIL'} "
                  f"({result['seconds']} s)", flush=True)
            for c in result["checks"]:
                print(f"     {'ok ' if c['passed'] else 'BAD'} {c['name']}: {c['detail']}")
            write(out, run_id, args, started_at, results)
    finally:
        drill_env(config.fake_model_delay_s, on=False)
        for f in forwards:
            f.stop()
    write(out, run_id, args, started_at, results)
    ran = [r for r in results if not r.get("not_applicable")]
    print(f"{sum(r['passed'] for r in ran)} of {len(ran)} scenarios passed (plus "
          f"{len(results) - len(ran)} N/A); report: {out / 'report.md'}")
    return 0


def write(out: Path, run_id: str, args: argparse.Namespace, started_at: str,
          results: list[dict[str, Any]]) -> None:
    ran = [r for r in results if not r.get("not_applicable")]
    report = {"run": {"run_id": run_id, "seed": args.seed, "started_at": started_at,
                      "finished_at": cluster.now(), "option": "b1 (b): plain worker, job table",
                      "command": "uv run prototypes/b1-durable-engine/simulate_b1.py "
                                 + " ".join(sys.argv[1:]),
                      "started": sum(r["started"] for r in ran), "already_started": 0},
              "scenarios": ran,
              "not_applicable": [{"number": r["number"], "name": r["name"],
                                  "why": r["not_applicable"]} for r in results
                                 if r.get("not_applicable")]}
    (out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True,
                                                default=str), encoding="utf-8")
    text = base.render(report, out)
    if report["not_applicable"]:
        text += "\n## Not applicable to option (b)\n\n" + "".join(
            f"- {n['number']:02d} {n['name']}: {n['why']}\n" for n in report["not_applicable"])
    (out / "report.md").write_text(text, encoding="utf-8")


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--scenario", action="append", default=[])
    which.add_argument("--all", action="store_true")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--run-id", required=True, help="part of every case ID; never reused")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse(sys.argv[1:]))))
