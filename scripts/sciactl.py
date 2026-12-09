# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Bring SCIA up on k3s, show its state, or scale it down (docs/specs/chat-load-and-metrics.md,
Part A). It follows k8s/README.md step by step, and each step is safe to repeat.

    uv run scripts/sciactl.py up --target mac [--model fake|real]
    uv run scripts/sciactl.py status --target mac
    uv run scripts/sciactl.py down --target mac

Targets are in config/targets.yaml. Secrets this command makes (the Postgres password, the
codec key, the database URL) go to kubectl on stdin, never on the command line, and are
never printed. The API key Secret is the Developer's: if it is missing, the command stops
and names the runbook step."""

import argparse
import base64
import json
import os
import secrets
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import yaml

ROOT = Path(__file__).resolve().parent.parent
TARGETS_FILE = ROOT / "config" / "targets.yaml"
WEB_PORT = 18000
FORWARD = ("port-forward", "-n", "scia", "svc/scia-web", f"{WEB_PORT}:8000")
DEPLOYMENTS = ("scia-web", "scia-clinical", "scia-llm")
MODELS = {"fake": "on", "real": "off"}  # --model -> SCIA_FAKE_MODEL on the web pods
PYTHON = "/app/.venv/bin/python"
SEARCH_ATTRIBUTES = ("--name", "CaseId", "--type", "Keyword", "--name", "Department",
                     "--type", "Keyword", "--name", "TriageLabel", "--type", "Keyword",
                     "--name", "ReviewStatus", "--type", "Keyword", "--name",
                     "EscalationLevel", "--type", "Int")


class CommandFailed(RuntimeError):
    """A command exited non-zero. The message holds its stderr, never its stdin."""


class Shell(Protocol):
    def run(self, *args: str, stdin: str | None = None, check: bool = True) -> str: ...
    def start(self, *args: str) -> int: ...
    def stream(self, *args: str) -> int: ...


class RealShell:
    def run(self, *args: str, stdin: str | None = None, check: bool = True) -> str:
        done = subprocess.run(args, input=stdin, capture_output=True, text=True, check=False)
        if check and done.returncode != 0:
            raise CommandFailed(f"{args[0]} {args[1] if len(args) > 1 else ''}: "
                                f"{done.stderr.strip()[:300]}")
        return done.stdout

    def start(self, *args: str) -> int:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        return proc.pid

    def stream(self, *args: str) -> int:
        """Run and pass its output through as it comes (a load run's progress)."""
        return subprocess.run(args, check=False).returncode


@dataclass(frozen=True)
class Target:
    name: str
    context: str
    image_route: str
    max_users: int
    ready: bool
    colima: dict[str, int] | None = None
    missing: str = ""


def load_targets(path: Path = TARGETS_FILE) -> dict[str, Target]:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))["targets"]
    return {name: Target(name=name, context=t["context"], image_route=t["image_route"],
                         max_users=int(t.get("max_users") or 0), ready=bool(t.get("ready")),
                         colima=t.get("colima"), missing=t.get("missing", ""))
            for name, t in raw.items()}


class Kube:
    """kubectl with the target's context on every call."""

    def __init__(self, target: Target, shell: Shell) -> None:
        self.target, self.shell = target, shell

    def __call__(self, *args: str, stdin: str | None = None, check: bool = True) -> str:
        return self.shell.run("kubectl", "--context", self.target.context, *args,
                              stdin=stdin, check=check)

    def has_secret(self, ns: str, name: str) -> bool:
        try:
            self("get", "secret", name, "-n", ns, "-o", "name")
        except CommandFailed:
            return False
        return True

    def secret_value(self, ns: str, name: str, key: str) -> str:
        raw = self("get", "secret", name, "-n", ns, "-o", f"jsonpath={{.data.{key}}}")
        return base64.b64decode(raw).decode()

    def make_secret(self, ns: str, name: str, key: str, value: str) -> None:
        self("create", "secret", "generic", name, "-n", ns, "--from-env-file=/dev/stdin",
             stdin=f"{key}={value}\n")

    def kill_switch(self) -> str:
        out = self("-n", "scia", "exec", "deploy/scia-web", "--", PYTHON,
                   "scripts/kill_switch.py", "show", check=False)
        last = out.strip().splitlines()[-1] if out.strip() else ""
        try:
            return str(json.loads(last)["state"])  # kill_switch.py show: {"state": "..."}
        except (ValueError, KeyError, TypeError):
            return "unknown"

    def model(self) -> str:
        env = self("-n", "scia", "set", "env", "deployment/scia-web", "--list", check=False)
        return "fake" if "SCIA_FAKE_MODEL=on" in env else "real"


