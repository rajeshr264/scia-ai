# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""scripts/sciactl.py: one command to bring SCIA up on k3s. Spec:
docs/specs/chat-load-and-metrics.md, Part A. kubectl, docker and colima are replaced by a
recorder; nothing here touches a real cluster."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
TARGETS = ROOT / "config" / "targets.yaml"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sciactl", ROOT / "scripts" / "sciactl.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cli = load_script()


class Recorder:
    """Stands in for the shell. `missing` names Secrets that don't exist yet; `colima_up`
    says whether Colima is running. Every call is kept, with its stdin."""

    def __init__(self, missing: set[str] = frozenset(), colima_up: bool = True,
                 kill: str = "stop", model: str = "on") -> None:
        self.calls: list[tuple[tuple[str, ...], str | None]] = []
        self.kill = kill
        self.model = model
        self.streamed: list[tuple[str, ...]] = []
        self.missing = set(missing)
        self.colima_up = colima_up
        self.background: list[tuple[str, ...]] = []

    def run(self, *args: str, stdin: str | None = None, check: bool = True) -> str:
        self.calls.append((args, stdin))
        if args[:2] == ("colima", "status"):
            if not self.colima_up:
                raise cli.CommandFailed("colima is not running")
            return "colima is running"
        if "create" in args and "secret" in args:
            self.missing.discard(args[args.index("generic") + 1])  # it exists now
            return ""
        if "get" in args and "secret" in args:
            name = args[args.index("secret") + 1]
            if name in self.missing:
                raise cli.CommandFailed(f"secrets \"{name}\" not found")
            return "c2VjcmV0LXZhbHVl"  # base64 of a value the test never expects to see
        if "env" in args and "--list" in args:
            return f"SCIA_FAKE_MODEL={self.model}\n"
        if args[-2:] == ("scripts/kill_switch.py", "show"):
            return json.dumps({"state": self.kill}) + "\n"
        return ""

    def start(self, *args: str) -> int:
        self.background.append(args)
        return 4242

    def stream(self, *args: str) -> int:
        self.streamed.append(args)
        return 0

    def commands(self) -> list[str]:
        return [" ".join(a) for a, _ in self.calls]


@pytest.fixture
def targets():
    return cli.load_targets(TARGETS)


def up(targets, shell, target="mac", model="fake", capsys=None):
    return cli.up(targets[target], model, shell, ROOT)


# --- targets -----------------------------------------------------------------------------


def test_targets_load_mac_and_proxmox(targets):
    assert set(targets) == {"mac", "proxmox"}
    assert targets["mac"].context == "colima"
    assert targets["mac"].ready and not targets["proxmox"].ready
    assert targets["mac"].max_users == 20


def test_proxmox_is_refused_until_it_is_set_up(targets, capsys):
    shell = Recorder()
    assert up(targets, shell, target="proxmox") == 2
    assert "Part D" in capsys.readouterr().out
    assert shell.calls == []


# --- up ----------------------------------------------------------------------------------


def test_up_starts_colima_only_when_it_is_stopped(targets):
    stopped = Recorder(colima_up=False)
    assert up(targets, stopped) == 0
    assert "colima start --cpu 4 --memory 8 --kubernetes" in stopped.commands()
    running = Recorder()
    assert up(targets, running) == 0
    assert not any(c.startswith("colima start") for c in running.commands())


def test_every_kubectl_call_names_the_targets_context(targets):
    shell = Recorder()
    up(targets, shell)
    kubectl = [a for a, _ in shell.calls if a[0] == "kubectl"]
    assert kubectl
    assert all(a[1:3] == ("--context", "colima") for a in kubectl)


def test_up_builds_the_image_and_applies_the_runbook(targets):
    shell = Recorder()
    up(targets, shell)
    joined = "\n".join(shell.commands())
    for piece in ("docker build -t scia:dev", "apply -f k8s/infra/namespace.yaml",
                  "apply -f k8s/namespace.yaml", "apply -f k8s/infra/",
                  "apply -f k8s/volumes.yaml", "apply -f k8s/deployment.yaml",
                  "apply -f k8s/service.yaml", "apply -f k8s/workers.yaml",
                  "--from-file=config/use_cases.yaml", "rollout status deployment/scia-web"):
        assert piece in joined, piece


def test_a_missing_api_key_secret_stops_up_with_the_runbook_command(targets, capsys):
    shell = Recorder(missing={"scia-secrets"})
    assert up(targets, shell) == 2
    out = capsys.readouterr().out
    assert "scia-secrets" in out and "k8s/README.md" in out
    assert not any("create secret generic scia-secrets" in c for c in shell.commands())


