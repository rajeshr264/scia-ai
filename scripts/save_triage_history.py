# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Save one case workflow's history for the replay test (spec: scm-triage-workflow.md).

    uv run python scripts/save_triage_history.py

Runs case SCM-001 with the fake model on Temporal's time-skipping test server, with no
codec, so the saved history is readable (the case is synthetic). Rerun it only when a
workflow change is meant to break replay; then old histories need worker versioning."""

import asyncio
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from scia.router.router import load_router_config
from scia.triage.activities import TriageActivities
from scia.triage.fake import fake_parse_completion, fake_triage_completion
from scia.triage.model import CLINICAL_QUEUE, LLM_QUEUE, CaseInput, CaseSettings
from scia.triage.store import init_triage_store
from scia.triage.workflows import WORKFLOWS, CaseTriageWorkflow

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "data" / "triage_case_history.json"


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        init_triage_store(Path(tmp) / "triage.db")
        acts = TriageActivities(
            store=Path(tmp) / "triage.db", cases_path=ROOT / "data/eval/scm_cases.jsonl",
            router_config=load_router_config(ROOT / "config/models.yaml"),
            router_log=Path(tmp) / "router.db",
            complete_triage=fake_triage_completion, complete_parse=fake_parse_completion)
        env = await WorkflowEnvironment.start_time_skipping()
        pool = ThreadPoolExecutor(4)
        async with (Worker(env.client, task_queue=CLINICAL_QUEUE, workflows=WORKFLOWS,
                           activities=acts.clinical(), activity_executor=pool),
                    Worker(env.client, task_queue=LLM_QUEUE, activities=acts.llm(),
                           activity_executor=pool)):
            # No review: the history covers the reminder, the escalation and the deadline.
            handle = await env.client.start_workflow(
                CaseTriageWorkflow.run,
                CaseInput("SCM-001", "2026-12-07",
                          CaseSettings(reminder_after_s=60, escalate_after_s=120,
                                       deadline_after_s=180)),
                id="triage-SCM-001-saved", task_queue=CLINICAL_QUEUE)
            outcome = await handle.result()
            history = await handle.fetch_history()
        await env.shutdown()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(history.to_json_dict(), indent=1) + "\n")
    print(f"saved {len(history.events)} events to {OUT.relative_to(ROOT)}: "
          f"{outcome.review_status}, escalation {outcome.escalation_level}")


if __name__ == "__main__":
    asyncio.run(main())
