# P01: supporting services in laptop k3s

- **Status:** Approved by the Developer on 2026-12-06. Was a draft, written by Claude under the [durable workflows plan](../plans/durable-workflows.md) (P01 tasks 2 and 3), which says to build without waiting. The Developer reviews it in the phase PR.
- **Drafted:** 2026-12-06.
- **Builds on:** [containers E3](containerize-e3-kubernetes.md) and its [runbook](../../k8s/README.md).

## Why

The next phases need four services next to SCIA: Postgres for changing state (D9), the Temporal dev server for durable workflows (D10), an OpenTelemetry collector and Jaeger for traces (D11). This spec only runs them. Nothing in SCIA uses them yet.

## Files

| File | What it holds |
|---|---|
| `k8s/infra/namespace.yaml` | Namespace `scia-infra`, pod security `restricted` |
| `k8s/infra/postgres.yaml` | StatefulSet (one replica, a 2 GiB volume) and Service `postgres:5432` |
| `k8s/infra/temporal.yaml` | Deployment `temporal`, the dev server (`temporal server start-dev`) with its SQLite file on a 1 GiB volume; Service ports 7233 (gRPC) and 8233 (web UI) |
| `k8s/infra/otel-collector.yaml` | ConfigMap with the collector config, Deployment, Service ports 4317 and 4318 (OTLP) |
| `k8s/infra/jaeger.yaml` | Deployment `jaeger` (v2, in-memory storage), Service ports 16686 (UI) and 4317 (OTLP) |
| `tests/test_k8s_infra.py` | Rules 1 to 7, read as YAML, no cluster needed |
| `k8s/README.md` | A new section: start, check and reach the services |

## Rules

1. Every object is in namespace `scia-infra`, and the namespace enforces pod security `restricted`.
2. Every image is pinned by a version tag and a digest (`name:tag@sha256:...`), like the E2 base images.
3. Every container runs as a fixed non-root UID, drops all capabilities, allows no privilege escalation, uses the `RuntimeDefault` seccomp profile, and has a read-only root filesystem. Writable paths are volumes.
4. Every container has memory requests and limits, and a CPU request.
5. Every container has a readiness probe.
6. No Secret object is in git, and no env value is a literal password. The Postgres password comes from Secret `scia-postgres`, made by a runbook command with a random value.
7. Services are `ClusterIP`. Nothing is exposed outside the cluster; the Developer reaches the UIs with `kubectl port-forward`.

## Out of scope

- SCIA using any of these (P02 for Postgres; M2 for Temporal and traces).
- Backups, high availability, Temporal on its own machine (D10: a Proxmox VM later), persistent trace storage.

## The check

`kubectl get pods -n scia-infra` shows all four Running and Ready, `uv run pytest` passes, and `psql`, `temporal operator namespace list`, the collector's health port and the Jaeger UI each answer through the cluster.
