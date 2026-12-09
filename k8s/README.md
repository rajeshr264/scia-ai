# Running SCIA on Kubernetes

The runbook for the files in this folder. Spec: [containers E3](../docs/specs/containerize-e3-kubernetes.md). Run every command from the repo root.

Today this targets k3s inside Colima on the laptop: one node, arm64. It uses synthetic data only.

**One command for all of it:** `uv run scripts/sciactl.py up --target mac [--model fake|real]` runs the steps below in order, and each step is safe to repeat. `status` and `down` show and scale it. You still make Secret `scia-secrets` yourself (section 2). Targets are in `config/targets.yaml`; `proxmox` is not set up yet ([spec](../docs/specs/chat-load-and-metrics.md), Part D).

## Never in git

Four objects are made by the commands below and are never kept in this folder:

- **Secret `scia-secrets`:** the API key and the token secret.
- **ConfigMap `scia-config`:** made from `config/rules.yaml`, `config/models.yaml`, `config/use_cases.yaml` and `config/about.yaml`, so git keeps one copy of each.
- **Secret `scia-database`:** the Postgres URL, which holds the password (P02).
- **Secret `scia-codec`:** the payload codec key (P04), made in [Triage workers](#triage-workers-p04).

The kill switch was ConfigMap `scia-run-state` until P02. It is now a row in Postgres, which starts at `stop`; see [The kill switch](#the-kill-switch).

## 1. Cluster and image

```sh
brew install kubectl
colima stop
colima start --kubernetes
kubectl get nodes                      # one node, Ready
docker build -t scia:dev .             # k3s uses Colima's Docker images: no registry
```

## 2. Namespace, Secret and ConfigMaps

```sh
kubectl apply -f k8s/namespace.yaml
```

**The Secret, with a dummy key** (for checks that make no model call):

```sh
kubectl create secret generic scia-secrets -n scia \
  --from-literal=ANTHROPIC_API_KEY=not-a-real-key \
  --from-literal=SCIA_TOKEN_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
```

**The Secret, with the real key.** The Developer runs this himself, with the key already in his shell. `printf` is built into the shell, so the key never shows up as a process argument:

```sh
kubectl create secret generic scia-secrets -n scia --from-env-file=<(printf \
  'ANTHROPIC_API_KEY=%s\nSCIA_TOKEN_SECRET=%s\n' \
  "$ANTHROPIC_API_KEY" "$(python3 -c 'import secrets; print(secrets.token_hex(32))')")
```

To swap one Secret for the other, `kubectl delete secret scia-secrets -n scia` first, then `kubectl rollout restart deployment/scia-web -n scia` after.

**The config, and the kill switch, created stopped:**

```sh
kubectl create configmap scia-config -n scia \
  --from-file=config/rules.yaml --from-file=config/models.yaml \
  --from-file=config/use_cases.yaml --from-file=config/about.yaml
```

**The database URL** (P02), after the [supporting services](#supporting-services-postgres-temporal-the-collector-and-jaeger) are up. It reads the Postgres password from its Secret and never prints it:

```sh
PGPW=$(kubectl get secret scia-postgres -n scia-infra -o jsonpath='{.data.POSTGRES_PASSWORD}' | base64 -d)
kubectl create secret generic scia-database -n scia --from-env-file=<(printf 'SCIA_DATABASE_URL=%s\n' \
  "postgresql://scia:${PGPW}@postgres.scia-infra.svc.cluster.local:5432/scia")
unset PGPW
```

## 3. Volumes and the patient database

```sh
kubectl apply -f k8s/volumes.yaml
kubectl apply -f k8s/job-build-db.yaml
kubectl wait --for=condition=complete job/scia-build-db -n scia --timeout=120s
kubectl logs job/scia-build-db -n scia          # Built /app/patients/scia.db: ...
```

## 4. The web app

```sh
kubectl apply -f k8s/deployment.yaml -f k8s/service.yaml
kubectl rollout status deployment/scia-web -n scia
kubectl port-forward -n scia service/scia-web 8000:8000
```

Then open http://localhost:8000.

## The kill switch

Since P02 the kill switch is one row in Postgres, read on every tool call by every pod:

```sh
kubectl exec -n scia deploy/scia-web -- /app/.venv/bin/python scripts/kill_switch.py run
kubectl exec -n scia deploy/scia-web -- /app/.venv/bin/python scripts/kill_switch.py stop
kubectl exec -n scia deploy/scia-web -- /app/.venv/bin/python scripts/kill_switch.py show
```

A new database starts at `stop`. Anything but `run`, or a database that can't be reached, stops every tool call. Before P02 it was a ConfigMap, and a change took 42 to 81 s to reach the pod ([E6 devlog](../docs/devlog/2026-12-05-container-e6-timing.md)).

## Changing the config

```sh
kubectl create configmap scia-config -n scia \
  --from-file=config/rules.yaml --from-file=config/models.yaml \
  --from-file=config/use_cases.yaml --from-file=config/about.yaml \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl rollout restart deployment/scia-web -n scia    # the files are read once, at start-up
```

## Rebuilding the patient database

`build_db` deletes and rewrites `scia.db`, so the web app must not be running:

```sh
kubectl scale deployment/scia-web -n scia --replicas=0
kubectl delete job scia-build-db -n scia
kubectl apply -f k8s/job-build-db.yaml
kubectl wait --for=condition=complete job/scia-build-db -n scia --timeout=120s
kubectl scale deployment/scia-web -n scia --replicas=1
```

## Removing it all

```sh
kubectl delete namespace scia      # deletes the volumes too: the audit log goes with them
```

## Supporting services: Postgres, Temporal, the collector and Jaeger

Spec: [cluster services](../docs/specs/cluster-services.md). They live in their own namespace, `scia-infra`. Colima needs 4 CPUs and 8 GiB for them and SCIA together: `colima stop && colima start --cpu 4 --memory 8 --kubernetes`.

```sh
kubectl apply -f k8s/infra/namespace.yaml
kubectl create secret generic scia-postgres -n scia-infra \
  --from-literal=POSTGRES_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
kubectl apply -f k8s/infra/
kubectl get pods -n scia-infra             # postgres-0, temporal, otel-collector, jaeger: all 1/1
```

Check each one answers:

```sh
kubectl exec -n scia-infra postgres-0 -- psql -U scia -d scia -tAc "select version()"
kubectl exec -n scia-infra deploy/temporal -- temporal operator namespace list --address 127.0.0.1:7233
```

Reach the web UIs from the laptop, one terminal each:

```sh
kubectl port-forward -n scia-infra svc/temporal 8233:8233     # Temporal UI: http://localhost:8233
kubectl port-forward -n scia-infra svc/jaeger 16686:16686     # Jaeger UI:   http://localhost:16686
```

Inside the cluster: Postgres is `postgres.scia-infra.svc.cluster.local:5432` (user and database `scia`), Temporal is `temporal.scia-infra.svc.cluster.local:7233`, and the collector takes OTLP on `otel-collector.scia-infra.svc.cluster.local:4317` (gRPC) and `:4318` (HTTP).

Jaeger keeps traces in memory, so they go when its pod restarts. The Temporal dev server keeps its history in a SQLite file on its volume. Both are laptop choices: Temporal moves to its own machine later (D10).

To remove them: `kubectl delete namespace scia-infra`. That deletes the Postgres data too.

## Triage workers (P04)

Spec: [scm-triage-workflow](../docs/specs/scm-triage-workflow.md). Two Deployments in `scia`: `scia-clinical` (the workflows, database, check and notify steps) and `scia-llm` (model calls, 2 pods, 5 at once each). Both use the `scia:dev` image and the fake model.

```bash
# The payload codec key: 32 random bytes. Never printed, never in git.
kubectl create secret generic scia-codec -n scia \
  --from-literal=SCIA_CODEC_KEY="$(python3 -c 'import os,base64;print(base64.b64encode(os.urandom(32)).decode())')"

# Search attributes, once per Temporal database (kept on the temporal-data volume).
# The dev server's --search-attribute flags did not register them here; this does.
kubectl exec -n scia-infra deploy/temporal -- temporal operator search-attribute create \
  --address 127.0.0.1:7233 --name CaseId --type Keyword --name Department --type Keyword \
  --name TriageLabel --type Keyword --name ReviewStatus --type Keyword \
  --name EscalationLevel --type Int

kubectl apply -f k8s/workers.yaml
```

A nightly run of 20 cases from the laptop, through port-forwards (keys read into shell variables, not printed):

```bash
kubectl port-forward -n scia-infra svc/temporal 7233:7233 &
kubectl port-forward -n scia-infra svc/postgres 55432:5432 &
export SCIA_CODEC_KEY="$(kubectl get secret -n scia scia-codec -o jsonpath='{.data.SCIA_CODEC_KEY}' | base64 -d)"
PW="$(kubectl get secret -n scia-infra scia-postgres -o jsonpath='{.data.POSTGRES_PASSWORD}' | base64 -d)"
export SCIA_DATABASE_URL="postgresql://scia:${PW}@127.0.0.1:55432/scia"
uv run python scripts/triage_run.py --cases 20 --tag r1- --review-half --search-attributes
```

To read a case's history in clear, for debugging on the laptop only: `uv run python scripts/decode_history.py <workflow ID>`. It fetches the history with the codec key from the environment and prints the decoded payloads. Never paste its output into an issue or a log.

### Finding every trace for one case (P06)

Spec: [triage-telemetry](../docs/specs/triage-telemetry.md). Every SCIA span carries `scia.workflow_id`, which is `<tag>triage-<case ID>`. In the Jaeger UI (`kubectl port-forward -n scia-infra svc/jaeger 16686:16686`, then http://localhost:16686), pick service `scia-worker-scia-clinical` or `scia-worker-scia-llm` and search Tags for `scia.workflow_id=r7-triage-SCM-004`. The nightly start is one trace, and each review Update is another. The search finds both.

From a script, Jaeger v2 answers on `/api/v3/traces` (not `/api/traces`): `query.service_name`, `query.start_time_min`, `query.start_time_max` (RFC 3339) and `query.attributes={"scia.workflow_id": "..."}`. Worker logs are JSON lines with `case_id`, `workflow_id` and `trace_id`: `kubectl logs -n scia -l app.kubernetes.io/name=scia-llm | grep '"SCM-004"'`.

### Deploying new workflow code (worker versioning, P07)

`scia-clinical` runs with `SCIA_BUILD_ID` (`v1` in git) and Temporal's worker versioning, `PINNED`: each case stays on the build it started on. The model workers (`scia-llm`) are not versioned; Activities need no pinning. Once per Temporal database, after the first versioned worker has started, make its build current:

```bash
t() { kubectl exec -n scia-infra deploy/temporal -- temporal "$@" --address 127.0.0.1:7233; }
t worker deployment set-current-version --deployment-name scia-triage --build-id v1 --yes
t worker deployment describe --name scia-triage
```

To deploy new workflow code while cases wait:

1. Build the image with a new tag and give the new build a new ID.
2. Run it as a second Deployment beside the first (the drill `deploy-mid-wait` copies `scia-clinical` to `scia-clinical-next` with the new `SCIA_BUILD_ID`). Do not roll the first one: its pods serve the cases pinned to the old build.
3. When the new pods are ready, `t worker deployment set-current-version --deployment-name scia-triage --build-id <new> --yes`. New cases start on the new build.
4. When `t worker deployment describe --name scia-triage` shows the old version `drained`, remove the old Deployment.

A case's build is in its history: every `WorkflowTaskCompleted` event names the build that ran it. The simulator reads it there.

### Drills (P07)

Spec: [simulation](../docs/specs/simulation.md). The simulator runs on the laptop. It opens its own port-forwards (Temporal 17233, Postgres 15432, Jaeger 16686, the web app 18000) and restarts them when Temporal or Postgres restarts. It reads the codec key and the Postgres password from the Secrets into its own process only.

```bash
uv run scripts/simulate.py --scenario burst-20 --seed 7     # one scenario
uv run scripts/simulate.py --all --seed 7 --run-id m3a      # all 13
uv run scripts/sim_compare.py docs/devlog/sim-runs/m3a/report.json docs/devlog/sim-runs/m3b/report.json
```

During a run the workers have `SCIA_FAULTS=1` and `SCIA_FAKE_MODEL_DELAY_S=2`; the script sets them back to git's values at the end (`SCIA_FAULTS=0`, no delay) unless `--leave-drill-env`. A partition drill needs `colima ssh` with sudo: a NetworkPolicy alone does not cut a connection that is already open on k3s, so the drill also drops packets to Temporal in the pod's own network namespace. Keep the laptop awake and the lid open for the whole run: a sleep freezes the VM, and on wake every workflow timer fires at once. Set the Mac's Energy settings to keep it running when the display turns off. The script fails any scenario the host slept through (`host_stayed_awake`). To review a case yourself in the web page while the drill runs, pass `--human hosp-ortho-1` and log in as that hospitalist (`kubectl port-forward -n scia svc/scia-web 8000:8000`).
