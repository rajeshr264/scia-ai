# Limits and honesty

## What SCIA is not

- **Not Stanford's system.** SCIA is modeled on Stanford's published design: the ChatEHR platform ([arXiv 2602.00074](https://arxiv.org/abs/2602.00074)) and its surgical co-management triage automation ([arXiv 2603.17234](https://arxiv.org/abs/2603.17234)). It shares no code or data with them.
- **Synthetic data only.** Every patient and every triage case is made up.
- **Generated labels.** The 200 triage cases get their right answers from the script that builds them, by construction, not from clinicians ([label spec](../specs/scm-eval-labels.md)).
- **Simulated clinicians.** In the drills, hospitalists are a program that confirms, overrides, answers late or never answers, by a seeded profile.
- **Measured on a laptop.** Every result comes from one laptop running k3s.
- **Generated code.** Claude Code wrote the code from the Developer's specs and decisions.

## Open gaps

Each of these is known and not yet fixed.

1. **No review lands during a fault.** In drills 3, 5 and 13 the simulated clinicians never answer, so no run shows a review arriving while a worker or Postgres is failing.
2. **The alert is only in the simulator.** The alert for more than 20 open workflows exists in the simulator; the deployed system has no alert.
3. **B1's comparison has limits.** Option (b) was not built with version pinning, so its failure in drill 11 shows a missing feature, not an unsafe design. Recovery times come from one run of (b) and two of (a), on different images. No test covers a step that uses up its last retry attempt, in either option.
4. **A killed call's spend stays reserved.** When a call is SIGKILLed, its reservation in the spend ledger stays open until the day ends. Safe, since the cap counts it, but there is no expiry.
5. **One codec key.** The payload codec holds one key. Rotating it would make older workflow history unreadable. Production needs a **key ring** (several keys, the newest for writing and all of them for reading). The Developer chose not to rotate the dev key; this is recorded as a gap.
6. **Chart review can't report pending results.** The synthetic record has no lab or imaging results, so the chart review says so instead.
7. **B4's LiteLLM path is beta and unmetered.** It runs through an adapter its own docs call beta, and its model calls bypass the spend ledger.
8. **One node.** All results come from one laptop node; no multi-node test exists.
9. **No paid runs yet in this round.** The paid B3 accuracy run, the chart-review paid run and the eval suites at agent version 5 wait for a real model key in the cluster. Until then, B3's accuracy is unknown and chart review is checked only on the fake model.
10. **No Hadoop story yet.** [Why SCIA exists](01-why-scia-exists.md) has a slot for the Developer's story.
