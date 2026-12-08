# Simulation run m3n

Seed 7, started 2026-12-07T18:45:51.208017Z, finished 2026-12-07T19:06:54.826600Z. Fake model only (real spend $0). Workflow IDs start `sim-m3n-`, so this run started every workflow itself: 146 started, 0 deduplicated by ID reuse.

Command: `uv run scripts/simulate.py --all --seed 7 --run-id m3n`

| # | Scenario | Result | Checks | Time to recover | Extra model calls | Extra cost | Estimated cut-off cost | Max calls at once | Traces (saved JSON, Jaeger) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | llm-worker-dies-mid-call | pass | 7/7 | 12.8 s | 5 | $0.000000 | $0.000055 | 5 | [SCM-055](traces/01-llm-worker-dies-mid-call/SCM-055.json) [0754518e](http://localhost:16686/trace/0754518ebe7fb5d27f214049d3edbc1a)<br>[SCM-096](traces/01-llm-worker-dies-mid-call/SCM-096.json) [0754518e](http://localhost:16686/trace/0754518ebe7fb5d27f214049d3edbc1a)<br>[SCM-101](traces/01-llm-worker-dies-mid-call/SCM-101.json) [0754518e](http://localhost:16686/trace/0754518ebe7fb5d27f214049d3edbc1a)<br>[SCM-131](traces/01-llm-worker-dies-mid-call/SCM-131.json) [0754518e](http://localhost:16686/trace/0754518ebe7fb5d27f214049d3edbc1a) |
| 2 | worker-dies-after-model-reply | pass | 5/5 | 12.7 s | 1 | $0.000011 | $0.000000 | 10 | [SCM-101](traces/02-worker-dies-after-model-reply/SCM-101.json) [fdf4aad2](http://localhost:16686/trace/fdf4aad2f259548072119799975a8668) |
| 3 | clinical-worker-dies-after-write | pass | 6/6 | 55.3 s | 0 | $0.000000 | $0.000000 | 6 | [SCM-012](traces/03-clinical-worker-dies-after-write/SCM-012.json) [b86798f8](http://localhost:16686/trace/b86798f81ae7ad3f6cf3cec218a168b6)<br>[SCM-111](traces/03-clinical-worker-dies-after-write/SCM-111.json) [b86798f8](http://localhost:16686/trace/b86798f81ae7ad3f6cf3cec218a168b6) |
| 4 | temporal-server-down | pass | 4/4 | 6.7 s | 0 | $0.000000 | $0.000000 | 10 | - |
| 5 | postgres-down | pass | 5/5 | 14.7 s | 0 | $0.000000 | $0.000000 | 10 | - |
| 6 | model-rate-limited | pass | 6/6 | 14.2 s | 40 | $0.000000 | $0.000000 | 10 | - |
| 7 | model-outage | pass | 6/6 | 2.2 s | 20 | $0.000000 | $0.000000 | 2 | [SCM-007](traces/07-model-outage/SCM-007.json) [3257ba82](http://localhost:16686/trace/3257ba825b38d0c65b14304c1cd63dab)<br>[SCM-049](traces/07-model-outage/SCM-049.json) [a1da243d](http://localhost:16686/trace/a1da243da28fcf6ba4789e822ba27e2c)<br>[SCM-063](traces/07-model-outage/SCM-063.json) [238edf2b](http://localhost:16686/trace/238edf2bd954f04b21f4dfd745f37373)<br>[SCM-072](traces/07-model-outage/SCM-072.json) [f093cd50](http://localhost:16686/trace/f093cd50ddb0cb1eff513dbb7dd7df10)<br>[SCM-076](traces/07-model-outage/SCM-076.json) [86dfecb3](http://localhost:16686/trace/86dfecb3f35bb4f153ad4b54551e1f27)<br>[SCM-102](traces/07-model-outage/SCM-102.json) [bdad2ad2](http://localhost:16686/trace/bdad2ad21b50665f2175ba4871d58482)<br>[SCM-107](traces/07-model-outage/SCM-107.json) [fe38c3e0](http://localhost:16686/trace/fe38c3e067b1eac86baf381e076c8bcb)<br>[SCM-187](traces/07-model-outage/SCM-187.json) [186bb495](http://localhost:16686/trace/186bb495b365f43fa04b68dc183f73e1)<br>[SCM-192](traces/07-model-outage/SCM-192.json) [37d477a7](http://localhost:16686/trace/37d477a777dab6d58d1db9694c3f5875)<br>[SCM-194](traces/07-model-outage/SCM-194.json) [a3821bf7](http://localhost:16686/trace/a3821bf7b006080bd27dec2559e57901) |
| 8 | bad-model-output | pass | 4/4 | - | 0 | $0.000000 | $0.000000 | 6 | [SCM-030](traces/08-bad-model-output/SCM-030.json) [204f0026](http://localhost:16686/trace/204f0026a84c40bbcdaa33514158e6fe)<br>[SCM-172](traces/08-bad-model-output/SCM-172.json) [204f0026](http://localhost:16686/trace/204f0026a84c40bbcdaa33514158e6fe) |
| 9 | guard-rejects | pass | 5/5 | - | 0 | $0.000000 | $0.000000 | 6 | [SCM-183](traces/09-guard-rejects/SCM-183.json) [c2e585c6](http://localhost:16686/trace/c2e585c68488eb6f1a8fb41933a9efe7)<br>[SCM-185](traces/09-guard-rejects/SCM-185.json) [c2e585c6](http://localhost:16686/trace/c2e585c68488eb6f1a8fb41933a9efe7) |
| 10 | no-reviewer | pass | 4/4 | - | 0 | $0.000000 | $0.000000 | 5 | - |
| 11 | deploy-mid-wait | pass | 4/4 | - | 0 | $0.000000 | $0.000000 | 5 | - |
| 12 | burst-20 | pass | 5/5 | 10.7 s | 0 | $0.000000 | $0.000000 | 10 | - |
| 13 | network-partition-worker | pass | 5/5 | 2.4 s | 5 | $0.000055 | $0.000000 | 6 | [SCM-148](traces/13-network-partition-worker/SCM-148.json) [8659d6a8](http://localhost:16686/trace/8659d6a863b8d1a2c2e0d97d6d197d80) |

Extra cost: model calls paid more than once (retries after a reply). Estimated: attempts a crash cut off, which leave no router row; priced at what the same step cost, and never added to the run total.

## 1. llm-worker-dies-mid-call

SIGKILL one scia-llm container while a model call is open.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `killed_once`: SIGKILL sent 1x: ['scia-llm-6db767cddc-jn6fz (mid_call, case SCM-131)']; missed: []
- pass `at_most_one_extra_attempt`: cut off mid-call: 4 (['SCM-055:llm_triage', 'SCM-096:llm_triage', 'SCM-101:llm_triage', 'SCM-131:llm_triage']); highest attempt any step needed: 2; over 2: none
- pass `span_shows_attempt_2`: SCM-131: 1 'scia.llm_triage' span(s) with scia.attempt=2 in trace ['0754518ebe7fb5d27f214049d3edbc1a']
- pass `cut_off_cost_estimated`: unlogged attempts 5, estimated cost $0.000055 (labeled estimated, outside the run total)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 2. worker-dies-after-model-reply

SIGKILL a scia-llm container after the model replied and the call was logged.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `killed_once`: SIGKILL sent 1x: ['scia-llm-6db767cddc-jn6fz (after_reply, case SCM-101)']; missed: []
- pass `repeated_paid_call_in_cost_report`: SCM-101 llm_parse: 2 paid rows (['1', '2']); extra cost in report $0.000011
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 3. clinical-worker-dies-after-write

SIGKILL scia-clinical after a record write commits, then again after a reminder notice commits.

- pass `all_closed`: 6 of 6 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 2; wrong: none
- pass `killed_twice`: SIGKILL sent 2x: ['scia-clinical-757c5cb7bb-w6qx9 (after_write, case SCM-012)', 'scia-clinical-757c5cb7bb-w6qx9 (after_notify, case SCM-111)']; missed: []
- pass `exactly_one_record_and_one_notify`: (record rows, notice rows by kind) for the two killed cases: {'SCM-012': (1, {'escalation': 1, 'new': 1, 'reminder': 1}), 'SCM-111': (1, {'escalation': 1, 'new': 1, 'reminder': 1})}
- pass `retried_writes_found_their_rows`: SCM-012 record row tries=[2]; SCM-111 reminder row tries=[2] (2 = the retry met its own committed row and wrote nothing)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 4. temporal-server-down

Stop Temporal for 120 s with 20 cases waiting on their timers.

- pass `all_closed`: 20 of 20 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `every_timer_fired_after_restart`: 14 unanswered cases: reminder, escalation and deadline all fired after Temporal came back at 2026-12-07T18:51:15.942193Z; missing: none
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 5. postgres-down

Stop Postgres while every case is about to write; ask the web chat during the outage.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `writes_retried`: write_result attempts per case (Temporal history): {'SCM-073': 6, 'SCM-060': 6, 'SCM-007': 6, 'SCM-122': 6, 'SCM-101': 6, 'SCM-186': 6, 'SCM-023': 5, 'SCM-157': 6, 'SCM-047': 5, 'SCM-117': 5}
- pass `web_chat_fails_closed`: during the outage: HTTP 503, answer given: False, 'SCIA could not reach its records, so nothing was looked up. Please try again.'; after: HTTP 200, decisions []
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 6. model-rate-limited

The fake model answers 429 to the first two tries of every triage call.

- pass `all_closed`: 20 of 20 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `backoff_between_attempts`: gap before attempt 2: min 1.0 s; before attempt 3: min 2.0 s (policy 1 s, then 2 s); history shows last_failure RateLimitError on 20 started attempts
- pass `cap_holds`: most model calls open at once: 10 (cap 10: 2 pods x 5 slots)
- pass `all_labels_from_model`: cases whose model step gave up: none (backlog drained)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 7. model-outage

Every model call fails for 300 s; cases started then go to a person; later ones recover.

- pass `all_closed`: 12 of 12 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `outage_cases_model_unavailable`: 10 of 10 sent to a person as model_unavailable, label Maybe
- pass `retried_with_backoff`: each outage case tried 3 times; gap before attempt 2 min 1.0 s, before attempt 3 min 2.0 s (policy 1 s, then 2 s); router error rows {'ServiceUnavailableError': 30}
- pass `recovered_after_outage`: cases started after the outage ended: {'SCM-196': None, 'SCM-183': None} (None = model answered)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 8. bad-model-output

The parse step's reply is not JSON for two seeded cases.

- pass `all_closed`: 6 of 6 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `bad_output_cases_maybe`: (label, parse_ok) for the bad-output cases: {'SCM-030': ('Maybe', False), 'SCM-172': ('Maybe', False)}
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 9. guard-rejects

The triage reply quotes the insurance member ID, a field the hospitalist may not see.

- pass `all_closed`: 6 of 6 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `guard_blocked_cases_to_review`: (stop reason, label, sent to a person) per case: {'SCM-183': ('guard_blocked', 'Maybe', 1), 'SCM-185': ('guard_blocked', 'Maybe', 1)}
- pass `blocked_text_not_in_logs_or_traces`: searched 10302 bytes of worker logs and 303034 bytes of saved traces for 2 blocked values: found 0
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 10. no-reviewer

No hospitalist answers. Reminder, escalation to the lead, then not_reviewed.

- pass `all_closed`: 5 of 5 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `reminder_escalation_deadline_times`: SCM-157: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.1 s; SCM-146: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.1 s; SCM-074: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.1 s; SCM-136: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.1 s; SCM-171: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.1 s
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 11. deploy-mid-wait

Deploy a new build of the workflow code while cases wait; then start new cases.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `old_cases_on_old_build_new_on_new`: started before the deploy, builds that ran them: {'SCM-014': ['v1'], 'SCM-064': ['v1'], 'SCM-125': ['v1'], 'SCM-012': ['v1'], 'SCM-165': ['v1']}; started after: {'SCM-083': ['m3n-v2'], 'SCM-135': ['m3n-v2'], 'SCM-071': ['m3n-v2'], 'SCM-162': ['m3n-v2'], 'SCM-187': ['m3n-v2']}
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 12. burst-20

20 cases at once, then one more. The cap holds; the alert is silent at 20, fires at 21.

- pass `all_closed`: 21 of 21 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `cap_holds`: most model calls open at once: 10 (cap 10: 2 pods x 5 slots)
- pass `alert_silent_at_20_fires_at_21`: (open workflows, alert fired) after each release: [(20, False), (21, True)]
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 13. network-partition-worker

Cut one scia-llm pod's network to Temporal with a NetworkPolicy, then heal it.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `partitioned_pod_stalled_then_recovered`: scia-llm-6db767cddc-8gcvx cut at 2026-12-07T19:04:38.721762Z: SCM-148 llm_triage went to attempt 2 on the other pod after 1 heartbeat timeout(s); healed at 2026-12-07T19:05:42.737046Z; Temporal saw the pod poll again at 2026-12-07T19:05:45.089078Z; calls it finished after healing: 4
- pass `extra_attempts_lost_to_cut_pod`: attempts the cut pod swallowed while cut: 1 (['SCM-117:llm_parse:1']); other retries: none; non-model steps retried: none
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

