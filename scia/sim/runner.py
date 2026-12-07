"""Run one scenario against the laptop cluster and gather its proof (simulation spec rules
1 to 10). Counts come from Postgres rows, Temporal history and the cost report, not logs.

Workflow IDs are run-scoped, sim-<run>-<NN>-triage-<case>, so a second run with the same
seed really executes: nothing is deduplicated by ID reuse (rule 11)."""

import asyncio
import contextlib
import json
import logging
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from temporalio.api.enums.v1 import EventType
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.service import RPCError

from scia.sim import cluster
from scia.sim.faults import init_sim_tables
from scia.sim.plan import (
    Scenario,
    SimConfig,
    alert_fires,
    assign_profiles,
    max_concurrency,
    pick_cases,
    pick_targets,
    seconds_between,
)
from scia.store.db import connect
from scia.triage.cost import cost_report
from scia.triage.model import (
    CLINICAL_QUEUE,
    CaseInput,
    CaseSettings,
    NightlyInput,
    ReviewInput,
)
from scia.triage.workflows import CaseTriageWorkflow, NightlyTriageWorkflow

log = logging.getLogger("scia.sim")
JAEGER = "http://127.0.0.1:16686"
WEB = "http://127.0.0.1:18000"
SERVICES = ("scia-worker-scia-llm", "scia-worker-scia-clinical")


def now() -> str:
    return cluster.now()


@dataclass
class Ctx:
    """One scenario's run: what was planned, what happened, and the proof."""

    sc: Scenario
    run_id: str
    seed: int
    prefix: str
    cases: list[str]
    first: list[str]
    later: list[str]
    profiles: dict[str, str]
    targets: list[str] = field(default_factory=list)
    started_at: str = ""
    fault: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    reviews: dict[str, str] = field(default_factory=dict)
    open_counts: list[tuple[int, bool]] = field(default_factory=list)
    web: dict[str, Any] = field(default_factory=dict)
    builds: dict[str, str] = field(default_factory=dict)

    def wid(self, case_id: str) -> str:
        return f"{self.prefix}triage-{case_id}"

    @property
    def fault_run(self) -> str:
        return f"{self.run_id}/{self.sc.number:02d}"


