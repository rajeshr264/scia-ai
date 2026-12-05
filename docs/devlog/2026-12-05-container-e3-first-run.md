# Containers E3: first run on k3s, 2026-12-05

The check from the [E3 spec](../specs/containerize-e3-kubernetes.md#the-check-that-proves-e3-works), run on the laptop by the [runbook](../../k8s/README.md). Every step passed.

- **Cluster:** k3s v1.35.0+k3s1 inside Colima 0.10.3, one node, arm64, Docker 29.5.2 as the container runtime. `kubectl` v1.37.3 from Homebrew.
- **Storage:** k3s's default `local-path` class, `WaitForFirstConsumer`.
- **Image:** `scia:dev`, built from `main` plus the E3 branch. No registry: k3s used Colima's Docker images.
- **No model call, no real key.** The Secret held the dummy key `not-a-real-key` and a throwaway token secret, made in the shell and never printed or saved.

## Results

| Step | Result |
|---|---|
| 1. `uv run pytest` | 1128 passed, 4 skipped |
| 2. Cluster | One node, `Ready`, arm64 |
| 3. Image | Built (legacy builder; Docker says to install buildx) |
| 4. Namespace, Secret, ConfigMaps | Created. `scia-run-state` held `stop`. |
| 5. Build Job | Completed. `Built /app/patients/scia.db: 5 patients, 14 encounters, 23 observations, 10 conditions, 10 medications, 3 allergies, 8 staff, 8 care_team` |
| 6. Web | Rolled out; the pod was ready in about 5 s. No Pod Security warning on any apply, with the namespace enforcing `restricted`. No warning events. |
| 7. Through `kubectl port-forward` | `/healthz` 200, `/ready` 200, `/` the page. `id -u` 10001. Writing to `/app/patients` and to `/app` both fail: `Read-only file system`. 10 log lines, all JSON. |
| 8. Kill switch, stopped | Nurse `s03` asked about an assigned patient. Answer `SCIA is paused.`, `stopped: "paused"`, HTTP 200. `router.db`: 0 rows, so no model call. `transcript.db`: 2 steps (the question and the answer). `audit.db`: 0 rows, as no tool ran. |
| 9. Kill switch, sync delay | `run` seen in the pod 41.9 s after `kubectl patch`; `stop` seen 63.8 s after. Left at `stop`. |
| 10. Restart | Pod deleted; the new pod became ready; `transcript.db` still held 2 steps. |

## What the numbers say

- **The kill switch takes up to about a minute to reach the pod** on k3s's default settings. Each poll was a `kubectl exec`, so the figures are good to about a second or two. This answers part of Phase 1 question F3: the ConfigMap folder mount works, with a delay of up to a minute. If a faster stop is needed, `kubectl scale deployment/scia-web --replicas=0` takes effect at once, but it also takes the page down.
- **The spec guessed one transcript step for step 8.** There were two: the question and the paused answer. The check still holds: the count was the same after the restart.

## Not measured

- **Memory in the cluster.** `kubectl top` had no metrics on this k3s. The resource numbers come from the Docker run the same day: about 219 MiB idle.

## Not checked here

- A question with the kill switch on `run`. It would call the model. That is the paid timing run (E6).
- amd64, more than one node, and a registry. Those come with the Proxmox cluster (spec section "Later").
