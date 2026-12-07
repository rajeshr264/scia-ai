"""Run one triage worker (spec rules 12 to 14).

    python -m scia.triage.worker scia-clinical    # workflows + clinical Activities
    python -m scia.triage.worker scia-llm         # model Activities, capped per pod

Settings come from the environment: SCIA_TEMPORAL_ADDRESS, SCIA_TEMPORAL_NAMESPACE,
SCIA_CODEC_KEY (required), SCIA_DATABASE_URL, SCIA_FAKE_MODEL, SCIA_LLM_MAX_CONCURRENT,
SCIA_BUILD_ID (turns on worker versioning)."""

import asyncio
import logging
import os
import signal
import sys
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from temporalio.client import Client
from temporalio.common import VersioningBehavior, WorkerDeploymentVersion
from temporalio.worker import Worker, WorkerDeploymentConfig

from scia.sim.faults import startup_line
from scia.triage.activities import TriageActivities, repo_root
from scia.triage.codec import data_converter, key_from_env
from scia.triage.model import CLINICAL_QUEUE, LLM_QUEUE
from scia.triage.telemetry import plugins, setup_logging, setup_tracing
from scia.triage.workflows import WORKFLOWS

DEPLOYMENT_NAME = "scia-triage"
log = logging.getLogger("scia.triage.worker")


def worker_options(queue: str, environ: Mapping[str, str]) -> dict[str, Any]:
    """Everything but the client and Activities: pure, so it can be tested."""
    if queue not in (CLINICAL_QUEUE, LLM_QUEUE):
        raise ValueError(f"unknown task queue {queue!r}")
    llm = queue == LLM_QUEUE
    slots = int(environ.get("SCIA_LLM_MAX_CONCURRENT", "5")) if llm else 10
    opts: dict[str, Any] = {
        "task_queue": queue,
        "workflows": [] if llm else WORKFLOWS,
        "max_concurrent_activities": slots,
        "graceful_shutdown_timeout": timedelta(seconds=10),
    }
    build_id = environ.get("SCIA_BUILD_ID")
    if build_id:  # rule 14: pin each case to the code it started on
        opts["deployment_config"] = WorkerDeploymentConfig(
            version=WorkerDeploymentVersion(deployment_name=DEPLOYMENT_NAME,
                                            build_id=build_id),
            use_worker_versioning=True,
            default_versioning_behavior=VersioningBehavior.PINNED)
    return opts


async def connect(environ: Mapping[str, str]) -> Client:
    key, key_id = key_from_env(environ)
    return await Client.connect(
        environ.get("SCIA_TEMPORAL_ADDRESS", "localhost:7233"),
        namespace=environ.get("SCIA_TEMPORAL_NAMESPACE", "default"),
        data_converter=data_converter(key, key_id), plugins=plugins(environ))


async def run(queue: str, environ: Mapping[str, str]) -> None:
    opts = worker_options(queue, environ)
    provider = setup_tracing(environ, f"scia-worker-{queue}")
    client = await connect(environ)
    acts = TriageActivities.from_env(environ, repo_root())
    activities = acts.llm() if queue == LLM_QUEUE else acts.clinical()
    pool = ThreadPoolExecutor(opts["max_concurrent_activities"])
    worker = Worker(client, activities=activities, activity_executor=pool, **opts)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    async with worker:
        log.info("worker started", extra={"task_queue": queue,
                                          "slots": opts["max_concurrent_activities"]})
        log.info(startup_line(environ))  # P07 rule 3: say whether fault hooks are on
        log.info("build " + (environ.get("SCIA_BUILD_ID") or "unversioned"))
        await stop.wait()
        log.info("worker stopping", extra={"task_queue": queue})
    if provider is not None:
        provider.shutdown()  # flush the last spans


def main() -> None:
    setup_logging()
    asyncio.run(run(sys.argv[1] if len(sys.argv) > 1 else "", os.environ))


if __name__ == "__main__":
    main()
