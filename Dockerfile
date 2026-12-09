# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
#
# SCIA web app image. Spec: docs/specs/containerize-e2-dockerfile.md.
# Digests read from the registries on 2026-12-05. The python digest is the multi-arch
# index, so the same line builds arm64 (the laptop) and amd64.
# No patient database in the image: a build Job writes scia.db to its own volume.

# --- Build stage --------------------------------------------------------------------------
FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS build

COPY --from=ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d /uv /usr/local/bin/uv

# Use the image's own Python, compile bytecode now (the run stage can't write it),
# and copy files out of uv's cache so the venv stands alone.
ENV UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Packages first, from the lock file alone, so this layer is cached between code changes.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# Then the source. README.md is needed because pyproject.toml names it.
COPY README.md ./
COPY scia ./scia
COPY scripts ./scripts
COPY skills ./skills
COPY config/rules.yaml config/models.yaml config/use_cases.yaml config/about.yaml config/chat_load.yaml ./config/
COPY data/case_patients ./data/case_patients
COPY data/staff ./data/staff
# P04: the 200 synthetic triage cases (labels by construction). Read-only at run time.
COPY data/eval/scm_cases.jsonl ./data/eval/scm_cases.jsonl
RUN uv sync --frozen --no-dev

# The logging setup uvicorn loads with --log-config: every line JSON, on stdout.
RUN /app/.venv/bin/python -c \
    "import json; from scia.web.logs import log_config; print(json.dumps(log_config()))" \
    > /app/logging.json

# --- Run stage ----------------------------------------------------------------------------
FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604

COPY --from=build /app /app

# A fixed non-root user with no login shell. The mount folders are made here and owned
# by that user, so a new volume mounted on them takes the same owner.
RUN groupadd --gid 10001 scia \
    && useradd --uid 10001 --gid 10001 --no-create-home \
       --shell /usr/sbin/nologin scia \
    && mkdir -p /app/patients /app/state /app/run \
    && chown 10001:10001 /app/patients /app/state /app/run

# Paths (E1 change 1), LiteLLM (no price-list fetch, never debug logging), Python.
# HOME=/tmp: the user has no home, and /tmp is the only writable scratch space.
ENV SCIA_PATIENT_DB=/app/patients/scia.db \
    SCIA_CONFIG_DIR=/app/config \
    SCIA_RUN_STATE=/app/run/run_state \
    SCIA_DATA_DIR=/app/state \
    SCIA_SKILLS_DIR=/app/skills \
    LITELLM_LOCAL_MODEL_COST_MAP=True \
    LITELLM_LOG=WARNING \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONWARNINGS=ignore \
    HOME=/tmp

USER 10001:10001
WORKDIR /app
EXPOSE 8000

# The venv's uvicorn, not "uv run": uv would try to write on a read-only root filesystem.
CMD ["/app/.venv/bin/uvicorn", "scia.web.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--log-config", "/app/logging.json"]
