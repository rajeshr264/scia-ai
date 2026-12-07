# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E3: the Kubernetes files in k8s/, read as YAML. No cluster needed.

Spec: docs/specs/containerize-e3-kubernetes.md. Each test names the rule it checks.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
K8S = ROOT / "k8s"
NAMESPACE = "scia"
APP_UID = 10001
SECRET_WORDS = ("KEY", "SECRET", "TOKEN", "PASSWORD")


@pytest.fixture(scope="module")
def objects() -> list[dict[str, Any]]:
    """Every object in every k8s/*.yaml file."""
    assert K8S.is_dir(), "k8s/ is missing at the repo root"
    found: list[dict[str, Any]] = []
    for path in sorted(K8S.glob("*.yaml")):
        found += [doc for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")) if doc]
    assert found, "no YAML objects in k8s/"
    return found


def one(objects: list[dict[str, Any]], kind: str, name: str) -> dict[str, Any]:
    matches = [o for o in objects if o["kind"] == kind and o["metadata"]["name"] == name]
    assert len(matches) == 1, f"want one {kind} {name}, found {len(matches)}"
    return matches[0]


@pytest.fixture(scope="module")
def deployment(objects) -> dict[str, Any]:
    return one(objects, "Deployment", "scia-web")


@pytest.fixture(scope="module")
def job(objects) -> dict[str, Any]:
    return one(objects, "Job", "scia-build-db")


def pod_spec(workload: dict[str, Any]) -> dict[str, Any]:
    return workload["spec"]["template"]["spec"]


def container(workload: dict[str, Any]) -> dict[str, Any]:
    containers = pod_spec(workload)["containers"]
    assert len(containers) == 1
    return containers[0]


def mounts(workload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """mountPath -> {"mount": the volumeMount, "volume": the volume it names}."""
    volumes = {v["name"]: v for v in pod_spec(workload).get("volumes", [])}
    return {
        m["mountPath"]: {"mount": m, "volume": volumes[m["name"]]}
        for m in container(workload).get("volumeMounts", [])
    }


# --- Namespace ----------------------------------------------------------------------------


def test_namespace_enforces_restricted_pod_security(objects):
    ns = one(objects, "Namespace", NAMESPACE)
    labels = ns["metadata"].get("labels", {})
    assert labels.get("pod-security.kubernetes.io/enforce") == "restricted"


# --- Rule 11: every object in the namespace -----------------------------------------------


def test_every_object_is_in_the_scia_namespace(objects):
    for o in objects:
        if o["kind"] != "Namespace":
            assert o["metadata"].get("namespace") == NAMESPACE, o["metadata"]["name"]


# --- Volumes ------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["scia-patients", "scia-state"])
def test_claims_are_read_write_once(objects, name):
    claim = one(objects, "PersistentVolumeClaim", name)
    assert claim["spec"]["accessModes"] == ["ReadWriteOnce"]
    assert claim["spec"]["resources"]["requests"]["storage"]


# --- Rules 1 and 2: one copy, local image -------------------------------------------------


def test_two_replicas_rolled_one_at_a_time(deployment):
    """P02: state is in Postgres, so two copies run; an update never drops below two."""
    assert deployment["spec"]["replicas"] == 2
    assert deployment["spec"]["strategy"] == {
        "type": "RollingUpdate", "rollingUpdate": {"maxUnavailable": 0, "maxSurge": 1},
    }


@pytest.mark.parametrize("which", ["deployment", "job"])
def test_local_image_never_pulled(request, which):
    c = container(request.getfixturevalue(which))
    assert c["image"] == "scia:dev"
    assert c["imagePullPolicy"] == "Never"


# --- Rules 3, 4 and 9: pod security -------------------------------------------------------


@pytest.mark.parametrize("which", ["deployment", "job"])
def test_pod_runs_as_the_app_user(request, which):
    security = pod_spec(request.getfixturevalue(which))["securityContext"]
    assert security["runAsNonRoot"] is True
    assert security["runAsUser"] == APP_UID
    assert security["runAsGroup"] == APP_UID
    assert security["fsGroup"] == APP_UID
    assert security["seccompProfile"] == {"type": "RuntimeDefault"}


@pytest.mark.parametrize("which", ["deployment", "job"])
def test_container_is_locked_down(request, which):
    security = container(request.getfixturevalue(which))["securityContext"]
    assert security["readOnlyRootFilesystem"] is True
    assert security["allowPrivilegeEscalation"] is False
    assert security["capabilities"] == {"drop": ["ALL"]}


@pytest.mark.parametrize("which", ["deployment", "job"])
def test_no_service_account_token_or_service_links(request, which):
    spec = pod_spec(request.getfixturevalue(which))
    assert spec["automountServiceAccountToken"] is False
    assert spec["enableServiceLinks"] is False


# --- Rule 5: the web pod's mounts ---------------------------------------------------------


def test_web_mounts_exactly_the_three_paths(deployment):
    """P02: no state volume and no kill switch ConfigMap: both moved to Postgres."""
    assert set(mounts(deployment)) == {"/app/patients", "/app/config", "/tmp"}


def test_patients_volume_is_read_only_in_the_web_pod(deployment):
    m = mounts(deployment)["/app/patients"]
    assert m["mount"].get("readOnly") is True
    claim = m["volume"]["persistentVolumeClaim"]
    assert claim["claimName"] == "scia-patients"
    assert claim.get("readOnly") is True


def test_config_is_the_scia_config_configmap_read_only(deployment):
    m = mounts(deployment)["/app/config"]
    assert m["volume"]["configMap"]["name"] == "scia-config"
    assert m["mount"].get("readOnly") is True


def test_the_only_writable_path_is_tmp(deployment):
    """P02: no SQLite file is written at run time; the patients volume is read-only."""
    writable = {p for p, m in mounts(deployment).items() if not m["mount"].get("readOnly")}
    assert writable == {"/tmp"}


def test_database_url_comes_from_its_own_secret(deployment):
    env = {e["name"]: e for e in container(deployment).get("env", [])}
    ref = env["SCIA_DATABASE_URL"]["valueFrom"]["secretKeyRef"]
    assert ref == {"name": "scia-database", "key": "SCIA_DATABASE_URL"}


def test_tmp_is_a_small_empty_dir(deployment):
    volume = mounts(deployment)["/tmp"]["volume"]
    assert volume["emptyDir"]["sizeLimit"] == "64Mi"


# --- Rule 6: secrets by reference only ----------------------------------------------------


def test_key_and_token_secret_come_from_the_secret(deployment):
    env = {e["name"]: e for e in container(deployment).get("env", [])}
    for name in ("ANTHROPIC_API_KEY", "SCIA_TOKEN_SECRET"):
        ref = env[name]["valueFrom"]["secretKeyRef"]
        assert ref == {"name": "scia-secrets", "key": name}


@pytest.mark.parametrize("which", ["deployment", "job"])
def test_no_secret_like_name_has_a_value(request, which):
    for e in container(request.getfixturevalue(which)).get("env", []):
        if any(word in e["name"].upper() for word in SECRET_WORDS):
            assert "value" not in e, e["name"]


def test_fake_model_is_set_explicitly_and_on(deployment):
    env = {e["name"]: e for e in container(deployment).get("env", [])}
    assert env["SCIA_FAKE_MODEL"] == {"name": "SCIA_FAKE_MODEL", "value": "on"}


def test_path_variables_are_not_repeated(deployment):
    names = {e["name"] for e in container(deployment).get("env", [])}
    secrets = {"SCIA_TOKEN_SECRET", "SCIA_DATABASE_URL", "SCIA_FAKE_MODEL",
               "SCIA_TEMPORAL_ADDRESS", "SCIA_CODEC_KEY"}  # P07: the inbox's review Update
    assert not {n for n in names if n.startswith("SCIA_") and n not in secrets}


# --- Rule 7: probes -----------------------------------------------------------------------


def probe(deployment: dict[str, Any], kind: str) -> dict[str, Any]:
    return container(deployment)[kind]


def test_startup_probe(deployment):
    p = probe(deployment, "startupProbe")
    assert p["httpGet"]["path"] == "/healthz"
    assert p["periodSeconds"] == 2
    assert p["failureThreshold"] == 30


def test_liveness_probe(deployment):
    p = probe(deployment, "livenessProbe")
    assert p["httpGet"]["path"] == "/healthz"
    assert (p["periodSeconds"], p["timeoutSeconds"], p["failureThreshold"]) == (20, 2, 3)


def test_readiness_probe(deployment):
    p = probe(deployment, "readinessProbe")
    assert p["httpGet"]["path"] == "/ready"
    assert (p["periodSeconds"], p["timeoutSeconds"], p["failureThreshold"]) == (10, 2, 3)


def test_probes_use_the_container_port(deployment):
    ports = {p["containerPort"] for p in container(deployment)["ports"]}
    assert ports == {8000}
    for kind in ("startupProbe", "livenessProbe", "readinessProbe"):
        assert probe(deployment, kind)["httpGet"]["port"] in (8000, "http")


# --- Rule 8: resources --------------------------------------------------------------------


def test_requests_and_a_memory_limit(deployment):
    resources = container(deployment)["resources"]
    assert resources["requests"]["cpu"]
    assert resources["requests"]["memory"]
    assert resources["limits"]["memory"]


# --- Rules 9 and 10: the build Job ---------------------------------------------------------


def test_job_runs_build_db_from_the_venv(job):
    c = container(job)
    command = c.get("command", []) + c.get("args", [])
    assert command == ["/app/.venv/bin/python", "scripts/build_db.py"]


def test_job_never_restarts_in_place_and_retries_twice(job):
    assert pod_spec(job)["restartPolicy"] == "Never"
    assert job["spec"]["backoffLimit"] == 2


def test_job_mounts_only_patients_read_write_and_tmp(job):
    m = mounts(job)
    assert set(m) == {"/app/patients", "/tmp"}
    patients = m["/app/patients"]
    assert patients["volume"]["persistentVolumeClaim"]["claimName"] == "scia-patients"
    assert not patients["mount"].get("readOnly", False)
    assert not patients["volume"]["persistentVolumeClaim"].get("readOnly", False)


def test_job_gets_no_secret(job):
    text = yaml.safe_dump(job)
    assert "secretKeyRef" not in text
    assert "secretRef" not in text


# --- Service ------------------------------------------------------------------------------


def test_service_is_cluster_ip_on_8000(objects):
    service = one(objects, "Service", "scia-web")
    assert service["spec"].get("type", "ClusterIP") == "ClusterIP"
    assert [p["port"] for p in service["spec"]["ports"]] == [8000]
    assert service["spec"]["selector"] == (
        one(objects, "Deployment", "scia-web")["spec"]["selector"]["matchLabels"]
    )


# --- Rules 12 and 13: nothing that shouldn't be there --------------------------------------


def test_no_secret_object_in_git(objects):
    assert not [o for o in objects if o["kind"] == "Secret"]


def test_no_configmap_in_git(objects):
    """scia-config is made by command (H2). The kill switch is a Postgres row (P02)."""
    assert not [o for o in objects if o["kind"] == "ConfigMap"]


def test_no_host_access_privilege_or_node_port(objects):
    text = "\n".join(yaml.safe_dump(o) for o in objects)
    for word in ("hostPath", "hostNetwork", "hostPID", "privileged: true", "NodePort"):
        assert word not in text, word


# --- Runbook and .dockerignore -------------------------------------------------------------


def test_runbook_makes_the_database_secret_and_uses_the_kill_switch_script():
    runbook = K8S / "README.md"
    assert runbook.is_file(), "k8s/README.md is missing"
    text = runbook.read_text(encoding="utf-8")
    assert "kubectl create secret generic scia-database" in text
    assert "scripts/kill_switch.py stop" in text
    assert "scripts/kill_switch.py run" in text
    assert "kubectl create configmap scia-config" in text
    assert "kubectl create secret generic scia-secrets" in text
    assert "kubectl wait --for=condition=complete job/scia-build-db" in text


def test_dockerignore_leaves_k8s_out():
    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "k8s/" in {line.strip() for line in lines}
