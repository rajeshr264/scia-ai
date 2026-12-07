# Spec: SCM triage workflow on Temporal (P04)

- **Status:** Draft, written by Claude under the [durable workflows plan](../plans/durable-workflows.md) (P04), which says to build without waiting. The Developer reviews it in the phase PR.
- **Serves:** [PRD](../PRD.md) R20 and R22; [ADR-009](../adr/009-temporal.md), [ADR-017](../adr/017-idempotency-and-payload-codec.md), [ADR-020](../adr/020-rules-before-models.md) (provisional default: rule screen first).
- **Data:** the 200 synthetic cases in `data/eval/scm_cases.jsonl` ([labels spec](scm-eval-labels.md)). Never relabeled by a model.

## Files

| File | What it holds |
|---|---|
| `scia/triage/model.py` | Dataclasses passed between workflows and Activities; queue names; labels |
| `scia/triage/rules.py` | `rule_screen(facts) -> str \| None`: R1 to R4, fixed code |
| `scia/triage/prompts.py` | The rubric prompt (triage) and the JSON prompt (parse) |
| `scia/triage/fake.py` | Fake model replies for triage and parse (LiteLLM mock, no spend) |
| `scia/triage/store.py` | `init_triage_store`, `write_effect`, `record_close`, `counts` on SQLite or Postgres |
| `scia/triage/activities.py` | `TriageActivities`: `load_case`, `llm_triage`, `llm_parse`, `check_output`, `write_result`, `notify`, `record_close` |
| `scia/triage/workflows.py` | `NightlyTriageWorkflow`, `CaseTriageWorkflow` (Update `review`, Query `status`) |
| `scia/triage/codec.py` | `EncryptionCodec` (AES-256-GCM), `data_converter(key, key_id)`, `key_from_env` |
| `scia/triage/worker.py` | `python -m scia.triage.worker scia-clinical\|scia-llm` |
| `scripts/triage_run.py` | Start a nightly run, review cases as a stand-in clinician, print counts |
| `scripts/decode_history.py` | Decrypt a saved history locally, for debugging |
| `k8s/workers.yaml` | Deployments `scia-clinical` (1) and `scia-llm` (2) |

## Rules

1. **Nightly.** `NightlyTriageWorkflow(run_date, case_ids)` starts one `CaseTriageWorkflow` child per case with workflow ID `triage-<case_id>` and ID reuse policy *reject duplicate*. A child that already exists, running or closed, is counted as `already_started` and not run again. The nightly waits for every child and returns the counts.
2. **Rule screen first** (ADR-020, provisional). `load_case` returns only the structured fields. A case that matches R1 to R4 ends as Negative with route `rule:<id>`: no model call, no notify, no review; its result is still written.
3. **Model steps** run on the `scia-llm` queue, one Activity each: `llm_triage` (the rubric; returns text with label, reasons and quotes) then `llm_parse` (a second call that returns JSON). The model sees only `pre_op_note` and `medications`, read by case ID inside the Activity. Each returns model, tokens, cost and attempt number.
4. **Parse failure gives Maybe.** Bad JSON, a label outside Affirmative, Maybe, Negative, or a model step that fails after its retries: the label is Maybe, the case still goes to review, and the failed step and attempt count are recorded.
5. **Retries belong to Temporal** (D6): model Activities retry at most 3 times; LiteLLM is not asked to retry.
6. **Output check** (code, on `scia-clinical`): the result may hold only case ID, label, reasons and quotes. A quote that is not found word for word in the note or medications is dropped and counted. Reasons must be rubric IDs (A1 to A10, M11 to M14).
7. **Side effects once.** `write_result` and `notify` take the key `<workflow ID>/<step>`. A second call with the same key writes nothing new and adds 1 to `tries` on the existing row.
8. **Review.** The assigned hospitalist, or the lead hospitalist, sends Update `review(reviewer, decision, label, reason)`. `override` needs a label and a reason. A second review, an unknown reviewer, or a review before the case is ready is rejected by the validator, so it never enters history.
9. **Timers** from the workflow's start: no review by `reminder_after_s`: a reminder to the hospitalist. By `escalate_after_s`: escalation level 1 and a notice to the lead. By `deadline_after_s` (surgery time): status `not_reviewed`.
10. **Close.** `record_close` writes one row per workflow: route, model label, final label, review status, reviewer, escalation level, model calls, tokens, cost, seconds to review, failed step and attempts.
11. **Search attributes** (when the setting is on): `CaseId`, `Department`, `TriageLabel`, `ReviewStatus`, `EscalationLevel`. None of them is patient text.
12. **Payload codec.** Workers and the starter use `data_converter(key, key_id)`: every payload, and every failure message, is AES-256-GCM encrypted before it leaves the process. The key comes from `SCIA_CODEC_KEY` (base64, 32 bytes) and is never in git. Missing or wrong length: the worker refuses to start.
13. **Workers.** `scia-clinical` runs both workflows and the clinical Activities. `scia-llm` runs the model Activities, at most `SCIA_LLM_MAX_CONCURRENT` (default 5) at once per pod; two pods give 10, under the cap of 20 (D4). SIGTERM stops a worker gracefully.
14. **Worker versioning.** With `SCIA_BUILD_ID` set, workers join the worker deployment `scia-triage` with that build ID, and case workflows are pinned to the version they started on. Unset: no versioning (tests, laptop runs).
15. **Fake model.** `SCIA_FAKE_MODEL=on`: the triage fake answers from a small keyword table and the parse fake turns that text into JSON. Both use LiteLLM mock replies. Their accuracy is never reported.

## Out of scope

- The inbox panel in the web page (plan P04 task 3): next, after the gate.
- Cost limit, spend file and cost report (P05). Spans (P06).
- Accuracy of a real model on the cases (bake-off B2).

## Check

`uv run python scripts/triage_run.py --cases 20 --review-half` against laptop k3s with the fake model. All 20 workflows close. With an `scia-llm` pod deleted mid-run, the counts show every case closed once, one result row and one first notice per non-rule case, and `tries` above 1 only where a retry happened. `temporal workflow show` on any case finds no note text.
