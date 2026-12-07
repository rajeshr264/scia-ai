# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Start a nightly triage run, review some cases as a stand-in clinician, print the counts.

    kubectl port-forward -n scia-infra svc/temporal 7233:7233 &
    kubectl port-forward -n scia-infra svc/postgres 55432:5432 &
    SCIA_CODEC_KEY=... SCIA_DATABASE_URL=... uv run python scripts/triage_run.py \
        --cases 20 --tag r1- --review-half

Spec: docs/specs/scm-triage-workflow.md (the check). Case IDs are a seeded sample, so a run
with the same --seed picks the same cases. Workflow IDs are <tag>triage-<case ID>."""

import argparse
import asyncio
import json
import os
import random
import time
from pathlib import Path

from temporalio.service import RPCError, RPCStatusCode

from scia.store.db import connect as db_connect
from scia.triage.activities import load_cases
from scia.triage.model import CLINICAL_QUEUE, CaseSettings, NightlyInput, ReviewInput
from scia.triage.store import counts
from scia.triage.worker import connect
from scia.triage.workflows import CaseTriageWorkflow, NightlyTriageWorkflow

ROOT = Path(__file__).resolve().parent.parent


def pick_cases(n: int, seed: int) -> list[str]:
    ids = sorted(load_cases(ROOT / "data" / "eval" / "scm_cases.jsonl"))
    return sorted(random.Random(seed).sample(ids, n))


async def review_half(client, workflow_ids: list[str]) -> int:
    """Confirm every other case as its hospitalist; leave the rest to the timers."""
    reviewed = 0
    for wid in workflow_ids[::2]:
        handle = client.get_workflow_handle(wid)
        status = {"review_status": "starting"}
        for _ in range(600):
            try:
                status = await handle.query(CaseTriageWorkflow.status)
            except RPCError as err:  # the nightly has not started this child yet
                if err.status != RPCStatusCode.NOT_FOUND:
                    raise
            if status["review_status"] != "starting":
                break
            await asyncio.sleep(0.5)
        if status["review_status"] == "awaiting_review":
            await handle.execute_update(CaseTriageWorkflow.review,
                                        ReviewInput(status["hospitalist"], "confirm"))
            reviewed += 1
    return reviewed


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cases", type=int, default=20)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--tag", default="", help="workflow ID prefix, so runs never collide")
    p.add_argument("--run-date", default="2026-12-07")
    p.add_argument("--review-half", action="store_true")
    p.add_argument("--reminder", type=float, default=20)
    p.add_argument("--escalate", type=float, default=40)
    p.add_argument("--deadline", type=float, default=60)
    p.add_argument("--fail", action="append", default=[], metavar="CASE:STEP",
                   help="drill: this case's model step fails on every attempt")
    p.add_argument("--search-attributes", action="store_true")
    p.add_argument("--cost-limit", type=float, default=0.05, help="per-case limit, USD")
    args = p.parse_args()

    client = await connect(os.environ)
    case_ids = pick_cases(args.cases, args.seed)
    settings = CaseSettings(reminder_after_s=args.reminder, escalate_after_s=args.escalate,
                            deadline_after_s=args.deadline,
                            search_attributes=args.search_attributes,
                            cost_limit_usd=args.cost_limit)
    fail = dict(f.split(":", 1) for f in args.fail)
    nightly = NightlyInput(args.run_date, case_ids, settings, fail, id_prefix=args.tag)
    started = time.monotonic()
    handle = await client.start_workflow(
        NightlyTriageWorkflow.run, nightly, id=f"{args.tag}nightly-{args.run_date}",
        task_queue=CLINICAL_QUEUE)
    print(f"started {handle.id}: {len(case_ids)} cases")
    reviewed = 0
    if args.review_half:
        reviewed = await review_half(client, [f"{args.tag}triage-{c}" for c in case_ids])
    summary = await handle.result()
    print(f"nightly closed after {time.monotonic() - started:.0f} s; reviewed by script: "
          f"{reviewed}")
    print("summary:", json.dumps(summary.__dict__))
    url = os.environ.get("SCIA_DATABASE_URL")
    if url:
        prefix = f"{args.tag}triage-"
        print("store:", json.dumps(counts(url, prefix)))
        with db_connect(url) as conn:
            rows = conn.fetch_dicts(
                "SELECT kind, COUNT(*) AS n FROM triage_inbox WHERE workflow_id LIKE ?"
                " GROUP BY kind ORDER BY kind", (prefix + "%",))
            routes = conn.fetch_dicts(
                "SELECT route, COUNT(*) AS n FROM triage_cases WHERE workflow_id LIKE ?"
                " GROUP BY route ORDER BY route", (prefix + "%",))
            calls = conn.execute("SELECT COUNT(*) FROM calls WHERE request_id LIKE ?",
                                 (prefix + "%",)).fetchone()[0]
        print("inbox by kind:", {r["kind"]: r["n"] for r in rows})
        print("cases by route:", {r["route"]: r["n"] for r in routes})
        print("model calls in the router log:", calls)


if __name__ == "__main__":
    asyncio.run(main())
