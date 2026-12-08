"""The run report (simulation spec rule 9): one Markdown table per run, plus each check's
detail. Written from report.json only, so the table can be rebuilt without the cluster."""

from pathlib import Path
from typing import Any

from scia.provenance import provenance_line

JAEGER_UI = "http://localhost:16686/trace/"


def _money(x: float | None) -> str:
    return "-" if x is None else f"${x:.6f}"


def _secs(x: float | None) -> str:
    return "-" if x is None else f"{x:.1f} s"


def trace_links(scenario: dict[str, Any], base: Path) -> str:
    parts = []
    for case_id, t in sorted(scenario["traces"].items()):
        if not t["file"]:
            parts.append(f"{case_id}: none found")
            continue
        rel = Path(t["file"]).relative_to(base)
        ids = ", ".join(f"[{i[:8]}]({JAEGER_UI}{i})" for i in t["trace_ids"][:2])
        parts.append(f"[{case_id}]({rel}) {ids}")
    return "<br>".join(parts) or "-"


def render(report: dict[str, Any], base: Path) -> str:
    head = report["run"]
    lines = [
        f"# Simulation run {head['run_id']}",
        "",
        (f"Seed {head['seed']}, started {head['started_at']}, finished "
         f"{head['finished_at']}. Fake model only (real spend $0). Workflow IDs start "
         f"`sim-{head['run_id']}-`, so this run started every workflow itself: "
         f"{head['started']} started, {head['already_started']} deduplicated by ID reuse."),
        "",
        f"Command: `{head['command']}`",
        "",
        provenance_line(head),
        "",
        ("| # | Scenario | Result | Checks | Time to recover | Extra model calls | "
         "Extra cost | Estimated cut-off cost | Max calls at once | "
         "Traces (saved JSON, Jaeger) |"),
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in report["scenarios"]:
        passed = sum(c["passed"] for c in s["checks"])
        lines.append(
            f"| {s['number']} | {s['name']} | {'pass' if s['passed'] else '**FAIL**'} | "
            f"{passed}/{len(s['checks'])} | {_secs(s['time_to_recover_s'])} | "
            f"{s['extra_model_calls']} | {_money(s['extra_cost_usd'])} | "
            f"{_money(s['estimated_cost_usd'])} | {s['max_concurrent_model_calls']} | "
            f"{trace_links(s, base)} |")
    lines += ["", ("Extra cost: model calls paid more than once (retries after a reply). "
                   "Estimated: attempts a crash cut off, which leave no router row; priced at "
                   "what the same step cost, and never added to the run total."), ""]
    for s in report["scenarios"]:
        lines += [f"## {s['number']}. {s['name']}", "", s["what"], ""]
        for c in s["checks"]:
            lines.append(f"- {'pass' if c['passed'] else '**FAIL**'} `{c['name']}`: "
                         f"{c['detail']}")
        if s["notes"]:
            lines.append(f"- notes: {'; '.join(s['notes'])}")
        lines.append("")
    return "\n".join(lines) + "\n"
