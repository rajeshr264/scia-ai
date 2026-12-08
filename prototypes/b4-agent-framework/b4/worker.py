"""The option (b) worker: python -m b4.worker   (one process; the run script kills it)

- Model calls: the plugin's model Activity, with LitellmModel through LitellmProvider.
- Fake model (SCIA_FAKE_MODEL=on): litellm.acompletion gets SCIA's keyword fake as a mock
  reply, after SCIA_FAKE_MODEL_DELAY_S seconds, so a kill can land mid-call.
- Cost per call: the framework keeps tokens, not cost, and never calls SCIA's router. A
  LiteLLM callback writes one row per call to SCIA's router log (calls table), keyed by the
  Activity's workflow ID and attempt, so the cost report can read it. Without that callback
  no cost per call is recorded anywhere SCIA reads.
- Clinical steps: SCIA's own Activities, shared with option (a)."""

import asyncio
import json
import os
import signal
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import litellm
from agents.extensions.models.litellm_provider import LitellmProvider
from litellm.integrations.custom_logger import CustomLogger
from temporalio import activity
from temporalio.client import Client
from temporalio.common import RetryPolicy
from temporalio.openai_agents import ModelActivityParameters, OpenAIAgentsPlugin
from temporalio.worker import Worker

from b4.workflow import QUEUE, AgentTriageWorkflow
from scia.router.router import init_router_db
from scia.store.db import connect
from scia.triage.activities import TriageActivities, repo_root
from scia.triage.codec import data_converter, key_from_env
from scia.triage.fake import fake_triage_text
from scia.triage.prompts import TRIAGE_SYSTEM

LLM_RETRY = RetryPolicy(initial_interval=timedelta(seconds=1), backoff_coefficient=2.0,
                        maximum_attempts=3)  # option (a)'s model retry policy


def fake_reply(messages: list[dict]) -> str:
    system = str(messages[0].get("content", ""))
    user = str(messages[-1].get("content", ""))
    if system.startswith(TRIAGE_SYSTEM[:40]):
        return fake_triage_text(user.split("\nMedications:")[0].removeprefix("Pre-op note: "))
    lines = dict(x.split(": ", 1) for x in user.splitlines() if ": " in x)
    return json.dumps({"label": lines.get("Label", "Maybe"),
                       "reasons": [r for r in lines.get("Reasons", "").split() if r != "none"],
                       "quotes": [q.strip() for q in lines.get("Quotes", "").split(" | ")
                                  if q.strip()]})


def install_fake() -> None:
    real = litellm.acompletion
    delay = float(os.environ.get("SCIA_FAKE_MODEL_DELAY_S", "0"))

    async def acompletion(**kwargs):
        await asyncio.sleep(delay)
        return await real(**kwargs, mock_response=fake_reply(kwargs["messages"]))
    litellm.acompletion = acompletion


class CallLog(CustomLogger):
    """One router-log row per model call that returned, with LiteLLM's own cost."""

    def __init__(self, target: str) -> None:
        self.target = target

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        try:
            info = activity.info()
            rid = f"{info.workflow_id}/{info.activity_type}-{info.activity_id}/{info.attempt}"
        except RuntimeError:
            rid = "unknown/no-activity-context/0"
        usage = response_obj.usage
        with connect(self.target) as conn:
            conn.execute(
                "INSERT INTO calls (time, request_id, model_alias, model, input_tokens,"
                " output_tokens, seconds, cost_usd, status, error_type) VALUES"
                " (?, ?, ?, ?, ?, ?, ?, ?, 'ok', NULL)",
                (datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), rid, "haiku",
                 kwargs.get("model", ""), usage.prompt_tokens, usage.completion_tokens,
                 (end_time - start_time).total_seconds(),
                 float(kwargs.get("response_cost") or 0.0)))
            conn.commit()


@activity.defn(name="b4_case_text")
def case_text(case_id: str) -> str:
    case = ACTS.cases[case_id]
    meds = ", ".join(case["medications"]) or "none"
    return f"Pre-op note: {case['pre_op_note']}\nMedications: {meds}"


async def connect_with(plugin: OpenAIAgentsPlugin) -> Client:
    """SCIA's codec stays: the plugin swaps only the payload converter."""
    key, key_id = key_from_env(os.environ)
    return await Client.connect(os.environ.get("SCIA_TEMPORAL_ADDRESS", "localhost:7233"),
                                data_converter=data_converter(key, key_id), plugins=[plugin])


def plugin() -> OpenAIAgentsPlugin:
    return OpenAIAgentsPlugin(
        model_provider=LitellmProvider(),
        model_params=ModelActivityParameters(start_to_close_timeout=timedelta(seconds=60),
                                             heartbeat_timeout=timedelta(seconds=10),
                                             retry_policy=LLM_RETRY))


ACTS = TriageActivities.from_env(os.environ, repo_root())


async def main() -> None:
    url = os.environ["SCIA_DATABASE_URL"]
    init_router_db(url)
    if os.environ.get("SCIA_FAKE_MODEL") == "on":
        install_fake()
    litellm.callbacks = [CallLog(url)]
    client = await connect_with(plugin())
    worker = Worker(client, task_queue=QUEUE, workflows=[AgentTriageWorkflow],
                    activities=[case_text, ACTS.load_case, ACTS.check_output,
                                ACTS.write_result, ACTS.notify],
                    activity_executor=ThreadPoolExecutor(10))
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    async with worker:
        print("b4 worker started", flush=True)
        await stop.wait()


if __name__ == "__main__":
    asyncio.run(main())
