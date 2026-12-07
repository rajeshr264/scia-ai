# Simulation run m3k

Seed 7, started 2026-12-07T17:29:08.197362Z, finished 2026-12-07T17:50:02.902088Z. Fake model only (real spend $0). Workflow IDs start `sim-m3k-`, so this run started every workflow itself: 146 started, 0 deduplicated by ID reuse.

Command: `uv run scripts/simulate.py --all --seed 7 --run-id m3k --leave-drill-env`

| # | Scenario | Result | Checks | Time to recover | Extra model calls | Extra cost | Estimated cut-off cost | Max calls at once | Traces (saved JSON, Jaeger) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | llm-worker-dies-mid-call | pass | 7/7 | 12.9 s | 5 | $0.000000 | $0.000055 | 5 | [SCM-087](traces/01-llm-worker-dies-mid-call/SCM-087.json) [133daeb7](http://localhost:16686/trace/133daeb7e94396d946cca0f2a6479bba)<br>[SCM-096](traces/01-llm-worker-dies-mid-call/SCM-096.json) [133daeb7](http://localhost:16686/trace/133daeb7e94396d946cca0f2a6479bba)<br>[SCM-101](traces/01-llm-worker-dies-mid-call/SCM-101.json) [133daeb7](http://localhost:16686/trace/133daeb7e94396d946cca0f2a6479bba)<br>[SCM-131](traces/01-llm-worker-dies-mid-call/SCM-131.json) [133daeb7](http://localhost:16686/trace/133daeb7e94396d946cca0f2a6479bba)<br>[SCM-189](traces/01-llm-worker-dies-mid-call/SCM-189.json) [133daeb7](http://localhost:16686/trace/133daeb7e94396d946cca0f2a6479bba) |
| 2 | worker-dies-after-model-reply | pass | 5/5 | 12.9 s | 1 | $0.000011 | $0.000000 | 10 | [SCM-101](traces/02-worker-dies-after-model-reply/SCM-101.json) [d7f2cc93](http://localhost:16686/trace/d7f2cc9327b17611898fb41eacb06e38) |
| 3 | clinical-worker-dies-after-write | pass | 6/6 | 55.4 s | 0 | $0.000000 | $0.000000 | 6 | [SCM-012](traces/03-clinical-worker-dies-after-write/SCM-012.json) [f9e8b034](http://localhost:16686/trace/f9e8b03468ab55f361ebddbd8fe67099)<br>[SCM-111](traces/03-clinical-worker-dies-after-write/SCM-111.json) [f9e8b034](http://localhost:16686/trace/f9e8b03468ab55f361ebddbd8fe67099) |
| 4 | temporal-server-down | pass | 4/4 | 6.7 s | 0 | $0.000000 | $0.000000 | 10 | - |
| 5 | postgres-down | pass | 5/5 | 14.7 s | 0 | $0.000000 | $0.000000 | 10 | - |
| 6 | model-rate-limited | pass | 6/6 | 14.3 s | 40 | $0.000000 | $0.000000 | 10 | - |
| 7 | model-outage | pass | 6/6 | 2.2 s | 20 | $0.000000 | $0.000000 | 2 | [SCM-007](traces/07-model-outage/SCM-007.json) [14895331](http://localhost:16686/trace/1489533136b2e97205ae403c65d13ed2)<br>[SCM-049](traces/07-model-outage/SCM-049.json) [9da9b2df](http://localhost:16686/trace/9da9b2df5de9c982bb0386e6e55785d7)<br>[SCM-063](traces/07-model-outage/SCM-063.json) [13f08802](http://localhost:16686/trace/13f0880292c7c6a98b103d83aeecc18d)<br>[SCM-072](traces/07-model-outage/SCM-072.json) [a39fd905](http://localhost:16686/trace/a39fd9054abd80f4c7a3ac408ae61b5f)<br>[SCM-076](traces/07-model-outage/SCM-076.json) [3796f105](http://localhost:16686/trace/3796f10578fbe2c07ab92376c9272824)<br>[SCM-102](traces/07-model-outage/SCM-102.json) [9f9ef879](http://localhost:16686/trace/9f9ef879f18f81131c71a1e582e5294f)<br>[SCM-107](traces/07-model-outage/SCM-107.json) [4ecaee89](http://localhost:16686/trace/4ecaee8933b6c075593bf564d6e27f30)<br>[SCM-187](traces/07-model-outage/SCM-187.json) [d479a151](http://localhost:16686/trace/d479a1512df373722beaab033288b911)<br>[SCM-192](traces/07-model-outage/SCM-192.json) [6ba24fb3](http://localhost:16686/trace/6ba24fb329206283b01f1e335fa7b4a3)<br>[SCM-194](traces/07-model-outage/SCM-194.json) [3955200b](http://localhost:16686/trace/3955200bdda3dbc3cd09fbe70b6ac7cc) |
| 8 | bad-model-output | pass | 4/4 | - | 0 | $0.000000 | $0.000000 | 6 | [SCM-030](traces/08-bad-model-output/SCM-030.json) [7c9a652b](http://localhost:16686/trace/7c9a652b74d09e3c9d2d505900198ee7)<br>[SCM-172](traces/08-bad-model-output/SCM-172.json) [7c9a652b](http://localhost:16686/trace/7c9a652b74d09e3c9d2d505900198ee7) |
| 9 | guard-rejects | pass | 5/5 | - | 0 | $0.000000 | $0.000000 | 6 | [SCM-183](traces/09-guard-rejects/SCM-183.json) [b8031d71](http://localhost:16686/trace/b8031d71df556f43d12d5db4800091e9)<br>[SCM-185](traces/09-guard-rejects/SCM-185.json) [b8031d71](http://localhost:16686/trace/b8031d71df556f43d12d5db4800091e9) |
| 10 | no-reviewer | pass | 4/4 | - | 0 | $0.000000 | $0.000000 | 5 | - |
| 11 | deploy-mid-wait | pass | 4/4 | - | 0 | $0.000000 | $0.000000 | 5 | - |
| 12 | burst-20 | pass | 5/5 | 11.2 s | 0 | $0.000000 | $0.000000 | 10 | - |
| 13 | network-partition-worker | pass | 5/5 | 5.5 s | 5 | $0.000055 | $0.000000 | 6 | [SCM-148](traces/13-network-partition-worker/SCM-148.json) [ec89f2c1](http://localhost:16686/trace/ec89f2c1a78e21defba7c6dd6b60ee0b) |

Extra cost: model calls paid more than once (retries after a reply). Estimated: attempts a crash cut off, which leave no router row; priced at what the same step cost, and never added to the run total.

## 1. llm-worker-dies-mid-call

SIGKILL one scia-llm container while a model call is open.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `killed_once`: SIGKILL sent 1x: ['scia-llm-6db767cddc-tvqb8 (mid_call, case SCM-131)']; missed: []
- pass `at_most_one_extra_attempt`: cut off mid-call: 5 (['SCM-087:llm_triage', 'SCM-096:llm_triage', 'SCM-101:llm_triage', 'SCM-131:llm_triage', 'SCM-189:llm_triage']); highest attempt any step needed: 2; over 2: none
- pass `span_shows_attempt_2`: SCM-131: 1 'scia.llm_triage' span(s) with scia.attempt=2 in trace ['133daeb7e94396d946cca0f2a6479bba']
- pass `cut_off_cost_estimated`: unlogged attempts 5, estimated cost $0.000055 (labeled estimated, outside the run total)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 2. worker-dies-after-model-reply

SIGKILL a scia-llm container after the model replied and the call was logged.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `killed_once`: SIGKILL sent 1x: ['scia-llm-6db767cddc-bv9bf (after_reply, case SCM-101)']; missed: []
- pass `repeated_paid_call_in_cost_report`: SCM-101 llm_parse: 2 paid rows (['1', '2']); extra cost in report $0.000011
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 3. clinical-worker-dies-after-write

SIGKILL scia-clinical after a record write commits, then again after a reminder notice commits.

- pass `all_closed`: 6 of 6 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 2; wrong: none
- pass `killed_twice`: SIGKILL sent 2x: ['scia-clinical-757c5cb7bb-hz445 (after_write, case SCM-012)', 'scia-clinical-757c5cb7bb-hz445 (after_notify, case SCM-111)']; missed: []
- pass `exactly_one_record_and_one_notify`: (record rows, notice rows by kind) for the two killed cases: {'SCM-012': (1, {'escalation': 1, 'new': 1, 'reminder': 1}), 'SCM-111': (1, {'escalation': 1, 'new': 1, 'reminder': 1})}
- pass `retried_writes_found_their_rows`: SCM-012 record row tries=[2]; SCM-111 reminder row tries=[2] (2 = the retry met its own committed row and wrote nothing)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 4. temporal-server-down

Stop Temporal for 120 s with 20 cases waiting on their timers.

- pass `all_closed`: 20 of 20 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `every_timer_fired_after_restart`: 14 unanswered cases: reminder, escalation and deadline all fired after Temporal came back at 2026-12-07T17:34:24.970443Z; missing: none
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 5. postgres-down

Stop Postgres while every case is about to write; ask the web chat during the outage.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `writes_retried`: write_result attempts per case (Temporal history): {'SCM-073': 6, 'SCM-060': 6, 'SCM-007': 6, 'SCM-122': 6, 'SCM-101': 6, 'SCM-186': 6, 'SCM-023': 6, 'SCM-157': 5, 'SCM-047': 6, 'SCM-117': 5}
- pass `web_chat_fails_closed`: during the outage: HTTP 503, answer given: False, 'SCIA could not reach its records, so nothing was looked up. Please try again.'; after: HTTP 200, decisions []
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 6. model-rate-limited

The fake model answers 429 to the first two tries of every triage call.

- pass `all_closed`: 20 of 20 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `backoff_between_attempts`: gap before attempt 2: min 1.0 s; before attempt 3: min 2.0 s (policy 1 s, then 2 s); history shows last_failure RateLimitError on 20 started attempts
- pass `cap_holds`: most model calls open at once: 10 (cap 10: 2 pods x 5 slots)
- pass `all_labels_from_model`: cases whose model step gave up: none (backlog drained)
- pass `host_stayed_awake`: wall clock ran -0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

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
- pass `blocked_text_not_in_logs_or_traces`: searched 10302 bytes of worker logs and 306746 bytes of saved traces for 2 blocked values: found 0
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 10. no-reviewer

No hospitalist answers. Reminder, escalation to the lead, then not_reviewed.

- pass `all_closed`: 5 of 5 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `reminder_escalation_deadline_times`: SCM-157: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.0 s; SCM-146: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.1 s; SCM-074: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.1 s; SCM-136: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.1 s; SCM-171: reminder 20.1 s, escalation to lead-hosp-1 40.1 s, not_reviewed 60.0 s
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 11. deploy-mid-wait

Deploy a new build of the workflow code while cases wait; then start new cases.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `old_cases_on_old_build_new_on_new`: started before the deploy, builds that ran them: {'SCM-014': ['v1'], 'SCM-064': ['v1'], 'SCM-125': ['v1'], 'SCM-012': ['v1'], 'SCM-165': ['v1']}; started after: {'SCM-083': ['m3k-v2'], 'SCM-135': ['m3k-v2'], 'SCM-071': ['m3k-v2'], 'SCM-162': ['m3k-v2'], 'SCM-187': ['m3k-v2']}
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
- pass `partitioned_pod_stalled_then_recovered`: scia-llm-6db767cddc-bv9bf cut at 2026-12-07T17:47:50.459541Z: SCM-148 llm_triage went to attempt 2 on the other pod after 1 heartbeat timeout(s); healed at 2026-12-07T17:48:54.655320Z; Temporal saw the pod poll again at 2026-12-07T17:49:00.111530Z; calls it finished after healing: 4
- pass `extra_attempts_lost_to_cut_pod`: attempts the cut pod swallowed while cut: 2 (['SCM-086:llm_parse:1', 'SCM-046:llm_parse:1']); other retries: none; non-model steps retried: none
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

