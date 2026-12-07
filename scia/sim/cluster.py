"""What the simulator does to the laptop cluster (simulation spec rule 5): SIGKILL a pod's
container, stop and start Temporal or Postgres, cut a pod's network with a NetworkPolicy,
and deploy a second build of the workflow code. Shell calls to kubectl and docker only.

Crashes are always `docker kill --signal=KILL` on the container: `kubectl delete pod`, even
forced, lets the worker drain (trap found in P04)."""

import json
import subprocess
import time
from datetime import UTC, datetime
from typing import Any

APP_NS = "scia"
INFRA_NS = "scia-infra"
PARTITION_LABEL = "sim-partition"
PARTITION_POLICY = "sim-partition"
DEPLOYMENT_NAME = "scia-triage"
NEXT_CLINICAL = "scia-clinical-next"
WORKER_LABEL = "app.kubernetes.io/name"


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def run(*args: str, stdin: str | None = None, check: bool = True) -> str:
    done = subprocess.run(list(args), input=stdin, capture_output=True, text=True,
                          check=False, timeout=180)
    if check and done.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:4])}... failed: {done.stderr.strip()[:300]}")
    return done.stdout


def kubectl(*args: str, stdin: str | None = None, check: bool = True) -> str:
    return run("kubectl", *args, stdin=stdin, check=check)


def pods(app: str, ns: str = APP_NS) -> list[str]:
    out = kubectl("get", "pods", "-n", ns, "-l", f"{WORKER_LABEL}={app}",
                  "--field-selector=status.phase=Running", "-o", "name")
    return sorted(line.removeprefix("pod/") for line in out.split())


def container_id(pod: str, ns: str = APP_NS) -> str:
    raw = kubectl("get", "pod", pod, "-n", ns, "-o",
                  "jsonpath={.status.containerStatuses[0].containerID}")
    return raw.split("://", 1)[-1]


def sigkill(pod: str, ns: str = APP_NS) -> str:
    """SIGKILL the pod's container (a real crash, no drain). Returns the time it was sent."""
    cid = container_id(pod, ns)
    at = now()
    run("docker", "kill", "--signal=KILL", cid)
    return at


def restarts(pod: str, ns: str = APP_NS) -> int:
    raw = kubectl("get", "pod", pod, "-n", ns, "-o",
                  "jsonpath={.status.containerStatuses[0].restartCount}", check=False)
    return int(raw or 0)


def wait_ready(app: str, ns: str, want: int, timeout_s: float = 240) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        out = kubectl("get", "pods", "-n", ns, "-l", f"{WORKER_LABEL}={app}", "-o", "json",
                      check=False)
        items = json.loads(out or "{}").get("items", [])
        ready = [p for p in items if p.get("metadata", {}).get("deletionTimestamp") is None
                 and all(c.get("ready") for c in p.get("status", {}).get(
                     "containerStatuses", [{"ready": False}]))]
        if len(ready) == want and len(items) == want:
            return
        time.sleep(2)
    raise TimeoutError(f"{app} in {ns} not at {want} ready pods after {timeout_s} s")


def scale(kind: str, name: str, ns: str, replicas: int) -> str:
    at = now()
    kubectl("scale", f"{kind}/{name}", "-n", ns, f"--replicas={replicas}")
    return at


def set_env(deployment: str, env: dict[str, str], ns: str = APP_NS) -> None:
    """Change env on a Deployment and wait for the rollout. Drill settings only."""
    kubectl("set", "env", f"deployment/{deployment}", "-n", ns,
            *(f"{k}={v}" for k, v in env.items()))
    kubectl("rollout", "status", f"deployment/{deployment}", "-n", ns, "--timeout=240s")


def deployment_env(deployment: str, ns: str = APP_NS) -> dict[str, str]:
    spec = json.loads(kubectl("get", "deployment", deployment, "-n", ns, "-o", "json"))
    env = spec["spec"]["template"]["spec"]["containers"][0].get("env", [])
    return {e["name"]: e["value"] for e in env if "value" in e}  # never secret values


# --- network partition --------------------------------------------------------------------

def partition_policy() -> dict[str, Any]:
    """Egress for labeled pods: DNS, Postgres and the collector only. Temporal is not
    listed, so a labeled worker cannot reach it (deny by default)."""
    infra = {"kubernetes.io/metadata.name": INFRA_NS}
    return {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": PARTITION_POLICY, "namespace": APP_NS},
        "spec": {
            "podSelector": {"matchLabels": {PARTITION_LABEL: "on"}},
            "policyTypes": ["Egress"],
            "egress": [
                {"to": [{"namespaceSelector": {}, "podSelector": {
                    "matchLabels": {"k8s-app": "kube-dns"}}}],
                 "ports": [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}]},
                {"to": [{"namespaceSelector": {"matchLabels": infra}, "podSelector": {
                    "matchLabels": {WORKER_LABEL: "postgres"}}}]},
                {"to": [{"namespaceSelector": {"matchLabels": infra}, "podSelector": {
                    "matchLabels": {WORKER_LABEL: "otel-collector"}}}]},
            ],
        },
    }


