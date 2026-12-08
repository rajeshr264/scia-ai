# Simulation run b1a

Seed 7, started 2026-12-08T16:13:10.533657Z, finished 2026-12-08T16:31:54.927159Z. Fake model only (real spend $0). Workflow IDs start `sim-b1a-`, so this run started every workflow itself: 126 started, 0 deduplicated by ID reuse.

Command: `uv run prototypes/b1-durable-engine/simulate_b1.py --all --seed 7 --run-id b1a`

| # | Scenario | Result | Checks | Time to recover | Extra model calls | Extra cost | Estimated cut-off cost | Max calls at once | Traces (saved JSON, Jaeger) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | llm-worker-dies-mid-call | pass | 7/7 | 12.9 s | 5 | $0.000000 | $0.000055 | 5 | [SCM-044](traces/01-llm-worker-dies-mid-call/SCM-044.json) [076fadff](http://localhost:16686/trace/076fadff238eb63fa2fc9267ec7a701a), [ceddbcd9](http://localhost:16686/trace/ceddbcd92f6478da3a9ac64c6472dc3f)<br>[SCM-087](traces/01-llm-worker-dies-mid-call/SCM-087.json) [2d660349](http://localhost:16686/trace/2d66034924edd84aff5d818a1fe4aaaa), [ad9a7f3d](http://localhost:16686/trace/ad9a7f3dc5b6832d09080ac464a10244)<br>[SCM-096](traces/01-llm-worker-dies-mid-call/SCM-096.json) [4fbe4d45](http://localhost:16686/trace/4fbe4d453d45d6ceeba3bae58daabdb4), [fc893034](http://localhost:16686/trace/fc893034e8a0e77e2b1dc91682e7c1aa)<br>[SCM-101](traces/01-llm-worker-dies-mid-call/SCM-101.json) [9c7553ea](http://localhost:16686/trace/9c7553eac93ba6e5b38cde5aabd8750a), [cb4ba9b3](http://localhost:16686/trace/cb4ba9b3a4e283c749fa0744d9375df9)<br>[SCM-131](traces/01-llm-worker-dies-mid-call/SCM-131.json) [1695d8ae](http://localhost:16686/trace/1695d8ae1223a34b26d5b277205644d4), [8b01fcb1](http://localhost:16686/trace/8b01fcb1cc51413a2d1744f3b1de9ef1) |
| 2 | worker-dies-after-model-reply | pass | 5/5 | 12.8 s | 1 | $0.000011 | $0.000000 | 10 | [SCM-101](traces/02-worker-dies-after-model-reply/SCM-101.json) [1a0499e6](http://localhost:16686/trace/1a0499e67fe9aa1dde694c6b4599adda), [eeb4f398](http://localhost:16686/trace/eeb4f3987e65f07b06f40a8712ec4c15) |
| 3 | clinical-worker-dies-after-write | pass | 6/6 | 54.9 s | 0 | $0.000000 | $0.000000 | 6 | [SCM-012](traces/03-clinical-worker-dies-after-write/SCM-012.json) [b1fce5a0](http://localhost:16686/trace/b1fce5a048fcb1d891075787609117f7), [f7a1bc2a](http://localhost:16686/trace/f7a1bc2a69d1c6e9a83c32c13007acef)<br>[SCM-111](traces/03-clinical-worker-dies-after-write/SCM-111.json) [27c6cadb](http://localhost:16686/trace/27c6cadb5be9a9ebed3f8d242dbb39ea), [c28b3523](http://localhost:16686/trace/c28b3523b4e8d2ac346ac048acb9a61b) |
| 5 | postgres-down | pass | 5/5 | 4.6 s | 0 | $0.000000 | $0.000000 | 10 | - |
| 6 | model-rate-limited | pass | 6/6 | 12.6 s | 40 | $0.000000 | $0.000000 | 10 | - |
| 7 | model-outage | pass | 6/6 | 2.3 s | 20 | $0.000000 | $0.000000 | 4 | [SCM-007](traces/07-model-outage/SCM-007.json) [41a01e88](http://localhost:16686/trace/41a01e887fa21c5d582335e0c74ecf90), [4e056d41](http://localhost:16686/trace/4e056d415b43eef049289a465d54f67e)<br>[SCM-049](traces/07-model-outage/SCM-049.json) [2f8f28e7](http://localhost:16686/trace/2f8f28e7111db023ca61a6eb440da350), [bb4560b6](http://localhost:16686/trace/bb4560b6a1ffbbae64b0b8d8654cf108)<br>[SCM-063](traces/07-model-outage/SCM-063.json) [137439bb](http://localhost:16686/trace/137439bbe21c67b67f20d907835b1973), [ee7de4ec](http://localhost:16686/trace/ee7de4ec5152510a0cb9a9c115714ebf)<br>[SCM-072](traces/07-model-outage/SCM-072.json) [1b3e6606](http://localhost:16686/trace/1b3e66061ebf6393b8b6e24c3156a1d0), [2d7c87bf](http://localhost:16686/trace/2d7c87bfd01c46f99fdeea9a9429a982)<br>[SCM-076](traces/07-model-outage/SCM-076.json) [0153098e](http://localhost:16686/trace/0153098e599fd20aec524b178ef4b903), [51522eee](http://localhost:16686/trace/51522eee1f9731f69d97562ca84298a1)<br>[SCM-102](traces/07-model-outage/SCM-102.json) [0901fee7](http://localhost:16686/trace/0901fee704be228d8ed86c751e18e796), [7621a27e](http://localhost:16686/trace/7621a27eddf08133e8289cfce70a6719)<br>[SCM-107](traces/07-model-outage/SCM-107.json) [28e6f415](http://localhost:16686/trace/28e6f4153895c59ef79a774b97f7e43c), [6551849e](http://localhost:16686/trace/6551849ed962af43c3aced664e3333ed)<br>[SCM-187](traces/07-model-outage/SCM-187.json) [3b28422a](http://localhost:16686/trace/3b28422aa1b81b869e33ee838395f308), [4a1fc030](http://localhost:16686/trace/4a1fc0306239d734db024b671e583f3b)<br>[SCM-192](traces/07-model-outage/SCM-192.json) [0c7a8b49](http://localhost:16686/trace/0c7a8b49e66f1aa5aa47d99fb84fd73a), [7c325a2b](http://localhost:16686/trace/7c325a2b7c596c7cc74385b6f9c147b2)<br>[SCM-194](traces/07-model-outage/SCM-194.json) [6cc45d0e](http://localhost:16686/trace/6cc45d0e2fd31731ecd2f3828a7ffd13), [83e14967](http://localhost:16686/trace/83e149678ba0421ac2da3bcb634fdd3e) |
| 8 | bad-model-output | pass | 4/4 | - | 0 | $0.000000 | $0.000000 | 6 | [SCM-030](traces/08-bad-model-output/SCM-030.json) [ca14a80b](http://localhost:16686/trace/ca14a80b489e73957d800a85e68946b1), [cbbe6015](http://localhost:16686/trace/cbbe60159f6ec73e61fd759bd3a6ad02)<br>[SCM-172](traces/08-bad-model-output/SCM-172.json) [a8143d90](http://localhost:16686/trace/a8143d909b5a52cbeac6bc8b6a77c4be), [fa7a1a22](http://localhost:16686/trace/fa7a1a2265ee83d564ff0998e552f70a) |
| 9 | guard-rejects | pass | 5/5 | - | 0 | $0.000000 | $0.000000 | 6 | [SCM-183](traces/09-guard-rejects/SCM-183.json) [6b8dbb45](http://localhost:16686/trace/6b8dbb45c481eaf9d221404b0302ce2f), [e6740d00](http://localhost:16686/trace/e6740d00f772e28b099497fabbf4e381)<br>[SCM-185](traces/09-guard-rejects/SCM-185.json) [26c5caa6](http://localhost:16686/trace/26c5caa6aff766d4483f367211482e1d), [6f7a347d](http://localhost:16686/trace/6f7a347d84940828ab301d76a74adefd) |
| 10 | no-reviewer | pass | 4/4 | - | 0 | $0.000000 | $0.000000 | 5 | - |
| 11 | deploy-mid-wait | **FAIL** | 3/4 | - | 0 | $0.000000 | $0.000000 | 5 | - |
| 12 | burst-20 | pass | 5/5 | 14.8 s | 0 | $0.000000 | $0.000000 | 10 | - |
| 13 | network-partition-worker | pass | 5/5 | 0.8 s | 3 | $0.000011 | $0.000022 | 5 | [SCM-046](traces/13-network-partition-worker/SCM-046.json) [154e932b](http://localhost:16686/trace/154e932b9115dff6b0ec5bf72d3c1ceb), [b554f66f](http://localhost:16686/trace/b554f66fdcb5ed61747da917e5f8e3d7)<br>[SCM-049](traces/13-network-partition-worker/SCM-049.json) [236d68ce](http://localhost:16686/trace/236d68ce5703a2a80c4ff12658fe203d), [8d55c8a8](http://localhost:16686/trace/8d55c8a8b7e9cecafe6d04b7d6cc0c1a)<br>[SCM-148](traces/13-network-partition-worker/SCM-148.json) [d1e1757b](http://localhost:16686/trace/d1e1757b27acc9315659bd89562236c5), [da8366eb](http://localhost:16686/trace/da8366eb4c8b7dcd154fc2d204f24ea5) |

Extra cost: model calls paid more than once (retries after a reply). Estimated: attempts a crash cut off, which leave no router row; priced at what the same step cost, and never added to the run total.

## 1. llm-worker-dies-mid-call

SIGKILL one scia-llm container while a model call is open.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `killed_once`: SIGKILL sent 1x: ['b1-llm-75cdf6c4d6-f55qv (mid_call, case SCM-131)']; missed: []
- pass `at_most_one_extra_attempt`: cut off mid-call: 5 (['SCM-044:llm_triage', 'SCM-087:llm_triage', 'SCM-096:llm_triage', 'SCM-101:llm_triage', 'SCM-131:llm_triage']); highest attempt any step needed: 2; over 2: none
- pass `span_shows_attempt_2`: SCM-131: 1 'scia.llm_triage' span(s) with scia.attempt=2 in trace ['1695d8ae1223a34b26d5b277205644d4', '8b01fcb1cc51413a2d1744f3b1de9ef1']
- pass `cut_off_cost_estimated`: unlogged attempts 5, estimated cost $0.000055 (labeled estimated, outside the run total)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 2. worker-dies-after-model-reply

SIGKILL a scia-llm container after the model replied and the call was logged.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `killed_once`: SIGKILL sent 1x: ['b1-llm-75cdf6c4d6-f55qv (after_reply, case SCM-101)']; missed: []
- pass `repeated_paid_call_in_cost_report`: SCM-101 llm_parse: 2 paid rows (['2', '1']); extra cost in report $0.000011
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 3. clinical-worker-dies-after-write

SIGKILL scia-clinical after a record write commits, then again after a reminder notice commits.

- pass `all_closed`: 6 of 6 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 2; wrong: none
- pass `killed_twice`: SIGKILL sent 2x: ['b1-clinical-7b5f5b569b-45hbd (after_write, case SCM-012)', 'b1-clinical-7b5f5b569b-45hbd (after_notify, case SCM-111)']; missed: []
- pass `exactly_one_record_and_one_notify`: (record rows, notice rows by kind) for the two killed cases: {'SCM-012': (1, {'escalation': 1, 'new': 1, 'reminder': 1}), 'SCM-111': (1, {'escalation': 1, 'new': 1, 'reminder': 1})}
- pass `retried_writes_found_their_rows`: SCM-012 record row tries=[2]; SCM-111 reminder row tries=[2] (2 = the retry met its own committed row and wrote nothing)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 5. postgres-down

Stop Postgres while every case is about to write; ask the web chat during the outage.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `writes_retried`: write_result attempts per case (Temporal history): {'SCM-073': 2, 'SCM-060': 2, 'SCM-007': 2, 'SCM-122': 2, 'SCM-101': 2, 'SCM-186': 2, 'SCM-023': 2, 'SCM-157': 2, 'SCM-047': 2, 'SCM-117': 2}
- pass `web_chat_fails_closed`: during the outage: HTTP 503, answer given: False, 'SCIA could not reach its records, so nothing was looked up. Please try again.'; after: HTTP 200, decisions []
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 6. model-rate-limited

The fake model answers 429 to the first two tries of every triage call.

- pass `all_closed`: 20 of 20 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `backoff_between_attempts`: gap before attempt 2: min 1.1 s; before attempt 3: min 2.0 s (policy 1 s, then 2 s); history shows last_failure RateLimitError on 0 started attempts
- pass `cap_holds`: most model calls open at once: 10 (cap 10: 2 pods x 5 slots)
- pass `all_labels_from_model`: cases whose model step gave up: none (backlog drained)
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 7. model-outage

Every model call fails for 300 s; cases started then go to a person; later ones recover.

- pass `all_closed`: 12 of 12 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `outage_cases_model_unavailable`: 10 of 10 sent to a person as model_unavailable, label Maybe
- pass `retried_with_backoff`: each outage case tried 3 times; gap before attempt 2 min 1.1 s, before attempt 3 min 2.1 s (policy 1 s, then 2 s); router error rows {'ServiceUnavailableError': 30}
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
- pass `blocked_text_not_in_logs_or_traces`: searched 10302 bytes of worker logs and 9290 bytes of saved traces for 2 blocked values: found 0
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 10. no-reviewer

No hospitalist answers. Reminder, escalation to the lead, then not_reviewed.

- pass `all_closed`: 5 of 5 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- pass `reminder_escalation_deadline_times`: SCM-157: reminder 20.7 s, escalation to lead-hosp-1 41.2 s, not_reviewed 60.3 s; SCM-146: reminder 20.7 s, escalation to lead-hosp-1 41.1 s, not_reviewed 60.3 s; SCM-074: reminder 20.7 s, escalation to lead-hosp-1 41.1 s, not_reviewed 60.3 s; SCM-136: reminder 20.7 s, escalation to lead-hosp-1 41.1 s, not_reviewed 60.3 s; SCM-171: reminder 20.7 s, escalation to lead-hosp-1 41.1 s, not_reviewed 60.2 s
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)

## 11. deploy-mid-wait

Deploy a new build of the workflow code while cases wait; then start new cases.

- pass `all_closed`: 10 of 10 cases closed (triage_cases rows); lost 0
- pass `no_duplicate_effects`: 1 record row per case, 1 first notice per model case; repeated keys absorbed: 0; wrong: none
- **FAIL** `old_cases_on_old_build_new_on_new`: started before the deploy, builds that ran them: {'SCM-014': ['v1', 'b1a-v2'], 'SCM-064': ['v1', 'b1a-v2'], 'SCM-125': ['v1', 'b1a-v2'], 'SCM-012': ['v1', 'b1a-v2'], 'SCM-165': ['v1', 'b1a-v2']}; started after: {'SCM-083': ['b1a-v2'], 'SCM-135': ['b1a-v2'], 'SCM-071': ['b1a-v2'], 'SCM-162': ['b1a-v2'], 'SCM-187': ['b1a-v2']}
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
- pass `partitioned_pod_stalled_then_recovered`: b1-llm-75cdf6c4d6-hr2dw cut at 2026-12-08T16:29:34.528058Z: SCM-148 llm_triage went to attempt 2 on the other pod after 1 heartbeat timeout(s); healed at 2026-12-08T16:30:38.734633Z; Temporal saw the pod poll again at 2026-12-08T16:30:39.531442Z; calls it finished after healing: 3
- pass `extra_attempts_lost_to_cut_pod`: attempts the cut pod swallowed while cut: 0 ([]); other retries: none; non-model steps retried: none
- pass `host_stayed_awake`: wall clock ran 0.0 s ahead of the monotonic clock (limit 5 s; more means the laptop slept and the run is void)


## Not applicable to option (b)

- 04 temporal-server-down: option (b) has no Temporal server; its one dependency is Postgres, stopped in postgres-down
