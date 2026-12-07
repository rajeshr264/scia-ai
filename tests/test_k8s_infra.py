# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""P01: the supporting services in k8s/infra/, read as YAML. No cluster needed.

Spec: docs/specs/cluster-services.md. Each test names the rule it checks.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
INFRA = ROOT / "k8s" / "infra"
NAMESPACE = "scia-infra"
WORKLOADS = {"StatefulSet": {"postgres"}, "Deployment": {"temporal", "otel-collector", "jaeger"}}
PINNED = re.compile(r"^[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}$")


@pytest.fixture(scope="module")
def objects() -> list[dict[str, Any]]:
    assert INFRA.is_dir(), "k8s/infra/ is missing"
    found: list[dict[str, Any]] = []
    for path in sorted(INFRA.glob("*.yaml")):
        found += [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d]
    assert found
    return found


def workloads(objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [o for o in objects if o["kind"] in WORKLOADS]


def containers(objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for w in workloads(objects):
        spec = w["spec"]["template"]["spec"]
        out += spec.get("initContainers", []) + spec["containers"]
    return out


def test_rule1_the_four_workloads_exist(objects):
    for kind, names in WORKLOADS.items():
        assert {o["metadata"]["name"] for o in objects if o["kind"] == kind} == names


def test_rule1_everything_is_in_the_infra_namespace(objects):
    for o in objects:
        if o["kind"] == "Namespace":
            continue
        assert o["metadata"].get("namespace") == NAMESPACE, o["metadata"]["name"]


def test_rule1_the_namespace_enforces_restricted(objects):
    [ns] = [o for o in objects if o["kind"] == "Namespace"]
    assert ns["metadata"]["name"] == NAMESPACE
    assert ns["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] == "restricted"


def test_rule2_every_image_is_pinned_by_tag_and_digest(objects):
    for c in containers(objects):
        assert PINNED.match(c["image"]), c["image"]


def test_rule3_every_pod_runs_as_a_fixed_non_root_user(objects):
    for w in workloads(objects):
        pod = w["spec"]["template"]["spec"]["securityContext"]
        assert pod["runAsNonRoot"] is True
        assert isinstance(pod["runAsUser"], int) and pod["runAsUser"] > 0
        assert pod["seccompProfile"]["type"] == "RuntimeDefault"


def test_rule3_every_container_is_locked_down(objects):
    for c in containers(objects):
        sc = c["securityContext"]
        assert sc["allowPrivilegeEscalation"] is False, c["name"]
        assert sc["capabilities"]["drop"] == ["ALL"], c["name"]
        assert sc["readOnlyRootFilesystem"] is True, c["name"]


def test_rule4_every_container_has_requests_and_limits(objects):
    for c in containers(objects):
        res = c["resources"]
        assert res["requests"]["cpu"] and res["requests"]["memory"], c["name"]
        assert res["limits"]["memory"], c["name"]


def test_rule5_every_container_has_a_readiness_probe(objects):
    for w in workloads(objects):
        for c in w["spec"]["template"]["spec"]["containers"]:
            assert "readinessProbe" in c, c["name"]


def test_rule6_no_secret_object_is_in_git(objects):
    assert not [o for o in objects if o["kind"] == "Secret"]


def test_rule6_no_env_value_is_a_literal_secret(objects):
    for c in containers(objects):
        for env in c.get("env", []):
            if any(w in env["name"] for w in ("PASSWORD", "SECRET", "KEY", "TOKEN")):
                assert "value" not in env, env["name"]
                assert env["valueFrom"]["secretKeyRef"]["name"] == "scia-postgres"


def test_rule7_every_service_is_cluster_ip(objects):
    services = [o for o in objects if o["kind"] == "Service"]
    assert {s["metadata"]["name"] for s in services} == {
        "postgres", "temporal", "otel-collector", "jaeger"}
    for s in services:
        assert s["spec"].get("type", "ClusterIP") == "ClusterIP"
