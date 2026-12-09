"""The live metrics dashboard's API (docs/specs/chat-load-and-metrics.md, Part C).

GET  /api/metrics/runs        every chat-load run, newest first
GET  /api/metrics?run_id=...  every number the dashboard shows for one run
POST /api/metrics/cites       the chart-review citation check: yes or no, nothing else

Every number comes from stored rows: chat_load (the load runner's view of each question),
calls (the router log: tokens, cost, model) and audit (the guard's decisions), joined on
request_id (rule C1). Counts, labels, tokens, seconds and dollars only: no patient IDs and
no text (rule B6). The tables must share one database, so this needs Postgres; without it
there are no runs.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from contextlib import closing
from itertools import pairwise
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from scia.data.loader import open_readonly
from scia.evals.graders import check_citations, record_dates
from scia.store.db import Target, connect

router = APIRouter()

# ChatEHR's own figures, shown beside SCIA's (rule C2). From Shah et al., "Adoption and Use
# of LLMs at an Academic Medical Center", arXiv 2602.00074 v2, read 2026-12-08.
CHATEHR: dict[str, Any] = {
    "source": "Shah et al., arXiv 2602.00074 v2 (Stanford ChatEHR), Monitoring and Evaluation",
    "latency": "Most queries answered in under 20 s; up to 50 s for large records",
    "cost_per_question_usd": 0.16,
    "monthly_cost": "About $1,500 a month in LLM costs",
    "multi_turn_share": 0.25,
    "tasks": "Summaries 30.3% and record review 27.6% of queries",
    "daily_users": "About 100 daily active users; 2,800+ sessions a week",
    "tokens": "About 35% of queries under 120K tokens; 19B tokens in all",
    "record_kinds": "Over 50% of sessions use outside-hospital data; a third use every type",
    "unsupported_claims": "2.33 unsupported claims per summary (0.73 hallucinations, "
                          "1.60 inaccuracies); 50% with one or none",
    "feedback": "About 5% of users give feedback; two-thirds thumbs up",
}
LATENCY_EDGES = (0, 1, 2, 3, 5, 8, 13, 20, 30, 50, 80)
TOKEN_EDGES = (0, 500, 1000, 2000, 4000, 8000, 16000, 32000, 64000)


def percentile(values: Sequence[float], p: float) -> float | None:
    """Nearest rank: the smallest value with at least p% of values at or below it."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(math.ceil(p / 100 * len(ordered)), 1) - 1]


def _histogram(values: Sequence[float], edges: Sequence[float]) -> list[dict[str, Any]]:
    """Counts per bin [lo, hi); values past the last edge go in one open-ended bin."""
    bins = [{"lo": lo, "hi": hi, "count": 0} for lo, hi in pairwise(edges)]
    top = max(values, default=0)
    if top >= edges[-1]:
        bins.append({"lo": edges[-1], "hi": max(top * 1.01, edges[-1] + 1), "count": 0})
    for v in values:
        for b in bins:
            if b["lo"] <= v < b["hi"]:
                b["count"] += 1
                break
    return bins


def _round(value: float | None, digits: int = 3) -> float | None:
    return None if value is None else round(value, digits)


def list_runs(target: Target) -> list[dict[str, Any]]:
    cols = ("run_id", "started_at", "finished_at", "users", "minutes", "model", "budget",
            "seed", "target", "status", "stop_reason", "sessions_planned")
    try:
        with connect(target) as conn:
            rows = conn.execute(f"SELECT {', '.join(cols)} FROM chat_load_runs"
                                " ORDER BY started_at DESC").fetchall()
    except Exception as error:
        if "chat_load_runs" in str(error) or "does not exist" in str(error):
            return []
        raise
    return [dict(zip(cols, row, strict=True)) for row in rows]


