# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E2: the Dockerfile and .dockerignore, read as text. No container runtime needed.

Spec: docs/specs/containerize-e2-dockerfile.md. Each test names the rule it checks.
"""

import json
import re
import shlex
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "Dockerfile"
DOCKERIGNORE = ROOT / ".dockerignore"
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
APP_UID = "10001"


def instructions(text: str) -> list[tuple[str, str]]:
    """(INSTRUCTION, arguments) pairs, with comments dropped and \\ continuations joined."""
    lines: list[str] = []
    current = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not current and (not line or line.startswith("#")):
            continue
        if line.endswith("\\"):
            current += line[:-1] + " "
            continue
        lines.append(current + line)
        current = ""
    if current:
        lines.append(current)
    pairs = []
    for line in lines:
        word, _, rest = line.partition(" ")
        pairs.append((word.upper(), rest.strip()))
    return pairs


def stages(pairs: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    """Split the instructions at each FROM. Each stage starts with its FROM."""
    result: list[list[tuple[str, str]]] = []
    for pair in pairs:
        if pair[0] == "FROM":
            result.append([])
        if result:
            result[-1].append(pair)
    return result


def env_of(stage: list[tuple[str, str]]) -> dict[str, str]:
    """Every ENV KEY=VALUE in a stage."""
    env: dict[str, str] = {}
    for word, args in stage:
        if word == "ENV":
            for item in shlex.split(args):
                key, _, value = item.partition("=")
                env[key] = value
    return env


@pytest.fixture(scope="module")
def pairs() -> list[tuple[str, str]]:
    assert DOCKERFILE.is_file(), "Dockerfile is missing at the repo root"
    return instructions(DOCKERFILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def run_stage(pairs) -> list[tuple[str, str]]:
    return stages(pairs)[-1]


# --- Rule 1: two stages, every image pinned by digest --------------------------------------


def test_two_stages_on_python_3_14_slim(pairs):
    froms = [args for word, args in pairs if word == "FROM"]
    assert len(froms) == 2
    for args in froms:
        image = args.split()[0]
        assert image.startswith("python:3.14-slim@sha256:"), image


def test_every_image_is_pinned_by_digest(pairs):
    images = [args.split()[0] for word, args in pairs if word == "FROM"]
    images += [
        match.group(1)
        for word, args in pairs
        if word == "COPY"
        for match in [re.search(r"--from=(\S+)", args)]
        if match and "/" in match.group(1)  # an image, not a stage name
    ]
    assert images
    for image in images:
        assert DIGEST.search(image), image


def test_uv_comes_from_the_official_image_at_a_pinned_version(pairs):
    sources = [
        re.search(r"--from=(\S+)", args).group(1)
        for word, args in pairs
        if word == "COPY" and "--from=ghcr.io/astral-sh/uv" in args
    ]
    assert len(sources) == 1
    assert re.match(r"ghcr\.io/astral-sh/uv:\d+\.\d+\.\d+@sha256:", sources[0]), sources[0]


# --- Rule 2: no pip ------------------------------------------------------------------------


def test_no_pip(pairs):
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert not re.search(r"\bpip3?\b", text)


# --- Rule 3: build stage -------------------------------------------------------------------


def test_packages_are_synced_before_the_source_is_copied(pairs):
    build = stages(pairs)[0]
    runs = [args for word, args in build if word == "RUN"]
    first = next(i for i, args in enumerate(runs) if "--no-install-project" in args)
    second = next(
        i for i, args in enumerate(runs) if "uv sync" in args and "--no-install-project" not in args
    )
    assert first < second
    for args in (runs[first], runs[second]):
        assert "--frozen" in args
        assert "--no-dev" in args


def test_lock_files_are_copied_before_the_first_sync(pairs):
    build = stages(pairs)[0]
    lock_copy = next(
        i for i, (word, args) in enumerate(build) if word == "COPY" and "uv.lock" in args
    )
    first_sync = next(
        i
        for i, (word, args) in enumerate(build)
        if word == "RUN" and "--no-install-project" in args
    )
    assert lock_copy < first_sync
    assert "pyproject.toml" in build[lock_copy][1]


def test_logging_json_is_written_from_log_config(pairs):
    build = stages(pairs)[0]
    runs = [args for word, args in build if word == "RUN"]
    assert any("log_config" in args and "/app/logging.json" in args for args in runs)


# --- Rule 4: state folders owned by the app user -------------------------------------------


def test_mount_folders_are_made_and_owned_by_the_app_user(run_stage):
    runs = " ".join(args for word, args in run_stage if word == "RUN")
    for folder in ("/app/patients", "/app/state", "/app/run"):
        assert folder in runs, folder
    assert re.search(rf"chown\s+(-R\s+)?{APP_UID}", runs)


def test_run_stage_copies_app_from_the_build_stage(run_stage):
    copies = [args for word, args in run_stage if word == "COPY" and "--from=" in args]
    assert any("/app" in args and "astral-sh" not in args for args in copies)


# --- Rule 5: non-root ----------------------------------------------------------------------


def test_runs_as_numeric_user_10001(run_stage):
    users = [args for word, args in run_stage if word == "USER"]
    assert users, "no USER in the run stage"
    assert users[-1] in (APP_UID, f"{APP_UID}:{APP_UID}")


def test_app_user_has_no_login_shell(run_stage):
    runs = " ".join(args for word, args in run_stage if word == "RUN")
    assert re.search(r"(useradd|adduser)\b", runs)
    assert APP_UID in runs
    assert "nologin" in runs


# --- Rule 6: environment -------------------------------------------------------------------


EXPECTED_ENV = {
    "SCIA_PATIENT_DB": "/app/patients/scia.db",
    "SCIA_CONFIG_DIR": "/app/config",
    "SCIA_RUN_STATE": "/app/run/run_state",
    "SCIA_DATA_DIR": "/app/state",
    "SCIA_SKILLS_DIR": "/app/skills",
    "LITELLM_LOCAL_MODEL_COST_MAP": "True",
    "LITELLM_LOG": "WARNING",
    "PYTHONUNBUFFERED": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONWARNINGS": "ignore",
    "HOME": "/tmp",
}


@pytest.mark.parametrize(("name", "value"), EXPECTED_ENV.items())
def test_run_stage_environment(run_stage, name, value):
    assert env_of(run_stage).get(name) == value


# --- Rule 7: no secret ---------------------------------------------------------------------


def test_no_secret_in_env_or_arg(pairs):
    names: list[str] = []
    for stage in stages(pairs):
        names += list(env_of(stage))
    names += [args.split("=")[0] for word, args in pairs if word == "ARG"]
    for name in names:
        for word in ("KEY", "SECRET", "TOKEN", "PASSWORD"):
            assert word not in name.upper(), name


# --- Rule 8: port and command --------------------------------------------------------------


def test_exposes_8000(run_stage):
    assert ("EXPOSE", "8000") in run_stage


def test_command_runs_uvicorn_from_the_venv(run_stage):
    commands = [args for word, args in run_stage if word == "CMD"]
    assert commands, "no CMD in the run stage"
    assert json.loads(commands[-1]) == [  # exec form: a JSON list, no shell
        "/app/.venv/bin/uvicorn",
        "scia.web.app:create_app",
        "--factory",
        "--host", "0.0.0.0",
        "--port", "8000",
        "--log-config", "/app/logging.json",
    ]


def test_no_entrypoint_or_uv_run(pairs):
    assert not [args for word, args in pairs if word == "ENTRYPOINT"]
    assert not [args for word, args in pairs if word in ("CMD", "RUN") and "uv run" in args]


# --- Rule 9: nothing that shouldn't be there ------------------------------------------------


def test_no_database_file_is_copied(pairs):
    for word, args in pairs:
        if word in ("COPY", "ADD"):
            assert ".db" not in args, args


def test_no_git_jq_or_dev_packages(pairs):
    runs = " ".join(args for word, args in pairs if word == "RUN")
    assert not re.search(r"install\b[^&;]*\b(git|jq)\b", runs)
    assert "--dev" not in runs.replace("--no-dev", "")
    assert "--group dev" not in runs


# --- .dockerignore -------------------------------------------------------------------------


IGNORED = (
    ".git", ".venv", ".env*", "*.env", "data/*.db*", ".sessions/", ".claude/", "reports/",
    "*.log", ".pytest_cache", ".ruff_cache", "docs/screenshots/", "tests/",
    "**/__pycache__", ".DS_Store",
)


@pytest.mark.parametrize("entry", IGNORED)
def test_dockerignore_lists(entry):
    assert DOCKERIGNORE.is_file(), ".dockerignore is missing at the repo root"
    lines = {line.strip() for line in DOCKERIGNORE.read_text(encoding="utf-8").splitlines()}
    assert entry in lines