class Simulator:
    def __init__(self, client: Client, db_url: str, config: SimConfig, run_id: str,
                 seed: int, out_dir: Path, case_pool: dict[str, dict[str, Any]],
                 human: str | None = None) -> None:
        self.client = client
        self.db = db_url
        self.config = config
        self.run_id = run_id
        self.seed = seed
        self.out_dir = out_dir
        self.pool = case_pool
        self.human = human  # a hospitalist ID the simulated clinicians leave to a person
        init_sim_tables(db_url)
        used = self.q("SELECT COUNT(*) FROM sim_faults WHERE run_id LIKE ?", (f"{run_id}/%",))
        cases = self.q("SELECT COUNT(*) FROM triage_cases WHERE workflow_id LIKE ?",
                       (f"sim-{run_id}-%",))
        if used[0][0] or cases[0][0]:  # rule 11: run-scoped IDs, never reused
            raise SystemExit(f"run ID {run_id!r} was used before; pick a new --run-id")

    # --- settings and DB helpers --------------------------------------------------------

    def settings(self) -> CaseSettings:
        c = self.config
        return CaseSettings(reminder_after_s=c.reminder_after_s,
                            escalate_after_s=c.escalate_after_s,
                            deadline_after_s=c.deadline_after_s, search_attributes=True,
                            llm_heartbeat_s=c.llm_heartbeat_s)

    def q(self, sql: str, params: tuple = ()) -> list[tuple]:
        with connect(self.db) as conn:
            return conn.execute(sql, params).fetchall()

    def x(self, sql: str, params: tuple = ()) -> None:
        with connect(self.db) as conn:
            conn.execute(sql, params)
            conn.commit()

    def plan_fault(self, ctx: Ctx, n: int, wid: str, step: str, point: str, attempt: int,
                   action: str, param: str = "") -> None:
        self.x("INSERT INTO sim_faults (fault_id, run_id, workflow_id, step, point, attempt,"
               " action, param) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (f"{ctx.fault_run}/{n:03d}", ctx.fault_run, wid, step, point, attempt,
                action, param))

    def armed(self, ctx: Ctx, action: str) -> list[tuple]:
        return self.q("SELECT fault_id, workflow_id, step, armed_by, armed_at FROM sim_faults"
                      " WHERE run_id = ? AND action = ? AND armed_at IS NOT NULL"
                      " AND released_at IS NULL ORDER BY fault_id", (ctx.fault_run, action))

    def release(self, fault_id: str) -> None:
        self.x("UPDATE sim_faults SET released_at = ? WHERE fault_id = ?", (now(), fault_id))

    def closed(self, ctx: Ctx) -> int:
        try:
            return self.q("SELECT COUNT(*) FROM triage_cases WHERE workflow_id LIKE ?",
                          (ctx.prefix + "%",))[0][0]
        except Exception:  # noqa: BLE001 - Postgres may be down on purpose
            return -1

    def inbox_kinds(self, ctx: Ctx) -> dict[str, set[str]]:
        rows = self.q("SELECT workflow_id, kind FROM triage_inbox WHERE workflow_id LIKE ?",
                      (ctx.prefix + "%",))
        out: dict[str, set[str]] = defaultdict(set)
        for wid, kind in rows:
            out[wid].add(kind)
        return out

    # --- load (rule 1) --------------------------------------------------------------------

    async def start_cases(self, ctx: Ctx, case_ids: list[str], mode: str) -> None:
        settings = self.settings()
        if mode == "batch":
            nightly = NightlyInput(f"sim-{ctx.run_id}", case_ids, settings,
                                   id_prefix=ctx.prefix)
            await self.client.start_workflow(
                NightlyTriageWorkflow.run, nightly,
                id=f"{ctx.prefix}nightly-{case_ids[0]}",
                task_queue=CLINICAL_QUEUE)
            return
        if mode == "stream":  # keep at most target_open of this scenario's cases open
            for case_id in case_ids:
                while await self.open_in(ctx) >= self.config.target_open:
                    await asyncio.sleep(1)
                await self._start_one(ctx, case_id, settings)
            return
        await asyncio.gather(*(self._start_one(ctx, c, settings) for c in case_ids))

    async def _start_one(self, ctx: Ctx, case_id: str, settings: CaseSettings) -> None:
        await self.client.start_workflow(
            CaseTriageWorkflow.run, CaseInput(case_id, f"sim-{ctx.run_id}", settings),
            id=ctx.wid(case_id), task_queue=CLINICAL_QUEUE)

    async def open_in(self, ctx: Ctx) -> int:
        return (await self.client.count_workflows(
            f"WorkflowType = 'CaseTriageWorkflow' AND ExecutionStatus = 'Running'"
            f" AND WorkflowId STARTS_WITH '{ctx.prefix}'")).count

    async def open_all(self) -> int:
        return (await self.client.count_workflows(
            "WorkflowType = 'CaseTriageWorkflow' AND ExecutionStatus = 'Running'")).count

    # --- clinicians (rule 2) --------------------------------------------------------------

    async def clinicians(self, ctx: Ctx, stop: asyncio.Event) -> None:
        """Event-driven, never timed: confirm and override answer once the case is in the
        inbox, late answers once the reminder has gone out, never does nothing. Each answer
        runs on its own, so one slow Update never holds up the others."""
        sending: dict[str, asyncio.Task[None]] = {}
        while not stop.is_set():
            try:
                rows = self.q("SELECT workflow_id, kind, recipient FROM triage_inbox"
                              " WHERE workflow_id LIKE ?", (ctx.prefix + "%",))
            except Exception:  # noqa: BLE001 - Postgres down on purpose
                await asyncio.sleep(1)
                continue
            kinds: dict[str, set[str]] = defaultdict(set)
            owner: dict[str, str] = {}
            for wid, kind, recipient in rows:
                kinds[wid].add(kind)
                if kind == "new":
                    owner[wid] = recipient  # the first notice goes to the case's hospitalist
            for case_id, profile in ctx.profiles.items():
                wid = ctx.wid(case_id)
                busy = case_id in sending and not sending[case_id].done()
                if case_id in ctx.reviews or busy or profile == "never" or wid not in owner:
                    continue
                if ("reminder" if profile == "late" else "new") in kinds[wid]:
                    sending[case_id] = asyncio.create_task(
                        self._review(ctx, case_id, profile, owner[wid]))
            await asyncio.sleep(0.5)
        for task in sending.values():
            task.cancel()

    async def _review(self, ctx: Ctx, case_id: str, profile: str, hospitalist: str) -> None:
        if self.human and hospitalist == self.human:
            ctx.reviews[case_id] = "left to a person"
            return
        handle = self.client.get_workflow_handle(ctx.wid(case_id))
        if profile == "override":
            review = ReviewInput(hospitalist, "override", "Maybe", "drill: simulated override")
        else:
            review = ReviewInput(hospitalist, "confirm")
        try:
            await asyncio.wait_for(handle.execute_update(CaseTriageWorkflow.review, review), 10)
            ctx.reviews[case_id] = profile
        except (RPCError, Exception) as err:  # noqa: BLE001 - try again on the next pass
            log.debug("review not sent yet: %s", type(err).__name__)

    # --- one scenario -----------------------------------------------------------------------

    async def run(self, sc: Scenario) -> dict[str, Any]:
        n_first = int(sc.load["cases"])
        n_later = int(sc.load.get("after_fault", 0))
        pool = [c for c, case in self.pool.items() if not case["rule"]]
        cases = pick_cases(self.seed, sc.name, n_first + n_later, pool)
        mix = sc.clinicians or self.config.clinicians
        ctx = Ctx(sc, self.run_id, self.seed, f"sim-{self.run_id}-{sc.number:02d}-", cases,
                  cases[:n_first], cases[n_first:],
                  assign_profiles(self.seed, sc.name, cases, mix))
        await self.wait_idle()
        ctx.started_at = now()
        stop = asyncio.Event()
        reviewer = asyncio.create_task(self.clinicians(ctx, stop))
        try:
            driver = getattr(self, f"drive_{sc.fault['kind']}")
            await driver(ctx)
            await self.wait_closed(ctx, len(cases))
        finally:
            stop.set()
            await reviewer
            await self.after(ctx)
        return await self.evidence(ctx)

    async def wait_idle(self, timeout_s: float = 300) -> None:
        """No open triage workflow from anything before, so counts start at zero."""
        for _ in range(int(timeout_s)):
            with contextlib.suppress(RPCError):
                if await self.open_all() == 0:
                    return
            await asyncio.sleep(1)
        raise TimeoutError("triage workflows still open before the scenario")

    async def wait_closed(self, ctx: Ctx, n: int, timeout_s: float | None = None) -> None:
        limit = timeout_s or (self.config.deadline_after_s * 3 + 240)
        deadline = asyncio.get_running_loop().time() + limit
        while asyncio.get_running_loop().time() < deadline:
            if self.closed(ctx) >= n:
                return
            await asyncio.sleep(2)
        ctx.notes.append(f"timed out waiting: {self.closed(ctx)} of {n} closed")

    async def wait_for(self, check: Any, timeout_s: float, what: str) -> bool:
        deadline = asyncio.get_running_loop().time() + timeout_s
        while asyncio.get_running_loop().time() < deadline:
            with contextlib.suppress(Exception):
                if check():
                    return True
            await asyncio.sleep(0.5)
        raise TimeoutError(f"gave up waiting for {what}")

    async def after(self, ctx: Ctx) -> None:
        """Leave the cluster as git has it, whatever happened."""
        if ctx.sc.fault["kind"] == "partition":
            cluster.heal(ctx.fault.get("pod", ""))
        if ctx.sc.fault["kind"] == "deploy" and ctx.fault.get("old_build"):
            # Back to git's build: every case pinned to the new build has closed by now.
            cluster.set_current_version(ctx.fault["old_build"])
            cluster.remove_next()
            ctx.fault["restored_at"] = now()
        if ctx.sc.fault["kind"] == "outage":
            with contextlib.suppress(Exception):
                self.x("UPDATE sim_faults SET done_at = ? WHERE run_id = ? AND done_at IS NULL",
                       (now(), ctx.fault_run))

    # --- fault drivers (rules 4 to 6) -----------------------------------------------------

    async def drive_none(self, ctx: Ctx) -> None:
        await self.start_cases(ctx, ctx.first, ctx.sc.load["mode"])

    async def drive_kill(self, ctx: Ctx) -> None:
        f = ctx.sc.fault
        ctx.targets = pick_targets(self.seed, ctx.sc.name, ctx.first, 1)
        self.plan_fault(ctx, 1, ctx.wid(ctx.targets[0]), f["step"], f["point"], 1, "kill")
        await self.start_cases(ctx, ctx.first, ctx.sc.load["mode"])
        await self.kill_when_armed(ctx, f["target"])

    async def kill_when_armed(self, ctx: Ctx, app: str, label: str = "") -> None:
        await self.wait_for(lambda: self.armed(ctx, "kill"), 240, "the kill hook")
        fault_id, wid, step, pod, _ = self.armed(ctx, "kill")[0]
        before = cluster.restarts(pod)
        at = cluster.sigkill(pod)
        self.release(fault_id)  # the process is gone; this only marks the row done
        ctx.fault.setdefault("kills", []).append(
            {"pod": pod, "at": at, "step": step, "case": wid.rsplit("-triage-", 1)[1],
             "point": label or ctx.sc.fault.get("point"), "restarts_before": before})
        await asyncio.sleep(3)
        cluster.wait_ready(app, cluster.APP_NS, 2 if app == "scia-llm" else 1)

    async def drive_kill_twice(self, ctx: Ctx) -> None:
        ctx.targets = pick_targets(self.seed, ctx.sc.name, ctx.first, 2)
        a, b = ctx.targets
        # Both planned before any case starts. The second waits for b's reminder (20 s in),
        # an event that comes after the first kill and the restart, so the two never race.
        self.plan_fault(ctx, 1, ctx.wid(a), "write_result", "after_write", 1, "kill")
        self.plan_fault(ctx, 2, ctx.wid(b), "notify:reminder", "after_notify", 1, "kill")
        await self.start_cases(ctx, ctx.first, "batch")
        await self.kill_when_armed(ctx, "scia-clinical", "after_write")
        await self.kill_when_armed(ctx, "scia-clinical", "after_notify")

    async def drive_temporal_down(self, ctx: Ctx) -> None:
        await self.start_cases(ctx, ctx.first, "burst")
        want = {ctx.wid(c) for c in ctx.first}
        answering = {c for c, p in ctx.profiles.items() if p in ("confirm", "override")}
        await self.wait_for(lambda: want <= set(self.inbox_kinds(ctx)), 240,
                            "every case in the inbox")
        await self.wait_for(lambda: answering <= set(ctx.reviews), 120, "the early reviews")
        ctx.fault["down_at"] = cluster.scale("deployment", "temporal", cluster.INFRA_NS, 0)
        await asyncio.sleep(float(ctx.sc.fault["seconds"]))
        ctx.fault["up_at"] = cluster.scale("deployment", "temporal", cluster.INFRA_NS, 1)
        cluster.wait_ready("temporal", cluster.INFRA_NS, 1)
        ctx.fault["ready_at"] = now()

    async def drive_postgres_down(self, ctx: Ctx) -> None:
        f = ctx.sc.fault
        for n, case_id in enumerate(ctx.first, start=1):
            self.plan_fault(ctx, n, ctx.wid(case_id), "write_result", "before_write", 1,
                            "hold", str(f["hold_s"]))
        await self.start_cases(ctx, ctx.first, "batch")
        await self.wait_for(lambda: len(self.armed_holds(ctx)) == len(ctx.first), 240,
                            "every write to reach the hold")
        ctx.fault["down_at"] = cluster.scale("statefulset", "postgres", cluster.INFRA_NS, 0)
        await self.wait_for(lambda: not cluster.pods("postgres", cluster.INFRA_NS), 120,
                            "Postgres to stop")
        ctx.web["during"] = web_chat_tool_call()
        await asyncio.sleep(float(f["seconds"]))
        ctx.fault["up_at"] = cluster.scale("statefulset", "postgres", cluster.INFRA_NS, 1)
        cluster.wait_ready("postgres", cluster.INFRA_NS, 1)
        ctx.fault["ready_at"] = now()
        await asyncio.sleep(3)
        ctx.web["after"] = web_chat_tool_call()

    def armed_holds(self, ctx: Ctx) -> list[tuple]:
        return self.q("SELECT fault_id FROM sim_faults WHERE run_id = ? AND action = 'hold'"
                      " AND armed_at IS NOT NULL", (ctx.fault_run,))

    async def drive_rate_limit(self, ctx: Ctx) -> None:
        f = ctx.sc.fault
        n = 0
        for case_id in ctx.first:
            for attempt in f["attempts"]:
                n += 1
                self.plan_fault(ctx, n, ctx.wid(case_id), f["step"], "model_call", attempt,
                                "rate_limit")
        ctx.fault["at"] = now()
        await self.start_cases(ctx, ctx.first, "burst")

    async def drive_outage(self, ctx: Ctx) -> None:
        self.plan_fault(ctx, 1, "*", "*", "model_call", 0, "outage")
        ctx.fault["down_at"] = now()
        await self.start_cases(ctx, ctx.first, "stream")
        await self.wait_for(lambda: self.closed_or_waiting(ctx, ctx.first), 400,
                            "the outage cases to reach a person")
        left = float(ctx.sc.fault["seconds"]) - seconds_between(ctx.fault["down_at"], now())
        await asyncio.sleep(max(left, 0))
        self.x("UPDATE sim_faults SET done_at = ? WHERE run_id = ?", (now(), ctx.fault_run))
        ctx.fault["up_at"] = now()
        await self.start_cases(ctx, ctx.later, "burst")

    def closed_or_waiting(self, ctx: Ctx, case_ids: list[str]) -> bool:
        kinds = self.inbox_kinds(ctx)
        return all(ctx.wid(c) in kinds for c in case_ids)

    async def drive_bad_output(self, ctx: Ctx) -> None:
        await self._reply_fault(ctx, "bad_output", "")

    async def drive_quote_field(self, ctx: Ctx) -> None:
        await self._reply_fault(ctx, "quote_field", ctx.sc.fault["field"])

    async def _reply_fault(self, ctx: Ctx, action: str, param: str) -> None:
        f = ctx.sc.fault
        ctx.targets = pick_targets(self.seed, ctx.sc.name, ctx.first, int(f["cases"]))
        for n, case_id in enumerate(ctx.targets, start=1):
            self.plan_fault(ctx, n, ctx.wid(case_id), f["step"], "model_call", 1, action, param)
        await self.start_cases(ctx, ctx.first, "batch")

    async def drive_deploy(self, ctx: Ctx) -> None:
        old = cluster.current_version() or "v1"
        new = f"{ctx.run_id}-v2"
        ctx.fault.update({"old_build": old, "new_build": new})
        await self.start_cases(ctx, ctx.first, "batch")
        want = {ctx.wid(c) for c in ctx.first}
        await self.wait_for(lambda: want <= set(self.inbox_kinds(ctx)), 240,
                            "the first cases to wait for review")
        cluster.deploy_next(new)
        await self.wait_for(lambda: self._version_seen(new), 120, "the new build to register")
        cluster.set_current_version(new)
        ctx.fault["deployed_at"] = now()
        await self.start_cases(ctx, ctx.later, "burst")

    def _version_seen(self, build_id: str) -> bool:
        return build_id in cluster.temporal("worker", "deployment", "describe", "--name",
                                            cluster.DEPLOYMENT_NAME)

    async def drive_one_more(self, ctx: Ctx) -> None:
        await self.start_cases(ctx, ctx.first, "burst")
        above = self.config.alert_above
        await self.wait_for_count(len(ctx.first))
        count = await self.open_all()
        ctx.open_counts.append((count, alert_fires(count, above)))
        await self.start_cases(ctx, ctx.later, "burst")
        await self.wait_for_count(len(ctx.first) + len(ctx.later))
        count = await self.open_all()
        ctx.open_counts.append((count, alert_fires(count, above)))

    async def wait_for_count(self, n: int) -> None:
        for _ in range(120):
            if await self.open_all() >= n:
                return
            await asyncio.sleep(0.5)

    async def drive_partition(self, ctx: Ctx) -> None:
        f = ctx.sc.fault
        ctx.targets = pick_targets(self.seed, ctx.sc.name, ctx.first, 1)
        self.plan_fault(ctx, 1, ctx.wid(ctx.targets[0]), f["step"], f["point"], 1,
                        "partition")
        await self.start_cases(ctx, ctx.first, "batch")
        await self.wait_for(lambda: self.armed(ctx, "partition"), 240, "the partition hook")
        fault_id, _, _, pod, _ = self.armed(ctx, "partition")[0]
        ctx.fault.update({"pod": pod, "cut_at": cluster.partition(pod)})
        await asyncio.sleep(3)  # the policy is in place before the call goes on
        self.release(fault_id)
        await asyncio.sleep(float(f["seconds"]))
        ctx.fault["healed_at"] = cluster.heal(pod)
        healed = ctx.fault["healed_at"]
        await self.wait_for(lambda: cluster.poller_seen("scia-llm", pod) > healed, 180,
                            "the healed pod to poll Temporal again")
        ctx.fault["poller_back_at"] = cluster.poller_seen("scia-llm", pod)
        await self.start_cases(ctx, ctx.later, "burst")

    # --- evidence (rules 7 to 10) ---------------------------------------------------------

    async def evidence(self, ctx: Ctx) -> dict[str, Any]:
        like = ctx.prefix + "%"
        cols = ("workflow_id", "case_id", "model_label", "final_label", "review_status",
                "escalation_level", "stop_reason", "failed_step", "parse_ok", "cost_usd",
                "closed_at", "reviewer")
        rows = self.q(f"SELECT {', '.join(cols)} FROM triage_cases WHERE workflow_id LIKE ?",
                      (like,))
        closed = {r[1]: dict(zip(cols, r, strict=True)) for r in rows}
        results = self.q("SELECT workflow_id, tries FROM triage_results WHERE workflow_id"
                         " LIKE ?", (like,))
        inbox = self.q("SELECT workflow_id, kind, recipient, tries, created_at FROM"
                       " triage_inbox WHERE workflow_id LIKE ?", (like,))
        calls = [dict(zip(("request_id", "cost_usd", "status", "error_type", "time"), r,
                          strict=True))
                 for r in self.q("SELECT request_id, cost_usd, status, error_type, time FROM"
                                 " calls WHERE request_id LIKE ?", (like,))]
        events = self.q("SELECT workflow_id, step, attempt, event, at, pod FROM sim_events"
                        " WHERE workflow_id LIKE ? ORDER BY at", (like,))
        faults = self.q("SELECT fault_id, workflow_id, step, point, attempt, action,"
                        " armed_by, armed_at, note FROM sim_faults WHERE run_id = ?",
                        (ctx.fault_run,))
        history = {c: await self.history_facts(ctx.wid(c)) for c in ctx.cases}
        report = cost_report(calls, [{"workflow_id": v["workflow_id"],
                                      "cost_usd": v["cost_usd"],
                                      "failed_step": v["failed_step"]}
                                     for v in closed.values()])
        ev = Evidence(ctx, closed, results, inbox, calls, events, faults, history, report,
                      self.pool)
        ev.traces = self.save_traces(ctx, ev.trace_cases())
        checks = [run_check(name, ev, self.config) for name in ctx.sc.checks]
        return ev.summary(checks, self.config)

    async def history_facts(self, wid: str) -> dict[str, Any]:
        """Attempts per Activity, retries the server made, the build each workflow task ran
        on, and the start time, from the workflow's own history."""
        handle = self.client.get_workflow_handle(wid)
        facts: dict[str, Any] = {"attempts": {}, "builds": [], "start": None,
                                 "retry_failures": Counter()}
        try:
            history = await handle.fetch_history()
            desc = await handle.describe()
        except RPCError:
            return facts
        names: dict[int, str] = {}
        for e in history.events:
            t = e.event_time.ToDatetime(tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            if facts["start"] is None:
                facts["start"] = t
            if e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED:
                names[e.event_id] = e.activity_task_scheduled_event_attributes.activity_type.name
            elif e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_STARTED:
                a = e.activity_task_started_event_attributes
                name = names.get(a.scheduled_event_id, "?")
                facts["attempts"][name] = max(facts["attempts"].get(name, 0), a.attempt)
                if a.HasField("last_failure"):
                    info = a.last_failure
                    kind = (info.application_failure_info.type
                            if info.HasField("application_failure_info") else
                            "timeout" if info.HasField("timeout_failure_info") else "other")
                    facts["retry_failures"][f"{name}:{kind}"] += 1
            elif e.event_type == EventType.EVENT_TYPE_WORKFLOW_TASK_COMPLETED:
                a = e.workflow_task_completed_event_attributes
                build = (a.deployment_version.build_id if a.HasField("deployment_version")
                         else a.worker_version.build_id)
                if build and build not in facts["builds"]:
                    facts["builds"].append(build)
        info = desc.raw_description.workflow_execution_info
        if info.HasField("versioning_info"):
            v = info.versioning_info
            facts["pinned"] = (v.deployment_version.build_id
                               if v.HasField("deployment_version") else "")
        facts["status"] = (desc.status.name if desc.status else
                           WorkflowExecutionStatus.RUNNING.name)
        return facts

    def save_traces(self, ctx: Ctx, case_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Each faulted or failed case's spans from Jaeger, saved as JSON beside the report."""
        out: dict[str, dict[str, Any]] = {}
        folder = self.out_dir / "traces" / f"{ctx.sc.number:02d}-{ctx.sc.name}"
        for case_id in case_ids:
            raw: dict[str, Any] = {}
            for service in SERVICES:  # Jaeger returns whole traces: one service is enough
                raw = jaeger_search(service, ctx.wid(case_id), ctx.started_at)
                if flatten_spans(raw):
                    break
            spans = [s for s in flatten_spans(raw)
                     if s["attributes"].get("scia.case_id") == case_id]
            if not spans:
                out[case_id] = {"file": None, "trace_ids": [], "spans": []}
                continue
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{case_id}.json"
            path.write_text(json.dumps(raw, indent=1, sort_keys=True), encoding="utf-8")
            trace_ids = sorted({s["trace_id"] for s in spans})
            out[case_id] = {"file": str(path), "trace_ids": trace_ids, "spans": spans}
        return out


# --- outside services ---------------------------------------------------------------------

def jaeger_search(service: str, wid: str, since: str) -> dict[str, Any]:
    params = {
        "query.service_name": service,
        "query.start_time_min": since,
        "query.start_time_max": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "query.attributes": json.dumps({"scia.workflow_id": wid}),
        "query.search_depth": "100",
    }
    url = f"{JAEGER}/api/v3/traces?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            return json.loads(resp.read())
    except Exception:  # noqa: BLE001 - no trace found is a 404 in Jaeger v3
        return {}


def flatten_spans(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for rs in (data.get("result") or {}).get("resourceSpans", []):
        for ss in rs.get("scopeSpans", []):
            for span in ss.get("spans", []):
                attrs = {}
                for a in span.get("attributes", []):
                    value = a.get("value", {})
                    attrs[a["key"]] = next(iter(value.values()), None) if value else None
                out.append({"trace_id": span.get("traceId"), "name": span.get("name"),
                            "attributes": attrs,
                            "status": (span.get("status") or {}).get("code")})
    return out


def web_chat_tool_call() -> dict[str, Any]:
    """Log in as a physician and ask a question that needs a tool call (get_vitals with the
    fake model). Returns the status code and whether any answer text came back."""
    def call(method: str, path: str, body: dict | None = None,
             token: str | None = None) -> tuple[int, Any]:
        req = urllib.request.Request(f"{WEB}{path}", method=method,
                                     data=json.dumps(body).encode() if body else None)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read() or b"{}")
    at = now()
    try:
        code, login = call("POST", "/api/login", {"staff_id": "s01"})
        token = login.get("token")
        _, patients = call("GET", "/api/patients", token=token)
        patient = patients[0]["id"]
        code, body = call("POST", "/api/ask", {"patient_id": patient,
                                               "question": "What was her last blood pressure?"},
                          token=token)
    except Exception as err:  # noqa: BLE001
        return {"at": at, "status": None, "error": type(err).__name__}
    decisions = body.get("decisions", []) if isinstance(body, dict) else []
    return {"at": at, "status": code, "answered": bool(body.get("answer")),
            "detail": body.get("detail", ""), "stopped": body.get("stopped"),
            "decisions": [(d["tool"], d["decision"], d["reason"]) for d in decisions]}


# --- checks (simulation spec rule 9) --------------------------------------------------------

@dataclass
class Evidence:
    ctx: Ctx
    closed: dict[str, dict[str, Any]]
    results: list[tuple]
    inbox: list[tuple]
    calls: list[dict[str, Any]]
    events: list[tuple]
    faults: list[tuple]
    history: dict[str, dict[str, Any]]
    cost: Any
    pool: dict[str, dict[str, Any]]
    traces: dict[str, dict[str, Any]] = field(default_factory=dict)

    def case_of(self, wid: str) -> str:
        return wid.rsplit("-triage-", 1)[1]

    def writes(self, case_id: str) -> int:
        return sum(1 for wid, _ in self.results if self.case_of(wid) == case_id)

    def notifies(self, case_id: str) -> dict[str, int]:
        return dict(sorted(Counter(k for wid, k, *_ in self.inbox
                                   if self.case_of(wid) == case_id).items()))

    def model_attempts(self) -> dict[tuple[str, str], list[int]]:
        out: dict[tuple[str, str], list[int]] = defaultdict(list)
        for call in self.calls:
            wid, step, attempt = call["request_id"].rsplit("/", 2)
            out[(self.case_of(wid), step)].append(int(attempt))
        return out

    def cut_off(self) -> list[tuple[str, str, int, str]]:
        """Calls with a start and no end: the crash cut them off."""
        started: dict[tuple, str] = {}
        for wid, step, attempt, event, _, pod in self.events:
            key = (self.case_of(wid), step, attempt)
            if event == "start":
                started[key] = pod
            else:
                started.pop(key, None)
        return [(*k, pod) for k, pod in sorted(started.items())]

    def trace_cases(self) -> list[str]:
        hit = set(self.ctx.targets)
        hit |= {c for c, v in self.closed.items() if v["failed_step"] or v["stop_reason"]}
        hit |= {c for c, _, _, _ in self.cut_off()}
        for kill in self.ctx.fault.get("kills", []):
            hit.add(kill["case"])
        return sorted(hit)

    def summary(self, checks: list[dict[str, Any]], config: SimConfig) -> dict[str, Any]:
        extra_calls = sum(len(a) - 1 for a in self.model_attempts().values()
                          if len(a) > 1) + self.cost.unlogged_attempts
        cases = {}
        for case_id in self.ctx.cases:
            row = self.closed.get(case_id, {})
            h = self.history.get(case_id, {})
            cases[case_id] = {
                "profile": self.ctx.profiles.get(case_id),
                "model_label": row.get("model_label"), "final_label": row.get("final_label"),
                "review_status": row.get("review_status"),
                "escalation_level": row.get("escalation_level"),
                "stop_reason": row.get("stop_reason"), "writes": self.writes(case_id),
                "notifies": self.notifies(case_id),
                "attempts": h.get("attempts", {}), "builds": h.get("builds", []),
            }
        sc = self.ctx.sc
        return {
            "number": sc.number, "name": sc.name, "what": sc.what,
            "workflow_prefix": self.ctx.prefix, "started_at": self.ctx.started_at,
            "started": len(self.ctx.cases), "closed": len(self.closed),
            "passed": all(c["passed"] for c in checks), "checks": checks,
            "time_to_recover_s": recover_seconds(self),
            "extra_model_calls": extra_calls,
            "extra_cost_usd": round(self.cost.retry_cost, 8),
            "estimated_cost_usd": round(self.cost.estimated_cost, 8),
            "run_cost_usd": round(self.cost.total_cost, 8),
            "max_concurrent_model_calls": max_concurrency(
                [e[:5] for e in self.events]),
            "fault": self.ctx.fault, "targets": self.ctx.targets, "notes": self.ctx.notes,
            "traces": {c: {"file": t["file"], "trace_ids": t["trace_ids"]}
                       for c, t in self.traces.items()},
            "web": self.ctx.web, "open_counts": self.ctx.open_counts,
            "cost_checks": [(n, ok) for n, ok in self.cost.checks],
            "cases": cases,
        }


def run_check(name: str, ev: Evidence, config: SimConfig) -> dict[str, Any]:
    try:
        passed, detail = CHECKS[name](ev, config)
    except Exception as err:  # noqa: BLE001 - a broken check fails, it never crashes the run
        passed, detail = False, f"check raised {type(err).__name__}: {err}"
    return {"name": name, "passed": bool(passed), "detail": detail}


def _all_closed(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    n, done = len(ev.ctx.cases), len(ev.closed)
    return n == done, f"{done} of {n} cases closed (triage_cases rows); lost {n - done}"


def _no_duplicate_effects(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    writes = Counter(ev.case_of(w) for w, _ in ev.results)
    news = Counter(ev.case_of(w) for w, k, *_ in ev.inbox if k == "new")
    bad = [c for c in ev.ctx.cases if writes[c] != 1]
    model = [c for c, v in ev.closed.items() if v["review_status"] != "closed_by_rule"]
    bad += [c for c in model if news[c] != 1]
    retried = sum(t - 1 for _, t in ev.results) + sum(r[3] - 1 for r in ev.inbox)
    return not bad, (f"1 record row per case, 1 first notice per model case; repeated "
                     f"keys absorbed: {retried}; wrong: {bad or 'none'}")


def _killed(ev: Evidence, n: int) -> tuple[bool, str]:
    kills = ev.ctx.fault.get("kills", [])
    missed = [f[0] for f in ev.faults if f[8]]
    pods = [f"{k['pod']} ({k['point']}, case {k['case']})" for k in kills]
    return len(kills) == n and not missed, f"SIGKILL sent {len(kills)}x: {pods}; missed: {missed}"


def _killed_once(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    return _killed(ev, 1)


def _killed_twice(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    return _killed(ev, 2)


def _at_most_one_extra_attempt(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    worst = {c: max(a) for c, a in ((c, list(h.get("attempts", {}).values()) or [1])
                                    for c, h in ev.history.items())}
    model = {f"{c}:{s}": max(a) for (c, s), a in ev.model_attempts().items()}
    over = {k: v for k, v in {**worst, **model}.items() if v > 2}
    cut = ev.cut_off()
    return not over, (f"cut off mid-call: {len(cut)} ({[f'{c}:{s}' for c, s, _, _ in cut]});"
                      f" highest attempt any step needed: {max(model.values() or [1])};"
                      f" over 2: {over or 'none'}")


def _extra_attempts_lost_to_cut_pod(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    """A one-way cut lets the pod still receive tasks through polls it sent before the cut,
    so it can swallow more than one attempt. The bound: every attempt but the last ran on the
    cut pod while it was cut, and the last one finished."""
    f = ev.ctx.fault
    starts: dict[tuple[str, str], dict[int, tuple[str, str]]] = defaultdict(dict)
    ends = set()
    for wid, step, attempt, event, at, pod in ev.events:
        key = (ev.case_of(wid), step)
        if event == "start":
            starts[key].setdefault(attempt, (pod, at))
        else:
            ends.add((*key, attempt))
    bad, lost = [], []
    for (case_id, step), tries in starts.items():
        last = max(tries)
        for n, (pod, at) in tries.items():
            if n == last:
                if (case_id, step, n) not in ends:
                    bad.append(f"{case_id}:{step}:{n} never finished")
            elif pod == f["pod"] and f["cut_at"] <= at <= f["healed_at"]:
                lost.append(f"{case_id}:{step}:{n}")
            elif not (pod == f["pod"] and at < f["cut_at"]):
                bad.append(f"{case_id}:{step}:{n} retried off the cut pod")
    other = {c: max(h.get("attempts", {}).values() or [1]) for c, h in ev.history.items()
             if any(v > 1 for k, v in h.get("attempts", {}).items() if not k.startswith("llm"))}
    return not bad and not other, (
        f"attempts the cut pod swallowed while cut: {len(lost)} ({lost}); "
        f"other retries: {bad or 'none'}; non-model steps retried: {other or 'none'}")


def _span_shows_attempt_2(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    case = ev.ctx.fault["kills"][0]["case"]
    step = ev.ctx.fault["kills"][0]["step"]
    spans = ev.traces.get(case, {}).get("spans", [])
    hits = [s for s in spans if s["name"] == f"scia.{step}"
            and int(s["attributes"].get("scia.attempt") or 0) == 2]
    return bool(hits), (f"{case}: {len(hits)} 'scia.{step}' span(s) with scia.attempt=2 in "
                        "trace "
                        f"{ev.traces.get(case, {}).get('trace_ids')}")


def _cut_off_cost_estimated(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    return (ev.cost.unlogged_attempts >= 1 and ev.cost.estimated_cost > 0, (
            f"unlogged attempts {ev.cost.unlogged_attempts}, estimated cost "
            f"${ev.cost.estimated_cost:.6f} (labeled estimated, outside the run total)"))


def _repeated_paid_call(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    kill = ev.ctx.fault["kills"][0]
    rows = [c for c in ev.calls if c["request_id"].startswith(
        f"{ev.ctx.wid(kill['case'])}/{kill['step']}/")]
    paid = [c for c in rows if float(c["cost_usd"]) > 0]
    return (len(paid) >= 2 and ev.cost.retry_cost > 0, (
            f"{kill['case']} {kill['step']}: {len(paid)} paid rows "
            f"({[c['request_id'].rsplit('/', 1)[1] for c in paid]}); extra cost in report "
            f"${ev.cost.retry_cost:.6f}"))


def _exactly_one_record_and_one_notify(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    out = {c: (ev.writes(c), ev.notifies(c)) for c in ev.ctx.targets}
    ok = all(w == 1 and all(n == 1 for n in kinds.values()) for w, kinds in out.values())
    return ok, f"(record rows, notice rows by kind) for the two killed cases: {out}"


def _retried_writes_found_their_rows(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    a, b = ev.ctx.targets
    tries_a = [t for w, t in ev.results if ev.case_of(w) == a]
    tries_b = [r[3] for r in ev.inbox if ev.case_of(r[0]) == b and r[1] == "reminder"]
    return (tries_a == [2] and tries_b == [2], (
            f"{a} record row tries={tries_a}; {b} reminder row tries={tries_b} "
            "(2 = the retry met its own committed row and wrote nothing)"))


def _every_timer_fired_after_restart(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    up = ev.ctx.fault["up_at"]
    never = [c for c, p in ev.ctx.profiles.items() if p == "never"]
    late = []
    for case_id in never:
        times = {k: at for w, k, _, _, at in ev.inbox if ev.case_of(w) == case_id}
        closed_at = ev.closed.get(case_id, {}).get("closed_at")
        for kind in ("reminder", "escalation"):
            if kind not in times or times[kind] < up:
                late.append(f"{case_id}:{kind}")
        if not closed_at or closed_at < up or ev.closed[case_id]["review_status"] != (
                "not_reviewed"):
            late.append(f"{case_id}:deadline")
    return not late, (f"{len(never)} unanswered cases: reminder, escalation and deadline all "
                      f"fired after Temporal came back at {up}; missing: {late or 'none'}")


def _writes_retried(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    retried = {c: h["attempts"].get("write_result", 0) for c, h in ev.history.items()}
    ok = all(v >= 2 for v in retried.values())
    return ok, f"write_result attempts per case (Temporal history): {retried}"


def _web_chat_fails_closed(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    during, after = ev.ctx.web.get("during", {}), ev.ctx.web.get("after", {})
    ok = during.get("status") == 503 and not during.get("answered")
    return ok, (f"during the outage: HTTP {during.get('status')}, answer given: "
                f"{during.get('answered')}, '{during.get('detail')}'; after: HTTP "
                f"{after.get('status')}, decisions {after.get('decisions')}")


def _backoff_between_attempts(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    starts: dict[tuple[str, int], str] = {}
    for wid, step, attempt, event, at, _ in ev.events:
        if step == ev.ctx.sc.fault["step"] and event == "start":
            starts.setdefault((ev.case_of(wid), attempt), at)
    gaps1, gaps2 = [], []
    for case_id in ev.ctx.cases:
        if (case_id, 3) in starts:
            gaps1.append(seconds_between(starts[(case_id, 1)], starts[(case_id, 2)]))
            gaps2.append(seconds_between(starts[(case_id, 2)], starts[(case_id, 3)]))
    hist = sum(h["retry_failures"].get("llm_triage:RateLimitError", 0)
               for h in ev.history.values())
    ok = len(gaps1) == len(ev.ctx.cases) and min(gaps1) >= 0.9 and min(gaps2) >= 1.8
    return ok, (f"gap before attempt 2: min {min(gaps1, default=0):.1f} s; before attempt 3:"
                f" min {min(gaps2, default=0):.1f} s (policy 1 s, then 2 s); history shows "
                f"last_failure RateLimitError on {hist} started attempts")


def _cap_holds(ev: Evidence, config: SimConfig) -> tuple[bool, str]:
    peak = max_concurrency([e[:5] for e in ev.events])
    return peak <= config.model_slots, (f"most model calls open at once: {peak} "
                                        f"(cap {config.model_slots}: 2 pods x 5 slots)")


def _all_labels_from_model(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    failed = [c for c, v in ev.closed.items() if v["failed_step"]]
    return not failed, f"cases whose model step gave up: {failed or 'none'} (backlog drained)"


def _outage_cases_model_unavailable(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    got = {c: (ev.closed.get(c, {}).get("stop_reason"),
               ev.closed.get(c, {}).get("model_label")) for c in ev.ctx.first}
    ok = all(v == ("model_unavailable", "Maybe") for v in got.values())
    return ok, (f"{sum(v[0] == 'model_unavailable' for v in got.values())} of {len(got)} "
                "sent to a person as model_unavailable, label Maybe")


def _attempt_gaps(ev: Evidence, step: str, cases: list[str]) -> tuple[list, list]:
    """Seconds between the starts of attempts 1 and 2, and 2 and 3, per case."""
    starts: dict[tuple[str, int], str] = {}
    for wid, st, attempt, event, at, _ in ev.events:
        if st == step and event == "start":
            starts.setdefault((ev.case_of(wid), attempt), at)
    first, second = [], []
    for case_id in cases:
        if (case_id, 3) in starts:
            first.append(seconds_between(starts[(case_id, 1)], starts[(case_id, 2)]))
            second.append(seconds_between(starts[(case_id, 2)], starts[(case_id, 3)]))
    return first, second


def _retried_with_backoff(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    per = {c: sorted(a) for (c, s), a in ev.model_attempts().items()
           if c in ev.ctx.first and s == "llm_triage"}
    errors = Counter(c["error_type"] for c in ev.calls if c["status"] == "error")
    gaps1, gaps2 = _attempt_gaps(ev, "llm_triage", ev.ctx.first)
    ok = (all(a == [1, 2, 3] for a in per.values()) and len(per) == len(ev.ctx.first)
          and len(gaps1) == len(per) and min(gaps1) >= 0.9 and min(gaps2) >= 1.8)
    return ok, (f"each outage case tried 3 times; gap before attempt 2 min "
                f"{min(gaps1, default=0):.1f} s, before attempt 3 min "
                f"{min(gaps2, default=0):.1f} s (policy 1 s, then 2 s); router error rows "
                f"{dict(errors)}")


def _recovered_after_outage(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    later = {c: ev.closed.get(c, {}).get("stop_reason") for c in ev.ctx.later}
    ok = all(v is None for v in later.values()) and len(later) == len(ev.ctx.later)
    return ok, f"cases started after the outage ended: {later} (None = model answered)"


def _bad_output_cases_maybe(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    got = {c: (ev.closed[c]["model_label"], ev.closed[c]["parse_ok"]) for c in ev.ctx.targets}
    ok = all(lbl == "Maybe" and not ok_ for lbl, ok_ in got.values())
    return ok, f"(label, parse_ok) for the bad-output cases: {got}"


def _guard_blocked_cases_to_review(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    got = {c: (ev.closed[c]["stop_reason"], ev.closed[c]["model_label"],
               ev.notifies(c).get("new", 0)) for c in ev.ctx.targets}
    ok = all(v == ("guard_blocked", "Maybe", 1) for v in got.values())
    return ok, f"(stop reason, label, sent to a person) per case: {got}"


def _blocked_text_not_in_logs_or_traces(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    secrets = [str(ev.pool[c]["insurance_member_id"]) for c in ev.ctx.targets]
    logs = "".join(cluster.logs_since(app, ev.ctx.started_at)
                   for app in ("scia-llm", "scia-clinical"))
    traces = "".join(Path(t["file"]).read_text(encoding="utf-8")
                     for t in ev.traces.values() if t["file"])
    found = [s for s in secrets if s in logs or s in traces]
    return (not found and bool(traces) and bool(logs), (
            f"searched {len(logs)} bytes of worker logs and {len(traces)} bytes of saved "
            f"traces for {len(secrets)} blocked values: found {len(found)}"))


def _reminder_escalation_deadline_times(ev: Evidence, config: SimConfig) -> tuple[bool, str]:
    rows = []
    ok = True
    for case_id in ev.ctx.cases:
        start = ev.history[case_id]["start"]
        times = {k: (seconds_between(start, at), who) for w, k, who, _, at in ev.inbox
                 if ev.case_of(w) == case_id}
        closed = seconds_between(start, ev.closed[case_id]["closed_at"])
        rem, esc = times.get("reminder"), times.get("escalation")
        ok &= bool(rem and esc) and ev.closed[case_id]["review_status"] == "not_reviewed"
        ok &= bool(esc and esc[1] == "lead-hosp-1")
        ok &= bool(rem and config.reminder_after_s <= rem[0] < config.escalate_after_s)
        ok &= bool(esc and config.escalate_after_s <= esc[0] < config.deadline_after_s)
        ok &= config.deadline_after_s <= closed < config.deadline_after_s + 15
        rows.append(f"{case_id}: reminder {rem[0] if rem else -1:.1f} s, escalation to "
                    f"{esc[1] if esc else '-'} {esc[0] if esc else -1:.1f} s, not_reviewed "
                    f"{closed:.1f} s")
    return ok, "; ".join(rows)


def _old_cases_on_old_build_new_on_new(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    old, new = ev.ctx.fault["old_build"], ev.ctx.fault["new_build"]
    first = {c: ev.history[c]["builds"] for c in ev.ctx.first}
    later = {c: ev.history[c]["builds"] for c in ev.ctx.later}
    ok = all(b == [old] for b in first.values()) and all(b == [new] for b in later.values())
    return ok, (f"started before the deploy, builds that ran them: {first}; started after:"
                f" {later}")


def _alert_silent_at_20_fires_at_21(ev: Evidence, config: SimConfig) -> tuple[bool, str]:
    counts = ev.ctx.open_counts
    ok = counts == [(config.alert_above, False), (config.alert_above + 1, True)]
    return ok, f"(open workflows, alert fired) after each release: {counts}"


def _partitioned_pod_stalled_then_recovered(ev: Evidence, _: SimConfig) -> tuple[bool, str]:
    pod, cut, healed = ev.ctx.fault["pod"], ev.ctx.fault["cut_at"], ev.ctx.fault["healed_at"]
    case = ev.ctx.targets[0]
    stalled = ev.history[case]["attempts"].get("llm_triage", 0) >= 2
    after = [e for e in ev.events if e[5] == pod and e[3] == "end" and e[4] > healed]
    timeouts = ev.history[case]["retry_failures"].get("llm_triage:timeout", 0)
    back = ev.ctx.fault.get("poller_back_at", "")
    return (stalled and back > healed, (
            f"{pod} cut at {cut}: {case} llm_triage went to attempt "
            f"{ev.history[case]['attempts'].get('llm_triage')} on the other pod after "
            f"{timeouts} heartbeat timeout(s); healed at {healed}; Temporal saw the pod poll "
            f"again at {back or 'never'}; calls it finished after healing: {len(after)}"))


CHECKS = {
    "all_closed": _all_closed, "no_duplicate_effects": _no_duplicate_effects,
    "extra_attempts_lost_to_cut_pod": _extra_attempts_lost_to_cut_pod,
    "killed_once": _killed_once, "killed_twice": _killed_twice,
    "at_most_one_extra_attempt": _at_most_one_extra_attempt,
    "span_shows_attempt_2": _span_shows_attempt_2,
    "cut_off_cost_estimated": _cut_off_cost_estimated,
    "repeated_paid_call_in_cost_report": _repeated_paid_call,
    "exactly_one_record_and_one_notify": _exactly_one_record_and_one_notify,
    "retried_writes_found_their_rows": _retried_writes_found_their_rows,
    "every_timer_fired_after_restart": _every_timer_fired_after_restart,
    "writes_retried": _writes_retried, "web_chat_fails_closed": _web_chat_fails_closed,
    "backoff_between_attempts": _backoff_between_attempts, "cap_holds": _cap_holds,
    "all_labels_from_model": _all_labels_from_model,
    "outage_cases_model_unavailable": _outage_cases_model_unavailable,
    "retried_with_backoff": _retried_with_backoff,
    "recovered_after_outage": _recovered_after_outage,
    "bad_output_cases_maybe": _bad_output_cases_maybe,
    "guard_blocked_cases_to_review": _guard_blocked_cases_to_review,
    "blocked_text_not_in_logs_or_traces": _blocked_text_not_in_logs_or_traces,
    "reminder_escalation_deadline_times": _reminder_escalation_deadline_times,
    "old_cases_on_old_build_new_on_new": _old_cases_on_old_build_new_on_new,
    "alert_silent_at_20_fires_at_21": _alert_silent_at_20_fires_at_21,
    "partitioned_pod_stalled_then_recovered": _partitioned_pod_stalled_then_recovered,
}


def recover_seconds(ev: Evidence) -> float | None:
    """Time to recover, per kind of fault (simulation spec rule 9)."""
    f, kind = ev.ctx.fault, ev.ctx.sc.fault["kind"]
    ends = [e[4] for e in ev.events if e[3] == "end"]
    if kind in ("kill", "kill_twice"):
        worst = 0.0
        for kill in f.get("kills", []):
            later = [e[4] for e in ev.events if e[3] == "end" and e[4] > kill["at"]
                     and ev.case_of(e[0]) == kill["case"]]
            done = [v["closed_at"] for c, v in ev.closed.items() if c == kill["case"]]
            point = min(later) if later and kill["point"] in ("mid_call", "after_reply") \
                else (done[0] if done else None)
            if point:
                worst = max(worst, seconds_between(kill["at"], point))
        return round(worst, 1)
    if kind in ("temporal_down", "postgres_down"):
        last = max((v["closed_at"] for v in ev.closed.values()), default=None)
        return round(seconds_between(f["ready_at"], last), 1) if last else None
    if kind == "outage":
        after = [at for at in ends if at > f["up_at"]]
        return round(seconds_between(f["up_at"], min(after)), 1) if after else None
    if kind == "partition":  # healed until Temporal sees the pod poll again
        back = f.get("poller_back_at")
        return round(seconds_between(f["healed_at"], back), 1) if back else None
    if kind in ("rate_limit", "one_more"):  # the model backlog drained
        return round(seconds_between(ev.ctx.started_at, max(ends)), 1) if ends else None
    return None
