# Containers E6: timing one typical and one slow turn, 2026-12-05

The paid run from the [E6 spec](../specs/containerize-e6-timing.md), approved by the Developer. Every question answered, and the total cost was $0.0072.

- **Model:** alias `haiku`, sent to the vendor as `anthropic/claude-haiku-5-5` (Claude Haiku 5.5), called directly. Agent version 4.
- **Date:** 2026-12-05, Pacific time (the UTC times below are early on 2026-12-06).
- **Image:** `scia:dev`, built from branch `container-e6-timing` at `3d9366f`. Laptop, arm64, Colima 0.10.3.
- **Script:** `scripts/timing_run.py`. `ask` ran on the laptop; `report` ran inside the container or the pod. Neither prints the answer or the token. `report` never reads the transcript's `input` or `output` columns.
- **Key:** the Developer started the container, and made the k3s Secret, with the real key from his own shell. Claude never saw it. Afterwards the container was removed and the dummy-key Secret put back.

## The two questions

| Question | Who | Text | Expected in the answer |
|---|---|---|---|
| Typical | Nurse `s03`, an assigned patient | "What was her last blood pressure?" | `124`, `79` |
| Slow | Physician `s01`, an assigned patient | "Give me a quick summary before his visit: active conditions, current medications and allergies." | `diabetes`, `metformin` |

Each was asked 5 times, one at a time, in each of two places: the laptop container (`docker run`, port 8000) and laptop k3s (one node, through `kubectl port-forward`). 20 questions in all, 40 model calls.

## Results

All 20 returned HTTP 200 with every expected text in the answer. No model call failed.

| Place | Question | Wall time, min / median / max | Model time, median | Model calls | Tool calls | Slowest single model call | Cost of 5 |
|---|---|---|---|---|---|---|---|
| Laptop container | Typical | 1.41 / 1.72 / 1.99 s | 1.67 s | 2 | 1 | 1.23 s | $0.0016 |
| Laptop container | Slow | 2.42 / 2.55 / 2.99 s | 2.50 s | 2 | 3 | 1.69 s | $0.0020 |
| Laptop k3s | Typical | 1.56 / 1.64 / 2.17 s | 1.62 s | 2 | 1 | 1.47 s | $0.0016 |
| Laptop k3s | Slow | 2.14 / 2.44 / 2.71 s | 2.39 s | 2 | 3 | 1.72 s | $0.0020 |

- **Tokens per question:** typical 2,741 in and 75 to 88 out; slow 2,535 in and 242 to 320 out. Every repeat sent the same input.
- **Total cost:** $0.0072 ($0.0036 in each place), against an estimate of $0.01 to $0.02 and a cap of $0.10.
- **The slow question needed only 2 model calls,** not the "up to five" Phase 1 expected: the model asked for all three tools in one step.

## SCIA's own time: k3s against the laptop container

"SCIA's own time" is the wall time less the model time and the tool time. It holds the web layer, the guard, the database writes and the network hop from the client to the server.

| Question | Place | Own time, min / median / max | Tool time, median |
|---|---|---|---|
| Typical | Laptop container | 27 / 35 / 46 ms | 3 ms |
| Typical | Laptop k3s | 21 / 30 / 30 ms | 2 ms |
| Slow | Laptop container | 31 / 41 / 49 ms | 9 ms |
| Slow | Laptop k3s | 30 / 33 / 40 ms | 6 ms |

**k3s adds nothing measurable:** its medians are 5 to 8 ms lower than the container's, which is within the run-to-run spread of five questions. Both are under 2 % of a question's wall time. The model takes the rest.

## The kill switch: the "before" figure for moving it to Postgres

**Method:** a small watcher ran inside the pod and read `/app/run/run_state` every 0.05 s. Both times below are on the laptop's clock: just before `kubectl patch`, and when the watcher reported the change. Dummy key, no questions asked.

| Change | Changed (UTC, 2026-12-06) | Pod first saw it (UTC) | Delay |
|---|---|---|---|
| to `run` | 02:54:04.832 | 02:55:25.576 | 80.7 s |
| to `stop` | 02:55:25.744 | 02:56:39.528 | 73.8 s |
| to `run` | 02:56:39.685 | 02:57:50.538 | 70.9 s |
| to `stop` | 02:57:50.678 | 02:59:04.553 | 73.9 s |

**Earlier, coarser readings** (a `kubectl exec` poll once a second, good to a second or two): 41.9 s to `run` and 63.8 s to `stop` in the E3 check, and 56 s to `run` before this run's k3s questions.

**The before figure: a kill switch change reaches the pod 42 to 81 s after it is made,** with 71 to 81 s in the four precise readings. Stopping is as slow as starting. This is the kubelet's sync period plus its ConfigMap cache, on k3s's default settings. A kill switch read from Postgres would take effect on the next model or tool call.

## Proposed timeout

**Proposed: `timeout_seconds: 30` for `haiku`.** By rule J4: three times the slowest single model call, rounded up to the next 10 s, and at least 30 s. The slowest call in all 40 was 1.72 s. Three times that is 5.2 s, which rounds up to 10 s; the floor makes it 30 s. It is based on the slowest call seen, not the median single call (0.94 s in the container, 0.86 s in k3s, 20 calls each).

**This number is provisional until the load and rate-limit drills.** 40 calls from 20 questions, asked one at a time, can't show the slowest 5 %, nor what happens when calls queue or the vendor limits the rate. The floor of 30 s, about 17 times the slowest call seen, is the margin for now. Not yet in `config/models.yaml`: it goes in once the Developer approves the number.

**Probes:** no change. The pod was ready within seconds of each start, and no question came near the 2 s probe timeouts.

## Not covered

- More than one question at a time, rate limits and vendor errors: the load and rate-limit drills.
- A second model, LiteLLM retries, amd64 and more than one node.
