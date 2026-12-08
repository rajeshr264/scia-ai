"""Bake-off B4, option (b): the triage steps on the OpenAI Agents SDK with Temporal's GA
integration (temporalio-openai-agents 2.0.0), model calls through LiteLLM (LitellmModel).

Same steps as option (a) up to the inbox: load the case, rule screen, triage, parse, check
the output, write the result, send the first notice. The two model calls are agents; the
plugin runs each as a Temporal Activity. The human wait is not part of B4: it would be
option (a)'s code unchanged."""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from agents import Agent, Runner

    from scia.triage.model import CaseFacts, CheckedResult, CheckInput, EffectInput
    from scia.triage.prompts import PARSE_SYSTEM, TRIAGE_SYSTEM
    from scia.triage.rules import parse_reply, rule_screen

QUEUE = "b4-agents"
MODEL = "anthropic/claude-haiku-5-5"  # LitellmProvider takes the LiteLLM name as is
RETRY = RetryPolicy(initial_interval=timedelta(seconds=1),
                    maximum_interval=timedelta(seconds=30), maximum_attempts=20)


@workflow.defn
class AgentTriageWorkflow:
    @workflow.run
    async def run(self, case_id: str) -> dict:
        wid = workflow.info().workflow_id
        facts = await self._act("load_case", case_id, CaseFacts)
        rule = rule_screen(facts)
        if rule:
            await self._effect("write_result", wid, case_id, "result", "record", "Negative", [])
            return {"case_id": case_id, "route": f"rule:{rule}", "label": "Negative",
                    "model_calls": 0, "input_tokens": 0, "output_tokens": 0}
        text = await self._act("b4_case_text", case_id, str)
        triage = await Runner.run(Agent(name="triage", instructions=TRIAGE_SYSTEM,
                                        model=MODEL), input=text)
        parse = await Runner.run(Agent(name="parse", instructions=PARSE_SYSTEM, model=MODEL),
                                 input=str(triage.final_output))
        label, reasons, quotes, _ = parse_reply(str(parse.final_output))
        checked = await self._act("check_output", CheckInput(case_id, label, reasons, quotes),
                                  CheckedResult)
        await self._effect("write_result", wid, case_id, "result", "record", checked.label,
                           checked.reasons)
        await self._effect("notify", wid, case_id, "new", facts.hospitalist, checked.label,
                           checked.reasons)
        usage = [r.usage for run in (triage, parse) for r in run.raw_responses]
        return {"case_id": case_id, "route": "model", "label": checked.label,
                "model_calls": len(usage),
                "input_tokens": sum(u.input_tokens for u in usage),
                "output_tokens": sum(u.output_tokens for u in usage)}

    async def _act(self, name: str, arg: object, result_type: type) -> object:
        return await workflow.execute_activity(
            name, arg, task_queue=QUEUE, result_type=result_type,
            start_to_close_timeout=timedelta(seconds=30), retry_policy=RETRY)

    async def _effect(self, name: str, wid: str, case_id: str, kind: str, to: str,
                      label: str, reasons: list[str]) -> None:
        await self._act(name, EffectInput(f"{wid}/{name}/{kind}", case_id, wid, kind, to,
                                          label, reasons), bool)