def ensure_secrets(kube: Kube) -> None:
    """The three Secrets this command may make, each only if missing."""
    if not kube.has_secret("scia-infra", "scia-postgres"):
        kube.make_secret("scia-infra", "scia-postgres", "POSTGRES_PASSWORD",
                         secrets.token_urlsafe(24))
        print("made Secret scia-infra/scia-postgres")
    if not kube.has_secret("scia", "scia-codec"):
        kube.make_secret("scia", "scia-codec", "SCIA_CODEC_KEY",
                         base64.b64encode(os.urandom(32)).decode())
        print("made Secret scia/scia-codec")
    if not kube.has_secret("scia", "scia-database"):
        password = kube.secret_value("scia-infra", "scia-postgres", "POSTGRES_PASSWORD")
        kube.make_secret("scia", "scia-database", "SCIA_DATABASE_URL",
                         f"postgresql://scia:{password}@postgres.scia-infra.svc.cluster.local"
                         ":5432/scia")
        print("made Secret scia/scia-database")


def up(target: Target, model: str, shell: Shell, root: Path = ROOT) -> int:
    if not target.ready:
        print(f"target {target.name} is not set up. {target.missing}")
        return 2
    os.chdir(root)
    kube = Kube(target, shell)
    if target.colima:
        try:
            shell.run("colima", "status")
        except CommandFailed:
            print("starting Colima with k3s ...")
            shell.run("colima", "start", "--cpu", str(target.colima["cpu"]), "--memory",
                      str(target.colima["memory"]), "--kubernetes")
    kube("apply", "-f", "k8s/infra/namespace.yaml")
    kube("apply", "-f", "k8s/namespace.yaml")
    if not kube.has_secret("scia", "scia-secrets"):
        print("Secret scia/scia-secrets is missing: it holds the API key, so you make it "
              "yourself. See k8s/README.md, section 2 (the Secret, with the real key, or "
              "with a dummy key for the fake model). Then run this again.")
        return 2
    if target.image_route == "colima-docker":
        print("building scia:dev ...")
        shell.run("docker", "build", "-t", "scia:dev", "-q", ".")
    ensure_secrets(kube)
    config = kube("create", "configmap", "scia-config", "-n", "scia",
                  "--from-file=config/rules.yaml", "--from-file=config/models.yaml",
                  "--from-file=config/use_cases.yaml",
                  "--from-file=config/about.yaml", "--dry-run=client", "-o", "yaml")
    kube("apply", "-f", "-", stdin=config)
    kube("apply", "-f", "k8s/infra/")
    kube("rollout", "status", "statefulset/postgres", "-n", "scia-infra", "--timeout=300s")
    kube("rollout", "status", "deployment/temporal", "-n", "scia-infra", "--timeout=300s")
    kube("-n", "scia-infra", "exec", "deploy/temporal", "--", "temporal", "operator",
         "search-attribute", "create", "--address", "127.0.0.1:7233", *SEARCH_ATTRIBUTES,
         check=False)  # once per Temporal database; an error means they exist
    kube("apply", "-f", "k8s/volumes.yaml")
    built = kube("get", "job", "scia-build-db", "-n", "scia", "-o",
                 "jsonpath={.status.succeeded}", check=False).strip()
    if built != "1":
        kube("apply", "-f", "k8s/job-build-db.yaml")
        kube("wait", "--for=condition=complete", "job/scia-build-db", "-n", "scia",
             "--timeout=180s")
    kube("apply", "-f", "k8s/deployment.yaml")
    kube("apply", "-f", "k8s/service.yaml")
    kube("apply", "-f", "k8s/workers.yaml")
    kube("-n", "scia", "set", "env", "deployment/scia-web", f"SCIA_FAKE_MODEL={MODELS[model]}")
    for name in DEPLOYMENTS:
        kube("rollout", "restart", f"deployment/{name}", "-n", "scia")
    for name in DEPLOYMENTS:
        kube("rollout", "status", f"deployment/{name}", "-n", "scia", "--timeout=300s")
    kube("-n", "scia-infra", "exec", "deploy/temporal", "--", "temporal", "worker",
         "deployment", "set-current-version", "--deployment-name", "scia-triage",
         "--build-id", "v1", "--yes", "--address", "127.0.0.1:7233", check=False)
    shell.run("pkill", "-f", " ".join(FORWARD), check=False)
    shell.start("kubectl", "--context", target.context, *FORWARD)
    print(f"SCIA is up on {target.name}: http://127.0.0.1:{WEB_PORT}")
    print(f"model: {model}; kill switch: {kube.kill_switch()}")
    return 0


def status(target: Target, shell: Shell) -> int:
    if not target.ready:
        print(f"target {target.name} is not set up. {target.missing}")
        return 2
    kube = Kube(target, shell)
    print(kube("get", "pods", "-n", "scia", check=False).rstrip())
    print(kube("get", "pods", "-n", "scia-infra", check=False).rstrip())
    print(f"model: {kube.model()}; kill switch: {kube.kill_switch()}")
    spent = kube("-n", "scia-infra", "exec", "postgres-0", "--", "psql", "-U", "scia", "-d",
                 "scia", "-tAc", "SELECT round(coalesce(sum(usd), 0)::numeric, 4) FROM spend "
                 "WHERE real AND day = to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD')",
                 check=False).strip()
    print(f"real spend today (UTC): ${spent or '?'} of the $5 daily cap")
    return 0


