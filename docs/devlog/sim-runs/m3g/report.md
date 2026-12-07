# Simulation run m3g

Seed 7, started 2026-12-07T15:57:58.631132Z, finished 2026-12-07T16:00:02.598421Z. Fake model only (real spend $0). Workflow IDs start `sim-m3g-`, so this run started every workflow itself: 20 started, 0 deduplicated by ID reuse.

Command: `uv run scripts/simulate.py --all --seed 7 --run-id m3g --leave-drill-env`

| # | Scenario | Result | Checks | Time to recover | Extra model calls | Extra cost | Estimated cut-off cost | Max calls at once | Traces (saved JSON, Jaeger) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | llm-worker-dies-mid-call | pass | 7/7 | 12.9 s | 3 | $0.000000 | $0.000033 | 5 | [SCM-087](traces/01-llm-worker-dies-mid-call/SCM-087.json) [090931fc](http://localhost:16686/trace/090931fc72ce25580525d273431e4cc6)<br>[SCM-131](traces/01-llm-worker-dies-mid-call/SCM-131.json) [090931fc](http://localhost:16686/trace/090931fc72ce25580525d273431e4cc6)<br>[SCM-169](traces/01-llm-worker-dies-mid-call/SCM-169.json) [090931fc](http://localhost:16686/trace/090931fc72ce25580525d273431e4cc6) |
| 2 | worker-dies-after-model-reply | pass | 5/5 | 13.0 s | 1 | $0.000011 | $0.000000 | 10 | [SCM-101](traces/02-worker-dies-after-model-reply/SCM-101.json) [6cd9d3d4](http://localhost:16686/trace/6cd9d3d4fc3c8924eb27b32746ff8e5a) |

Extra cost: model calls paid more than once (retries after a reply). Estimated: attempts a crash cut off, which leave no router row; priced at what the same step cost, and never added to the run total.

## 1. llm-worker-dies-mid-call

SIGKILL one scia-llm container while a model call is open.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `killed_once`: SIGKILL sent 1x: ['scia-llm-6db767cddc-zbx6j (mid_call, case SCM-131)']; missed: []
- pass `at_most_one_extra_attempt`: cut off mid-call: 3 (['SCM-087:llm_triage', 'SCM-131:llm_triage', 'SCM-169:llm_triage']); highest attempt any step needed: 2; over 2: none
- pass `span_shows_attempt_2`: SCM-131: 1 'scia.llm_triage' span(s) with scia.attempt=2 in trace ['090931fc72ce25580525d273431e4cc6']
- pass `cut_off_cost_estimated`: unlogged attempts 3, estimated cost $0.000033 (labeled estimated, outside the run total)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 2. worker-dies-after-model-reply

SIGKILL a scia-llm container after the model replied and the call was logged.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `killed_once`: SIGKILL sent 1x: ['scia-llm-6db767cddc-jjgx6 (after_reply, case SCM-101)']; missed: []
- pass `repeated_paid_call_in_cost_report`: SCM-101 llm_parse: 2 paid rows (['1', '2']); extra cost in report $0.000011
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