def temporal_ips() -> list[str]:
    svc = kubectl("get", "svc", "-n", INFRA_NS, "temporal", "-o", "jsonpath={.spec.clusterIP}")
    pod = kubectl("get", "pod", "-n", INFRA_NS, "-l", f"{WORKER_LABEL}=temporal", "-o",
                  "jsonpath={.items[0].status.podIP}")
    return [ip for ip in (svc.strip(), pod.strip()) if ip]


def _pod_netns_iptables(pod: str, *rule: str, check: bool = True) -> None:
    """iptables in the pod's own network namespace, from the Colima VM."""
    pid = run("docker", "inspect", "-f", "{{.State.Pid}}", container_id(pod)).strip()
    run("colima", "ssh", "--", "sudo", "nsenter", "-t", pid, "-n", "iptables", "-w", *rule,
        check=check)


def partition(pod: str) -> str:
    """Cut the pod off from Temporal. The NetworkPolicy blocks new connections; on k3s its
    policy chains accept packets of a connection already open (conntrack ESTABLISHED), so a
    DROP rule in the pod's own network namespace also cuts the open gRPC connection (trap
    found in P07)."""
    at = now()
    kubectl("apply", "-f", "-", stdin=json.dumps(partition_policy()))
    kubectl("label", "pod", pod, "-n", APP_NS, f"{PARTITION_LABEL}=on", "--overwrite")
    for ip in temporal_ips():
        _pod_netns_iptables(pod, "-I", "OUTPUT", "-d", ip, "-j", "DROP")
    return at


def heal(pod: str) -> str:
    at = now()
    if pod:
        for ip in temporal_ips():
            _pod_netns_iptables(pod, "-D", "OUTPUT", "-d", ip, "-j", "DROP", check=False)
    kubectl("delete", "networkpolicy", PARTITION_POLICY, "-n", APP_NS, "--ignore-not-found")
    if pod:
        kubectl("label", "pod", pod, "-n", APP_NS, f"{PARTITION_LABEL}-", check=False)
    return at


# --- worker versioning --------------------------------------------------------------------

def temporal(*args: str, check: bool = True) -> str:
    return kubectl("exec", "-n", INFRA_NS, "deploy/temporal", "--", "temporal", *args,
                   "--address", "127.0.0.1:7233", check=check)


def set_current_version(build_id: str) -> None:
    temporal("worker", "deployment", "set-current-version", "--deployment-name",
             DEPLOYMENT_NAME, "--build-id", build_id, "--yes")


def current_version() -> str:
    out = temporal("worker", "deployment", "describe", "--name", DEPLOYMENT_NAME, "-o", "json")
    data = json.loads(out)
    info = data.get("routingConfig", {}) or {}
    return info.get("currentVersionBuildID") or info.get("currentVersionBuildId") or ""


def deploy_next(build_id: str) -> None:
    """A second clinical Deployment running the same image with a new build ID. The first
    keeps serving the cases pinned to its build until they close."""
    spec = json.loads(kubectl("get", "deployment", "scia-clinical", "-n", APP_NS, "-o",
                              "json"))
    for key in ("status", "metadata"):
        spec.pop(key)
    spec["metadata"] = {"name": NEXT_CLINICAL, "namespace": APP_NS,
                        "labels": {WORKER_LABEL: NEXT_CLINICAL,
                                   "app.kubernetes.io/part-of": "scia-triage"}}
    spec["spec"]["selector"] = {"matchLabels": {WORKER_LABEL: NEXT_CLINICAL}}
    template = spec["spec"]["template"]
    template["metadata"] = {"labels": {WORKER_LABEL: NEXT_CLINICAL,
                                       "app.kubernetes.io/part-of": "scia-triage"}}
    env = template["spec"]["containers"][0]["env"]
    for e in env:
        if e["name"] == "SCIA_BUILD_ID":
            e["value"] = build_id
    kubectl("apply", "-f", "-", stdin=json.dumps(spec))
    wait_ready(NEXT_CLINICAL, APP_NS, 1)


def remove_next() -> None:
    kubectl("delete", "deployment", NEXT_CLINICAL, "-n", APP_NS, "--ignore-not-found",
            "--wait=true")


def poller_seen(queue: str, pod: str) -> str:
    """When Temporal last saw this pod poll the queue (its own record), or ""."""
    out = temporal("task-queue", "describe", "--task-queue", queue, "-o", "json")
    for poller in json.loads(out).get("pollers", []):
        if poller.get("identity", "").endswith("@" + pod):
            stamp = poller.get("lastAccessTime", "")
            head, _, frac = stamp.rstrip("Z").partition(".")
            return f"{head}.{(frac + '000000')[:6]}Z" if head else ""
    return ""


def logs_since(app: str, since: str, ns: str = APP_NS) -> str:
    """Every container's log for the app since a time; the previous container too."""
    out = kubectl("logs", "-n", ns, "-l", f"{WORKER_LABEL}={app}", "--since-time", since,
                  "--tail=-1", "--max-log-requests=10", check=False)
    for pod in pods(app, ns):
        out += kubectl("logs", "-n", ns, pod, "--previous", "--since-time", since, check=False)
    return out