def test_made_secrets_go_through_stdin_never_the_command_line(targets, capsys):
    shell = Recorder(missing={"scia-postgres", "scia-codec", "scia-database"})
    assert up(targets, shell) == 0
    made = [(a, s) for a, s in shell.calls if "create" in a and "secret" in a]
    assert {a[a.index("generic") + 1] for a, _ in made} == {
        "scia-postgres", "scia-codec", "scia-database"}
    for args, stdin in made:
        assert "--from-env-file=/dev/stdin" in args
        assert stdin and "=" in stdin
        assert not any(stdin.split("=", 1)[1].strip() in a for a in args)
        assert stdin.split("=", 1)[1].strip() not in capsys.readouterr().out


@pytest.mark.parametrize(("model", "value"), [("fake", "on"), ("real", "off")])
def test_model_switch_sets_the_web_pods(targets, model, value):
    shell = Recorder()
    up(targets, shell, model=model)
    assert any(c.endswith(f"set env deployment/scia-web SCIA_FAKE_MODEL={value}")
               for c in shell.commands())


def test_up_forwards_the_web_app_and_prints_the_url(targets, capsys):
    shell = Recorder()
    up(targets, shell)
    assert shell.background == [("kubectl", "--context", "colima", "port-forward", "-n",
                                 "scia", "svc/scia-web", "18000:8000")]
    out = capsys.readouterr().out
    assert "http://127.0.0.1:18000" in out
    assert "kill switch: stop" in out


def test_an_unknown_model_is_refused(targets):
    with pytest.raises(SystemExit):
        cli.main(["up", "--target", "mac", "--model", "local"], shell=Recorder())


# --- status and down ---------------------------------------------------------------------


def test_status_reports_pods_kill_switch_and_model(targets, capsys):
    shell = Recorder()
    assert cli.status(targets["mac"], shell) == 0
    out = capsys.readouterr().out
    assert "kill switch: stop" in out and "model: fake" in out
    assert "c2VjcmV0LXZhbHVl" not in out


def test_down_stops_the_forward_and_scales_scia_to_zero(targets):
    shell = Recorder()
    assert cli.down(targets["mac"], shell) == 0
    joined = "\n".join(shell.commands())
    for name in ("scia-web", "scia-llm", "scia-clinical"):
        assert f"scale deployment/{name} -n scia --replicas=0" in joined
    assert "pkill -f port-forward -n scia svc/scia-web 18000:8000" in joined
    assert "delete" not in joined


def test_no_script_hides_the_scia_package():
    # A scripts/scia.py would be imported as `scia` by every script run from scripts/
    # (found on k3s, 2026-12-08: kill_switch.py stopped working in the pod).
    assert not (ROOT / "scripts" / "scia.py").exists()


# --- load (Part B) -----------------------------------------------------------------------


def load(targets, shell, *extra: str) -> int:
    return cli.main(["load", "--target", "mac", "--run-id", "L1", *extra], shell=shell)


def test_load_refuses_more_users_than_the_target_allows(targets, capsys):
    shell = Recorder(kill="run")
    assert load(targets, shell, "--users", "21") == 2
    assert "20" in capsys.readouterr().out


def test_load_refuses_when_the_web_pods_run_another_model(targets, capsys):
    shell = Recorder(kill="run", model="on")
    assert load(targets, shell, "--model", "real", "--budget", "1") == 2
    assert "sciactl.py up --target mac --model real" in capsys.readouterr().out


def test_a_real_load_needs_a_budget(targets, capsys):
    shell = Recorder(kill="run", model="off")
    assert load(targets, shell, "--model", "real") == 2
    assert "budget" in capsys.readouterr().out


def test_load_refuses_while_scia_is_paused(targets, capsys):
    shell = Recorder(kill="stop")
    assert load(targets, shell) == 2
    assert "kill switch" in capsys.readouterr().out


def test_load_applies_the_job_and_follows_it(targets):
    shell = Recorder(kill="run")
    assert load(targets, shell, "--users", "5", "--minutes", "3", "--seed", "9") == 0
    applied = [stdin for args, stdin in shell.calls if args[-3:] == ("apply", "-f", "-")]
    job = applied[-1]
    assert "name: scia-chat-load-l1" in job
    assert '"--run-id", "L1"' in job and '"--users", "5"' in job and '"--seed", "9"' in job
    assert "__" not in job
    assert shell.streamed and shell.streamed[0][-3:] == ("logs", "-f", "job/scia-chat-load-l1")


def test_a_fake_load_sets_the_fake_delay_and_puts_it_back(targets):
    shell = Recorder(kill="run")
    load(targets, shell)
    joined = shell.commands()
    on = [i for i, c in enumerate(joined) if "SCIA_FAKE_MODEL_DELAY_S=1.5" in c]
    off = [i for i, c in enumerate(joined) if c.endswith("SCIA_FAKE_MODEL_DELAY_S-")]
    assert on and off and on[0] < off[-1]
