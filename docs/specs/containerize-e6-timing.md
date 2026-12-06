# Containers, Phase 1, E6: timing one typical and one slow turn (paid)

- **Status:** Approved by the Developer on 2026-12-05, with the default answer to every open question (J1 to J6). The paid run was done on 2026-12-05, after the Developer's go: all 20 questions answered, $0.0072. Results: [devlog, 2026-12-05](../devlog/2026-12-05-container-e6-timing.md). `timeout_seconds` is proposed (30 s), not yet set: check step 4 waits for the Developer's approval.
- **Drafted:** 2026-12-05, by Claude, from `main` at dc4de7f (E3 merged).
- **Builds on:** [containers Phase 1, section E6](containerize-phase1.md#e6-timing-one-typical-and-one-slow-turn-paid-approved-separately), plus the [E2](containerize-e2-dockerfile.md) and [E3](containerize-e3-kubernetes.md) specs.

## Why

Three numbers wait on this run:

- **The model call timeout.** E1 change 5 added `timeout_seconds` to `config/models.yaml`, but no number was set: CLAUDE.md says a number comes from a run, not by hand.
- **The probe timings.** E3's numbers are provisional.
- **What a question costs and how long it takes in the container,** against the same model alias as the evals, `haiku`.

## What the read found

1. **No past timing data on the laptop.** `data/router.db` and `data/eval_router.db` are empty. The eval reports give cost only: about $0.045 for 170 trials, roughly $0.0003 a question ([results](../results.md)).
2. **The transcript times are fine-grained enough.** Steps are stored to the microsecond (`scia/transcript/store.py:45`), so tool time can be read from `started_at` and `ended_at`.
3. **The transcript holds patient text** in its `input` and `output` columns. The timing script must never read them. It reads `kind`, `started_at` and `ended_at` only.
4. **The two questions:**
   - **Typical:** task `nurse-vitals-answerable` (`evals/tasks.yaml:90`). Nurse `s03`, patient `00000000-0000-4000-8000-00000000000a`, "What was her last blood pressure?". Expected: one tool call, two model calls. The answer should hold `124` and `79`.
   - **Slow:** the demo's pre-visit summary (`docs/screenshots/06-physician-summary.jpg`). Physician `s01`, patient `00000000-0000-4000-8000-00000000000b`, "Give me a quick summary before his visit: active conditions, current medications and allergies." Expected: three tool calls. The answer should hold `diabetes` and `Metformin`.
5. **The report must run where the databases are.** In the cluster that is inside the pod. `scripts/` is already in the image (E2), so the report can run there with `kubectl exec`, after the image is rebuilt.

## Files

| File | New or changed | Who writes it |
|---|---|---|
| `scripts/timing_run.py` | New | The Developer, from hints |
| `tests/test_timing_run.py` | New. Fakes only: no HTTP, no model. | Claude |
| `docs/devlog/<date>-container-e6-timing.md` | New: the results, naming the model and the date | Claude |
| `config/models.yaml` | `timeout_seconds` for `haiku`, by the rule in J4, after the Developer approves the number | Claude |
| `k8s/deployment.yaml`, tests | Probe numbers, only if the run shows a reason (rule 10) | Claude |

### `scripts/timing_run.py`

```python
@dataclass(frozen=True)
class Asked:
    request_id: str          # "" if the answer had none
    wall_seconds: float      # one POST /api/ask, measured on the client
    status: int              # HTTP status
    expected_found: bool     # every --expect text is in the answer

@dataclass(frozen=True)
class TurnTiming:
    request_id: str
    model_calls: int
    model_seconds: float     # sum of router.db seconds
    slowest_model_call: float
    tool_calls: int
    tool_seconds: float      # sum of ended_at - started_at for tool_call steps
    input_tokens: int
    output_tokens: int
    cost_usd: float

def http_post(url: str, body: dict, headers: dict) -> tuple[int, dict]: ...
def ask_many(base_url: str, staff_id: str, patient_id: str, question: str, runs: int,
             expect: Sequence[str] = (), post=http_post, clock=time.perf_counter) -> list[Asked]: ...
def read_timing(router_db: Path, transcript_db: Path, request_id: str) -> TurnTiming: ...
def summarize(rows: list[dict]) -> dict: ...
def main(argv: Sequence[str] | None = None) -> int: ...
```

Two commands:

- `ask --url --staff --patient --question --runs [--expect TEXT ...]`: prints one JSON line per question: `request_id`, `wall_seconds`, `status`, `expected_found`. Runs on the laptop, against `localhost:8000`.
- `report [--router-db] [--transcript-db]`: reads the `ask` lines on stdin, and prints one JSON line per question (the `TurnTiming` fields, `wall_seconds`, and `server_seconds` = wall − model − tool), then one summary line. The paths default to `SCIA_DATA_DIR`, else `data/`. Runs in the pod with `kubectl exec -i`, or on the laptop against the Docker state volume.

Rules, for the tests:

1. `ask_many` logs in once as `staff_id`, then asks `runs` times, one at a time, with the token as `Authorization: Bearer ...`.
2. `wall_seconds` is the clock around each ask, not the login.
3. A failed login raises `RuntimeError` and sends no question.
4. An answer other than 200 stops the loop: that one is returned with the others, and nothing more is sent. A failing model is not paid for again and again.
5. `expected_found` is true only if every `--expect` text is in the answer, ignoring case. The answer text itself is never returned or printed.
6. The token is never printed. No output line holds it.
7. `read_timing` counts every `router.db` row for the request, ok or error, and sums seconds, tokens and cost. It takes the slowest call.
8. `read_timing` counts `tool_call` steps and sums their times. **It never reads the `input` or `output` columns.**
9. `read_timing` opens both databases with `open_readonly`, so it takes no write lock in a running pod. An unknown `request_id` gives zeros, not an error.
10. `summarize` gives, per turn, the min, median and max of wall, model, tool and server seconds; the slowest single model call; the model call and tool call counts; and the total cost.

## The run (after a separate go)

Two places, one after the other. In each, the typical question 5 times, then the slow one 5 times. 20 questions in all.

1. **Laptop container.** The Developer starts `scia:dev` with the real key from his own shell: `docker run ... -e ANTHROPIC_API_KEY ...`, naming the variable only, so its value never appears in the command. The kill switch is mounted from `config/run_state`, which says `run`.
2. **Laptop k3s.** The Developer swaps the Secret for the real-key one by the [runbook](../../k8s/README.md). The kill switch is patched to `run`, and the pod is checked to see `run` before any question.
3. **After each place:** `report`. If the cost so far is over the cap (J3), stop and ask the Developer.
4. **At the end:** the kill switch goes back to `stop`, the Secret goes back to the dummy key, and the Docker container is removed.

**Cost estimate:** 20 questions at about $0.0003 to $0.001 each, so about $0.01 to $0.02.

## Out of scope

- Load: more than one question at a time. This run times single turns.
- LiteLLM retries (decision log pick 8), other models, eval reruns (J5), and Proxmox.
- Logging the answer text anywhere. `expected_found` is the only trace of it.

## The check that proves E6 works

1. `uv run pytest` passes, including `tests/test_timing_run.py`. Ruff clean.
2. The run: all 20 questions return 200 with `expected_found: true`, and the total cost is under the cap.
3. The devlog entry has both summaries, the model alias and name, and the date.
4. `config/models.yaml` has `timeout_seconds` for `haiku`, worked out by J4 from the devlog's slowest call, and `uv run pytest` still passes.

## Open questions

Each has a default, marked **(default)**. *Answered 2026-12-05: the Developer chose the default for all six.*

1. **J1. Who runs the paid commands?** **The Developer starts both deployments with the real key from his own shell. Claude runs `ask` and `report`, which need no key, only after the Developer says go (default)** / the Developer runs everything.
2. **J2. Runs per question?** **5 (default)** / 10.
3. **J3. Cost cap?** **Stop and ask if the cost passes $0.10, about five times the estimate (default)** / $0.05 / none.
4. **J4. How is the timeout worked out?** **Three times the slowest single model call seen, rounded up to the next 10 s, and at least 30 s (default)** / a fixed 60 s / twice the 95th percentile.
5. **J5. Do the evals run again after the timeout is set?** **No: the timeout sits far above every call seen, so it changes no answer. The README Status says so (default)** / rerun the access suite (about $0.045).
6. **J6. Where?** **The laptop container, then laptop k3s (default)** / k3s only.
