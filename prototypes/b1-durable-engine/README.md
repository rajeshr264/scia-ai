# Bake-off B1, option (b): a plain worker on a Postgres job table

Prototype only, for the [B1 memo](../../docs/decisions/memos/b1-durable-engine.md). Not part of SCIA's build.

| File | What it is |
|---|---|
| `b1jobs/engine.py` | Tables, claim with a lease, fenced finish and fail, retries with backoff, the case's steps as data changes, the review, the sweeper (expired leases and the three review timers), sealing model text at rest |
| `b1jobs/steps.py` | Runs SCIA's own step code (shared with option (a)) outside Temporal |
| `b1jobs/worker.py` | One worker process: slot threads, the sweeper thread, the worker heartbeat |
| `simulate_b1.py` | The P07 scenarios against option (b), with the same seeds, fault rows and checks |
| `tests/test_engine.py` | End to end in one process against a test schema |
| `Dockerfile`, `k8s.yaml` | Image and Deployments beside option (a)'s, with the same limits and replica counts |

```sh
docker build -t scia-b1:dev -f prototypes/b1-durable-engine/Dockerfile .
kubectl apply -f prototypes/b1-durable-engine/k8s.yaml
uv run prototypes/b1-durable-engine/simulate_b1.py --all --seed 7 --run-id <new id>
SCIA_TEST_DATABASE_URL=... PYTHONPATH=prototypes/b1-durable-engine \
    uv run pytest prototypes/b1-durable-engine/tests -q
kubectl delete -f prototypes/b1-durable-engine/k8s.yaml      # when done
```