def run_metrics(target: Target, run_id: str) -> dict[str, Any] | None:
    """Every number the dashboard shows for one run, or None for an unknown run."""
    run = next((r for r in list_runs(target) if r["run_id"] == run_id), None)
    if run is None:
        return None
    with connect(target) as conn:
        questions = conn.execute(
            "SELECT session_id, turn, sim_user, patient_id, task, started_at, seconds,"
            " outcome, request_id, cited FROM chat_load WHERE run_id = ? ORDER BY id",
            (run_id,)).fetchall()
        calls = conn.execute(
            "SELECT k.request_id, k.model, k.input_tokens, k.output_tokens, k.cost_usd"
            " FROM calls k WHERE k.request_id IN"
            " (SELECT request_id FROM chat_load WHERE run_id = ?)", (run_id,)).fetchall()
        audit = conn.execute(
            "SELECT a.request_id, a.tool, a.decision, a.reason FROM audit a WHERE"
            " a.request_id IN (SELECT request_id FROM chat_load WHERE run_id = ?)",
            (run_id,)).fetchall()
    try:  # its own connection: a missing table must not spoil the reads above
        with connect(target) as conn:
            spent = conn.execute(
                "SELECT COALESCE(SUM(usd), 0) FROM spend WHERE real AND status = 'spent' AND"
                " request_id IN (SELECT request_id FROM chat_load WHERE run_id = ?)",
                (run_id,)).fetchone()[0]
    except Exception:  # noqa: BLE001 - a store with no spend ledger has spent nothing
        spent = 0.0

    per_request: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"in": 0, "out": 0, "cost": 0.0, "model": ""})
    for rid, model, tin, tout, cost in calls:
        r = per_request[rid]
        r["in"] += tin
        r["out"] += tout
        r["cost"] += cost
        r["model"] = model
    session_of = {q[8]: q[0] for q in questions if q[8]}
    tools_by_session: dict[str, set[str]] = defaultdict(set)
    guard: Counter[tuple[str, str]] = Counter()
    for rid, tool, decision, reason in audit:
        guard[(decision, reason)] += 1
        if decision == "allow":
            tools_by_session[session_of[rid]].add(tool)

    latencies = [q[6] for q in questions]
    turns: Counter[str] = Counter(q[0] for q in questions)
    answered = [q for q in questions if q[7] == "answered"]
    costed = [per_request[q[8]] for q in answered if q[8] in per_request]
    cost = sum(r["cost"] for r in costed)
    errors = sum(q[7] in ("error", "timeout") for q in questions)
    checked = [q[9] for q in questions if q[9] is not None]

    minutes: dict[str, list[Any]] = defaultdict(list)
    for q in questions:
        minutes[q[5][11:16]].append(q)
    per_minute = []
    for minute in sorted(minutes):
        qs = minutes[minute]
        reqs = [per_request[q[8]] for q in qs if q[8] in per_request]
        lat = [q[6] for q in qs]
        per_minute.append({
            "minute": minute, "questions": len(qs),
            "errors": sum(q[7] in ("error", "timeout") for q in qs),
            "active_users": len({q[2] for q in qs}),
            "latency_p50_s": _round(percentile(lat, 50)),
            "latency_p95_s": _round(percentile(lat, 95)),
            "input_tokens": sum(r["in"] for r in reqs),
            "output_tokens": sum(r["out"] for r in reqs),
            "cost_usd": _round(sum(r["cost"] for r in reqs), 6),
        })

    models = Counter(per_request[q[8]]["model"] for q in answered if q[8] in per_request)
    kinds = Counter(t for tools in tools_by_session.values() for t in tools)
    return {
        "run": run,
        "chatehr": CHATEHR,
        "totals": {
            "questions": len(questions),
            "answered": len(answered),
            "sessions": len(turns),
            "users": len({q[2] for q in questions}),
            "patients": len({q[3] for q in questions}),
            "errors": errors,
            "error_rate": _round(errors / len(questions)) if questions else 0.0,
            "timeouts": sum(q[7] == "timeout" for q in questions),
            "paused": sum(q[7] == "paused" for q in questions),
            "latency_p50_s": _round(percentile(latencies, 50)),
            "latency_p95_s": _round(percentile(latencies, 95)),
            "latency_p99_s": _round(percentile(latencies, 99)),
            "input_tokens": sum(r["in"] for r in costed),
            "output_tokens": sum(r["out"] for r in costed),
            "tokens_per_question": _round(
                sum(r["in"] + r["out"] for r in costed) / len(costed), 1) if costed else None,
            "cost_usd": _round(cost, 6),
            "cost_per_question_usd": _round(cost / len(costed), 6) if costed else None,
            "real_spend_usd": _round(float(spent), 6),
            "multi_turn_share": _round(sum(n > 1 for n in turns.values()) / len(turns))
            if turns else 0.0,
            "chart_reviews_checked": len(checked),
            "chart_reviews_cited": sum(checked),
        },
        "per_minute": per_minute,
        "latency_hist": _histogram(latencies, LATENCY_EDGES),
        "tokens_hist": _histogram([r["in"] + r["out"] for r in costed], TOKEN_EDGES),
        "tasks": [{"task": t, "questions": n}
                  for t, n in Counter(q[4] for q in questions).most_common()],
        "record_kinds": [{"tool": t, "sessions": n} for t, n in kinds.most_common()],
        "guard": [{"decision": d, "reason": r, "count": n}
                  for (d, r), n in guard.most_common()],
        "outcomes": [{"outcome": o, "count": n}
                     for o, n in Counter(q[7] for q in questions).most_common()],
        "models": [{"model": m, "questions": n} for m, n in models.most_common()],
    }


# --- Routes ------------------------------------------------------------------------------


def _check(request: Request, authorization: str | None) -> None:
    from scia.web.app import check_token  # app imports this module: import here
    check_token(authorization, request.app.state.config.guard.secret)


@router.get("/api/metrics/runs")
def get_runs(request: Request,
             authorization: Annotated[str | None, Header()] = None) -> list[dict[str, Any]]:
    _check(request, authorization)
    target = request.app.state.metrics_target
    return [] if target is None else list_runs(target)


@router.get("/api/metrics")
def get_metrics(request: Request, run_id: str,
                authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    _check(request, authorization)
    target = request.app.state.metrics_target
    found = None if target is None else run_metrics(target, run_id)
    if found is None:
        raise HTTPException(status_code=404, detail="unknown run")
    return found


class CitesRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=100)
    answer: str = Field(default="", max_length=20000)


@router.post("/api/metrics/cites")
def post_cites(request: Request, body: CitesRequest,
               authorization: Annotated[str | None, Header()] = None) -> dict[str, bool]:
    """The chart-review citation check for a load run's answer: yes or no only. The answer
    is not stored or logged."""
    _check(request, authorization)
    with closing(open_readonly(request.app.state.config.guard.patient_db)) as conn:
        dates = record_dates(conn, body.patient_id)
    return {"passed": check_citations(body.answer, dates) == ""}
