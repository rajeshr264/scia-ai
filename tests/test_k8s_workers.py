"""P04 worker manifests (spec: docs/specs/scm-triage-workflow.md, rules 12 and 13)."""

from pathlib import Path

import pytest
import yaml

DOCS = {d["metadata"]["name"]: d for d in yaml.safe_load_all(
    (Path(__file__).resolve().parent.parent / "k8s" / "workers.yaml").read_text())}


def env_of(name: str) -> dict[str, dict]:
    container = DOCS[name]["spec"]["template"]["spec"]["containers"][0]
    return {e["name"]: e for e in container["env"]}


@pytest.mark.parametrize("name", ["scia-clinical", "scia-llm"])
def test_worker_runs_its_queue_locked_down(name):
    spec = DOCS[name]["spec"]["template"]["spec"]
    container = spec["containers"][0]
    assert container["command"][-1] == name
    assert spec["securityContext"]["runAsNonRoot"] is True
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]
    assert spec["automountServiceAccountToken"] is False


@pytest.mark.parametrize("name", ["scia-clinical", "scia-llm"])
def test_codec_key_and_database_come_from_secrets_and_model_is_fake(name):
    env = env_of(name)
    assert env["SCIA_CODEC_KEY"]["valueFrom"]["secretKeyRef"]["name"] == "scia-codec"
    assert env["SCIA_DATABASE_URL"]["valueFrom"]["secretKeyRef"]["name"] == "scia-database"
    assert env["SCIA_FAKE_MODEL"]["value"] == "on"
    assert not any("value" in e for n, e in env.items() if "KEY" in n or "URL" in n)


def test_model_slots_across_llm_pods_stay_under_twenty():
    slots = int(env_of("scia-llm")["SCIA_LLM_MAX_CONCURRENT"]["value"])
    assert DOCS["scia-llm"]["spec"]["replicas"] == 2
    assert slots * DOCS["scia-llm"]["spec"]["replicas"] <= 20


def test_only_the_llm_worker_gets_the_model_key():
    assert "ANTHROPIC_API_KEY" in env_of("scia-llm")
    assert "ANTHROPIC_API_KEY" not in env_of("scia-clinical")


@pytest.mark.parametrize("name", ["scia-clinical", "scia-llm"])
def test_workers_send_spans_to_the_collector(name):
    endpoint = env_of(name)["SCIA_OTLP_ENDPOINT"]["value"]
    assert endpoint == "http://otel-collector.scia-infra.svc.cluster.local:4318"
