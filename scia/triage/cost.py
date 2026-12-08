"""The cost report (spec docs/specs/cost-tracking.md, rules 5 and 6). Pure: it takes router
rows and triage_cases rows and gives totals per case, per step and per run, the extra cost
of retries, attempts a crash left unlogged, and checks that the totals add up."""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

TOLERANCE = 1e-9


@dataclass
class CostReport:
    per_case: dict[str, dict[str, float]]
    per_step: dict[str, dict[str, float]]
    total_cost: float
    calls: int
    workflow_cost: float  # what the workflows recorded in triage_cases
    uncounted_cost: float  # attempts the workflows did not count
    retry_cost: float  # every row past the first one per (case, step)
    unlogged_attempts: int  # gaps in a step's attempt numbers
    estimated_cost: float = 0.0  # P07: what the unlogged attempts likely cost (labeled)
    checks: list[tuple[str, bool]] = field(default_factory=list)


def _split(request_id: str) -> tuple[str, str, int]:
    wid, step, attempt = request_id.rsplit("/", 2)
    return wid, step, int(attempt)


def cost_report(calls: list[dict[str, Any]], cases: list[dict[str, Any]]) -> CostReport:
    per_case: dict[str, dict[str, float]] = {
        c["workflow_id"]: {"cost": 0.0, "calls": 0, "retry_cost": 0.0, "estimated_cost": 0.0}
        for c in cases}
    per_step: dict[str, dict[str, float]] = defaultdict(lambda: {"cost": 0.0, "calls": 0})
    attempts: dict[tuple[str, str], dict[int, float]] = defaultdict(dict)
    for row in calls:
        wid, step, attempt = _split(row["request_id"])
        cost = float(row["cost_usd"])
        case = per_case.setdefault(wid, {"cost": 0.0, "calls": 0, "retry_cost": 0.0,
                                         "estimated_cost": 0.0})
        case["cost"] += cost
        case["calls"] += 1
        per_step[step]["cost"] += cost
        per_step[step]["calls"] += 1
        attempts[(wid, step)][attempt] = cost

    failed = {c["workflow_id"]: c.get("failed_step") for c in cases}
    retry_cost = uncounted = estimated = 0.0
    unlogged = 0
    for (wid, step), by_attempt in attempts.items():
        last = max(by_attempt)
        gaps = last - len(by_attempt)
        unlogged += gaps  # attempt numbers that never wrote a row
        # P07: a cut-off call may still be billed. Estimate it at what the same step's logged
        # paid attempts cost; the report labels it estimated, never adds it to the total.
        paid = [by_attempt[n] for n in sorted(by_attempt) if by_attempt[n] > 0]
        guess = gaps * (sum(paid) / len(paid) if paid else 0.0)
        estimated += guess
        per_case[wid]["estimated_cost"] = per_case[wid].get("estimated_cost", 0.0) + guess
        # Money spent past one paid call for this step. A refused call (a 429, an outage)
        # costs nothing, so retries after one are not extra cost (P07 fix).
        extra = sum(paid) - (paid[0] if paid else 0.0)
        retry_cost += extra
        per_case[wid]["retry_cost"] += extra
        # The workflow counted only the attempt that returned: the last, unless the step failed.
        counted = 0.0 if failed.get(wid) == step else by_attempt[last]
        uncounted += sum(by_attempt.values()) - counted

    total = sum(c["cost"] for c in per_case.values())
    workflow_cost = sum(float(c["cost_usd"]) for c in cases)
    report = CostReport(dict(per_case), dict(per_step), total, len(calls), workflow_cost,
                        uncounted, retry_cost, unlogged, estimated)
    run_total = sum(float(r["cost_usd"]) for r in calls)
    report.checks = [
        ("per-case sum = run total", abs(total - run_total) < TOLERANCE),
        ("per-step sum = run total",
         abs(sum(s["cost"] for s in per_step.values()) - run_total) < TOLERANCE),
        ("run total = recorded by workflows + attempts they did not count",
         abs(run_total - (workflow_cost + uncounted)) < TOLERANCE),
    ]
    return report


def format_report(r: CostReport, top: int = 5) -> str:
    lines = [
        (f"run total: ${r.total_cost:.6f} over {r.calls} model calls, "
        f"{len(r.per_case)} cases"),
        (f"recorded by the workflows: ${r.workflow_cost:.6f}; "
        f"attempts they did not count: ${r.uncounted_cost:.6f}"),
        f"extra cost of retries: ${r.retry_cost:.6f}; unlogged attempts: {r.unlogged_attempts}",
        (f"estimated cost of the unlogged attempts: ${r.estimated_cost:.6f} (estimated: "
         "a call cut off by a crash leaves no row; not in the run total)"),
        "per step:",
        *(f"  {step:<12} {s['calls']:>4} calls  ${s['cost']:.6f}"
          for step, s in sorted(r.per_step.items())),
        f"per case (top {top} by cost):",
        *(f"  {wid:<28} {c['calls']:>3} calls  ${c['cost']:.6f}  retries ${c['retry_cost']:.6f}"
          for wid, c in sorted(r.per_case.items(), key=lambda kv: -kv[1]["cost"])[:top]),
        "checks:",
        *(f"  {'ok ' if ok else 'BAD'} {name}" for name, ok in r.checks),
    ]
    return "\n".join(lines)
