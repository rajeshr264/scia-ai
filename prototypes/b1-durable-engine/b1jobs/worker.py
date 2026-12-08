"""One option (b) worker: python -m b1jobs.worker llm|clinical

Each slot thread claims a job, runs the step and finishes it; a sweeper thread fires lease
expiry and the review timers (one pod at a time); the pod reports itself every second."""

import logging
import os
import signal
import sys
import threading
import time

from b1jobs import engine, steps
from scia.sim.faults import startup_line
from scia.store.db import connect
from scia.triage.activities import TriageActivities, repo_root
from scia.triage.telemetry import setup_logging, setup_tracing

log = logging.getLogger("b1.worker")
NON_RETRYABLE = ("SpendCapReached",)


def slot(url: str, queue: str, pod: str, build: str, acts: TriageActivities,
         sealer: engine.Sealer, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            job = engine.claim(url, queue, pod, build)
        except Exception:  # noqa: BLE001 - Postgres down or cut off: try again soon
            stop.wait(1.0)
            continue
        if job is None:
            stop.wait(0.2)
            continue
        try:
            with connect(url) as conn:
                case = conn.fetch_dicts("SELECT * FROM b1_cases WHERE workflow_id = ?",
                                        (job["workflow_id"],))[0]
            beat_s = float(case["settings"]["llm_heartbeat_s"])
            arg = steps.step_input(case, job["step"], job["kind"], sealer)
            result = steps.run_step(
                acts, job, arg,
                lambda j=job, b=beat_s: engine.extend_lease(url, j, pod, b), beat_s)
        except Exception as err:  # noqa: BLE001 - the step failed: retry or give up
            kind = getattr(err, "type", None) or type(err).__name__
            retryable = not getattr(err, "non_retryable", False) and kind not in NON_RETRYABLE
            log.info("step failed", extra={"step": job["step"], "attempt": job["attempt"],
                                           "workflow_id": job["workflow_id"],
                                           "outcome": kind})
            try:
                engine.fail(url, job, pod, kind, retryable, queue, sealer)
            except Exception:  # noqa: BLE001 - the lease will expire and the sweeper retries
                log.warning("could not record a failed step", extra={"step": job["step"]})
            continue
        try:
            if not engine.finish(url, job, pod, result, sealer):
                log.warning("lease lost; result thrown away",
                            extra={"step": job["step"], "workflow_id": job["workflow_id"]})
        except Exception:  # noqa: BLE001 - not recorded: the lease expires, the step reruns
            log.warning("could not record a finished step", extra={"step": job["step"]})


def background(url: str, queue: str, pod: str, build: str, stop: threading.Event) -> None:
    while not stop.wait(1.0):
        try:
            engine.worker_seen(url, pod, queue, build)
            engine.sweep(url)
        except Exception:  # noqa: BLE001 - Postgres down: next second
            log.debug("sweep skipped")


def main() -> None:
    setup_logging()
    queue = sys.argv[1] if len(sys.argv) > 1 else ""
    if queue not in (engine.LLM, engine.CLINICAL):
        raise SystemExit("usage: python -m b1jobs.worker llm|clinical")
    env = os.environ
    url = env["SCIA_DATABASE_URL"]
    pod = env.get("HOSTNAME", "b1-local")
    build = env.get("B1_BUILD", "v1")
    provider = setup_tracing(env, f"b1-worker-{queue}")
    engine.init_tables(url)
    acts = TriageActivities.from_env(env, repo_root())
    sealer = engine.Sealer(env["SCIA_CODEC_KEY"])
    slots = int(env.get("SCIA_LLM_MAX_CONCURRENT", "5")) if queue == engine.LLM else 10
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    threads = [threading.Thread(target=slot, args=(url, queue, pod, build, acts, sealer, stop),
                                daemon=True) for _ in range(slots)]
    threads.append(threading.Thread(target=background, args=(url, queue, pod, build, stop),
                                    daemon=True))
    for t in threads:
        t.start()
    log.info("b1 worker started", extra={"task_queue": queue, "slots": slots})
    log.info(startup_line(env))
    log.info("build " + build)
    while not stop.is_set():
        time.sleep(0.5)
    for t in threads:
        t.join(timeout=10)
    if provider is not None:
        provider.shutdown()


if __name__ == "__main__":
    main()
