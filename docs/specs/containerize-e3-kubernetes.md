# Containers, Phase 1, E3: Kubernetes files, volumes and config

- **Status:** Approved by the Developer on 2026-12-05, with the default answer to every open question (H1 to H8). Built on 2026-12-05: the check below passed on k3s in Colima (one node, arm64). Results: [devlog, 2026-12-05](../devlog/2026-12-05-container-e3-first-run.md).
- **Drafted:** 2026-12-05, by Claude, from `main` at 2b21394 (E2 merged).
- **Builds on:** [containers Phase 1, section E3](containerize-phase1.md#e3-volumes-and-config) and the [E2 spec](containerize-e2-dockerfile.md). This spec turns E3 into files, answers what E3 left open for the laptop, and adds what a read of the code found.

## What the read found

1. **No cluster yet.** `kubectl`, `kind`, `k3d` and `helm` are not installed. The decision log puts Proxmox work after the laptop work (pick 4). Colima, installed for E2, can run a one-node k3s cluster in the same VM (question H1).
2. **The kill switch can be checked for free.** `/api/ask` returns `"SCIA is paused."` before any model call when `run_state` is not `run` (`scia/web/app.py:438`, `scia/agent/loop.py:395`). So the check can prove the ConfigMap reaches the pod, with no model call.
3. **A committed kill switch would be undone by the next apply.** If the `run_state` ConfigMap sits in git holding `run`, any routine `kubectl apply` turns a stopped SCIA back on (question H3).
4. **Rebuilding `scia.db` while the web pod runs is unsafe.** `build_db` deletes and rewrites the file (`scia/data/loader.py:81`) while the web pod reads it. The build Job runs before the Deployment, and again only with the web scaled to zero.
5. **The web pod can't start before the build Job finishes.** Start-up fails if `scia.db` is missing (`scia/web/app.py:167`). The runbook waits for the Job to complete before applying the Deployment.
6. **Thread pool and liveness.** The endpoints are plain `def`, so `/healthz` shares FastAPI's thread pool with `/api/ask`. Model calls have no timeout yet (E1 change 5 leaves `timeout_seconds` unset until E6), so enough hung calls could starve `/healthz` and get the pod restarted. The probe numbers here are provisional until E6.

## Files

All in a new folder, `k8s/`. Who writes them: question H8.

| File | Holds |
|---|---|
| `k8s/namespace.yaml` | Namespace `scia`, labeled `pod-security.kubernetes.io/enforce: restricted`, so the cluster itself refuses a pod that breaks the rules below. |
| `k8s/volumes.yaml` | PersistentVolumeClaims `scia-patients` and `scia-state`, both ReadWriteOnce. |
| `k8s/job-build-db.yaml` | Job `scia-build-db`: runs `/app/.venv/bin/python scripts/build_db.py` from the same image, with `scia-patients` mounted read-write at `/app/patients`. |
| `k8s/deployment.yaml` | Deployment `scia-web`. |
| `k8s/service.yaml` | Service `scia-web`, ClusterIP, port 8000. Reached with `kubectl port-forward`. |
| `k8s/README.md` | The runbook: every command, in order, including the ones that make the Secret and the two ConfigMaps. |
| `tests/test_k8s_manifests.py` | Reads the YAML files with `yaml.safe_load_all`. Needs no cluster, so it runs in CI. |
| `.dockerignore` | Adds `k8s/`. The image doesn't need it. |

**Not in git, made by a runbook command:**

- **Secret `scia-secrets`:** `ANTHROPIC_API_KEY` and `SCIA_TOKEN_SECRET`. For the check below, a dummy key and a throwaway secret. With a real key, the Developer runs the command himself.
- **ConfigMap `scia-config`:** made from `config/rules.yaml` and `config/models.yaml` with `kubectl create configmap --from-file`, so git keeps one copy of each file (question H2).
- **ConfigMap `scia-run-state`:** one key, `run_state`. Created holding `stop`. Changed by hand with `kubectl patch` (question H3).

## Rules, for the tests

**Deployment `scia-web`:**

1. `replicas: 1` and `strategy: Recreate`, so two pods never write the same SQLite files (Phase 1, section B).
2. Image `scia:dev` with `imagePullPolicy: Never`: the image is built on the laptop and k3s uses Colima's Docker images (question H4).
3. **Pod security,** pod level: `runAsNonRoot: true`, `runAsUser: 10001`, `runAsGroup: 10001`, `fsGroup: 10001`, `seccompProfile: RuntimeDefault`. Container level: `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities: drop: [ALL]`.
4. `automountServiceAccountToken: false` and `enableServiceLinks: false`. SCIA doesn't talk to the Kubernetes API, and service links would add environment variables nobody asked for.
5. **Mounts,** as Phase 1 E3:

   | Volume | Mounted at | Read-only |
   |---|---|---|
   | PVC `scia-patients` | `/app/patients` | yes, `readOnly: true` on both the mount and the claim |
   | ConfigMap `scia-config` | `/app/config` | yes |
   | ConfigMap `scia-run-state`, whole folder, **no `subPath`** | `/app/run` | yes |
   | PVC `scia-state` | `/app/state` | no |
   | `emptyDir`, `sizeLimit: 64Mi` | `/tmp` | no |

6. **Secrets only by `secretKeyRef`:** `ANTHROPIC_API_KEY` and `SCIA_TOKEN_SECRET` from `scia-secrets`. No `value:` in the file for any name holding `KEY`, `SECRET`, `TOKEN` or `PASSWORD`. The path variables are not repeated: the image sets them.
7. **Probes** (provisional until E6, question H7):
   - `startupProbe`: `GET /healthz`, every 2 s, up to 30 failures.
   - `livenessProbe`: `GET /healthz`, every 20 s, timeout 2 s, 3 failures.
   - `readinessProbe`: `GET /ready`, every 10 s, timeout 2 s, 3 failures.
8. **Resources:** a CPU and memory request, and a memory limit. Numbers measured on the first run (question H6).

**Job `scia-build-db`:**

9. Same image, same pod and container security as rules 3 and 4. `restartPolicy: Never`, `backoffLimit: 2`.
10. `scia-patients` mounted read-write at `/app/patients`. Nothing else mounted but `/tmp`. No Secret: the build needs no key.

**Everywhere:**

11. Every object is in namespace `scia`.
12. No `kind: Secret` in any file in `k8s/`.
13. No `hostPath`, `hostNetwork`, `privileged` or `NodePort`.

## Later: k3s on Proxmox with more nodes

The Developer plans a k3s cluster on Proxmox, with more VMs as nodes. Not part of E3. What changes then:

- **Images:** `imagePullPolicy: Never` only works where the image was built. More nodes need a registry the nodes can pull from.
- **Volumes:** k3s's default `local-path` volumes live on one node's disk. A pod using `scia-state` or `scia-patients` is tied to that node, and the build Job and the web pod must land on the same node. Shared storage, or Postgres for state (Phase 1 pick 11), lifts this.
- **CPU type:** whatever the Proxmox VMs run, probably amd64. The `python:3.14-slim` digest is a multi-arch index, so the Dockerfile needs no change; the image is built for that type.

## Out of scope

- Proxmox, or any cluster but k3s on the laptop (H1).
- An Ingress, TLS, and a NetworkPolicy. Reaching the page is by `kubectl port-forward` only.
- Backups of `scia-state` (Phase 1 F6; question H5).
- A container registry, and amd64.
- The paid timing run (E6). The check below makes no model call.
- Encrypting Secrets at rest in k3s.

## The check that proves E3 works

On the laptop. No model call, no real key.

1. `uv run pytest` passes, including `tests/test_k8s_manifests.py`.
2. **Cluster:** `brew install kubectl`, then `colima stop` and `colima start --kubernetes`. `kubectl get nodes` shows one node, `Ready`, arm64.
3. **Image:** `docker build -t scia:dev .`
4. **Namespace, Secret and ConfigMaps,** by the runbook. `scia-run-state` holds `stop`.
5. **Build Job:** apply `volumes.yaml` and `job-build-db.yaml`. `kubectl wait --for=condition=complete job/scia-build-db` succeeds, and its log shows `Built /app/patients/scia.db: ...`.
6. **Web:** apply `deployment.yaml` and `service.yaml`. `kubectl rollout status deployment/scia-web` succeeds, which means `/ready` passed. No Pod Security warning on apply.
7. Through `kubectl port-forward`:
   - `/healthz` 200, `/ready` 200, `/` the page.
   - `kubectl exec ... -- id -u` prints `10001`.
   - `kubectl exec ... -- touch /app/patients/x` fails: read-only.
   - Every line of `kubectl logs` parses as JSON.
8. **Kill switch, stopped:** log in as a nurse (`POST /api/login`) and ask one question. The answer is `SCIA is paused.`, and `router.db` has no row: no model call.
9. **Kill switch, sync delay:** `kubectl patch` `scia-run-state` to `run`. Time how long until `kubectl exec ... -- cat /app/run/run_state` prints `run`. That number answers part of Phase 1 F3. Then patch it back to `stop`, and ask nothing more.
10. **State survives a restart:** count the rows in `transcript.db` (step 8 wrote one). `kubectl delete pod` the web pod. The new pod becomes ready, and the count is the same.

The results go in a devlog entry with the date and the versions of k3s and kubectl.

## Open questions

Each has a default, marked **(default)**. *Answered 2026-12-05: the Developer chose the default for all eight.*

1. **H1. Where does E3 run?** **k3s inside Colima on the laptop, one node, arm64 (default)** / kind / the Proxmox homelab now.
2. **H2. How is `scia-config` made?** **`kubectl create configmap --from-file` from `config/`, in the runbook: one copy in git (default)** / a kustomization at the repo root with a `configMapGenerator` / copies of the YAML in `k8s/`.
3. **H3. Where does the kill switch's ConfigMap come from?** **Not in git. Created holding `stop`, changed only by `kubectl patch`, so no apply can turn SCIA back on (default)** / in git, holding `run`.
4. **H4. Image name and pull policy.** **`scia:dev`, `imagePullPolicy: Never`, built into Colima's Docker (default)** / a local registry / a tag per git commit.
5. **H5. Backups of `scia-state` (Phase 1 F6).** **Not in E3: a later step, before any real use (default)** / a CronJob with SQLite's backup now.
6. **H6. Resource numbers.** **Measured on the first run: memory limit twice the idle use, revisited after E6 (default)** / fixed guesses now / none.
7. **H7. Probe timing.** **The numbers in rule 7, marked provisional, revisited after E6 (default)** / wait for E6 before writing probes.
8. **H8. Who writes the files in `k8s/`?** **Claude, after the tests fail for the right reason; the Developer reviews the diff, as for the Dockerfile (default)** / snippets.