def down(target: Target, shell: Shell) -> int:
    if not target.ready:
        print(f"target {target.name} is not set up. {target.missing}")
        return 2
    kube = Kube(target, shell)
    shell.run("pkill", "-f", " ".join(FORWARD), check=False)
    for name in DEPLOYMENTS:
        kube("scale", f"deployment/{name}", "-n", "scia", "--replicas=0")
    print(f"SCIA is scaled to zero on {target.name}. Postgres, Temporal and the data stay.")
    return 0


def job_name(run_id: str) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in run_id.lower()).strip("-")
    return f"scia-chat-load-{slug}"[:63]


def load(target: Target, args: argparse.Namespace, shell: Shell, root: Path = ROOT) -> int:
    """Start a chat-load Job and follow it (Part B). Refuses what the rules forbid."""
    if not target.ready:
        print(f"target {target.name} is not set up. {target.missing}")
        return 2
    if args.users > target.max_users:
        print(f"{args.users} users is more than target {target.name} allows "
              f"({target.max_users}, config/targets.yaml).")
        return 2
    if args.model == "real" and not args.budget:
        print("a real-model run needs --budget in dollars (spec rule B3).")
        return 2
    kube = Kube(target, shell)
    running = kube.model()
    if running != args.model:
        print(f"the web pods run the {running} model. First: uv run scripts/sciactl.py up "
              f"--target {target.name} --model {args.model}")
        return 2
    state = kube.kill_switch()
    if state != "run":
        print(f"SCIA is paused (kill switch: {state}), so no question would be answered. "
              "Set it to run first (k8s/README.md, The kill switch).")
        return 2
    name = job_name(args.run_id)
    if kube("get", "job", name, "-n", "scia", "-o", "name", check=False).strip():
        print(f"run ID {args.run_id} was used already (Job {name}). Pick another.")
        return 2
    run_args = ["--run-id", args.run_id, "--users", str(args.users), "--minutes",
                f"{args.minutes:g}", "--model", args.model, "--seed", str(args.seed),
                "--target", target.name]
    if args.budget:
        run_args += ["--budget", f"{args.budget:g}"]
    template = (root / "k8s" / "job-chat-load.yaml").read_text(encoding="utf-8")
    job = template.replace("__NAME__", name).replace("__ARGS__", json.dumps(run_args))
    delay = yaml.safe_load((root / "config" / "chat_load.yaml").read_text(
        encoding="utf-8")).get("fake_model_delay_s", 0)
    if args.model == "fake" and delay:
        kube("-n", "scia", "set", "env", "deployment/scia-web",
             f"SCIA_FAKE_MODEL_DELAY_S={delay:g}")
        kube("rollout", "status", "deployment/scia-web", "-n", "scia", "--timeout=300s")
    try:
        kube("apply", "-f", "-", stdin=job)
        print(f"started {name}: {args.users} users for {args.minutes:g} minutes, "
              f"{args.model} model. Watch it in the web app: Metrics, run {args.run_id}.")
        kube("wait", "--for=condition=ready", "pod", "-l", f"job-name={name}", "-n", "scia",
             "--timeout=180s", check=False)
        shell.stream("kubectl", "--context", target.context, "-n", "scia", "logs", "-f",
                     f"job/{name}")
    finally:
        if args.model == "fake" and delay:
            kube("-n", "scia", "set", "env", "deployment/scia-web",
                 "SCIA_FAKE_MODEL_DELAY_S-")
    return 0


def main(argv: list[str] | None = None, shell: Shell | None = None) -> int:
    targets = load_targets()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("up", "status", "down", "load"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--target", choices=sorted(targets), default="mac")
        if name in ("up", "load"):
            cmd.add_argument("--model", choices=sorted(MODELS), default="fake")
        if name == "load":
            cmd.add_argument("--run-id",
                             default=f"L{datetime.now(UTC).strftime('%m%d%H%M')}")
            cmd.add_argument("--users", type=int, default=10)
            cmd.add_argument("--minutes", type=float, default=30)
            cmd.add_argument("--budget", type=float)
            cmd.add_argument("--seed", type=int, default=7)
    args = p.parse_args(argv)
    shell = shell or RealShell()
    target = targets[args.target]
    try:
        if args.command == "up":
            return up(target, args.model, shell)
        if args.command == "status":
            return status(target, shell)
        if args.command == "load":
            return load(target, args, shell)
        return down(target, shell)
    except CommandFailed as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
