# Containers, Phase 1, E2: the Dockerfile

- **Status:** Approved by the Developer on 2026-12-05, with the default answer to every open question (G1 to G5). Built on 2026-12-05: the check below passed on the laptop (arm64, Colima). Results: [devlog, 2026-12-05](../devlog/2026-12-05-container-e2-first-run.md).
- **Drafted:** 2026-12-05, by Claude, from `main` at eafb686 (E1 merged).
- **Builds on:** [containers Phase 1, section E2](containerize-phase1.md#e2-dockerfile), approved on 2026-12-04. This spec turns that section into files, and adds what a read of the code found since.

## What the read found

1. **No container runtime on the laptop.** `docker` and `podman` are not installed. Nothing can be built or run until one is (question G1).
2. **The laptop is arm64** (Apple silicon). Phase 1 question F7 defaults to linux/amd64 only. Building amd64 on this laptop needs emulation (question G2).
3. **`build_db.py` writes to a fixed path.** `DB_PATH = ROOT / "data" / "scia.db"` (`scripts/build_db.py:20`). In the image the root filesystem is read-only, and the build Job must write to the `scia-patients` volume at `/app/patients/`. So the script needs to take its output path from `SCIA_PATIENT_DB`, the same variable the web app reads (E1 change 1). This is the one Python change in E2.
4. **The command can't be `uv run`.** `uv run` checks and syncs the environment first, which writes to disk and fails on a read-only root filesystem. In the image, `uv` is used at build time only, and the command calls `/app/.venv/bin/uvicorn` directly. CLAUDE.md's "use `uv run`" still holds for every command on the laptop.
5. **The project installs in editable mode** (uv's default), so `REPO_ROOT` (`scia/web/app.py:52`) is `/app` and `index.html` is found under `/app/scia/web/static/`. All five path variables are set in the image, so `REPO_ROOT` only matters for `index.html`.
6. **The non-root user has no home folder.** LiteLLM and its packages may write small caches under `$HOME`. `HOME=/tmp` sends them to the `emptyDir`. Checked on the first run.

## Files

| File | New or changed | Who writes it |
|---|---|---|
| `Dockerfile` | New | Claude, then the Developer reviews the diff (G3) |
| `.dockerignore` | New | Claude, then the Developer reviews the diff (G3) |
| `scripts/build_db.py` | Changed: change 1 below | The Developer, from hints |
| `tests/test_build_db_env.py` | New | Claude |
| `tests/test_dockerfile.py` | New: reads `Dockerfile` and `.dockerignore` as text. Needs no container runtime, so it runs in CI. | Claude |

### Change 1: `build_db.py` takes its output path from the environment

- `scripts/build_db.py`: `db_path_from_env(environ: Mapping[str, str]) -> Path`. Returns `Path(environ["SCIA_PATIENT_DB"])` when that is set and not empty, else `DB_PATH`.
- `main()` calls `build_db(CSV_DIR, db_path_from_env(os.environ), STAFF_DIR)`, makes the parent folder if it is missing, and prints the path it wrote.
- The CSV folders stay under `ROOT / "data"`: they ship in the image.

Rules, for the tests:

1. Unset or empty `SCIA_PATIENT_DB` gives `DB_PATH`, so the laptop works as today.
2. A set value gives exactly that path.
3. `main()` writes the database there, with every table, and nothing at `DB_PATH`.

### The Dockerfile

Rules, for `tests/test_dockerfile.py`:

1. **Two stages,** each `FROM` pinned by `@sha256:` digest: `python:3.14-slim` for both, and `ghcr.io/astral-sh/uv` at a pinned version for the `uv` binary (`COPY --from`). The digests are looked up when the file is written.
2. **No `pip`** anywhere in the file.
3. **Build stage:** copy `pyproject.toml`, `uv.lock` and `.python-version`, then `uv sync --frozen --no-dev --no-install-project` (the cached package layer). Then copy the source and run `uv sync --frozen --no-dev`. Then write `/app/logging.json` from `scia.web.logs.log_config()` with the venv's Python.
4. **Run stage:** copy `/app` from the build stage. Make `/app/patients`, `/app/state` and `/app/run`, owned by UID 10001, so a new volume mounted there takes that owner.
5. **Non-root:** a user with UID and GID 10001, no login shell, and `USER 10001` (a number, so Kubernetes can check `runAsNonRoot`).
6. **Environment:**
   - `SCIA_PATIENT_DB=/app/patients/scia.db`, `SCIA_CONFIG_DIR=/app/config`, `SCIA_RUN_STATE=/app/run/run_state`, `SCIA_DATA_DIR=/app/state`, `SCIA_SKILLS_DIR=/app/skills`
   - `LITELLM_LOCAL_MODEL_COST_MAP=True`, `LITELLM_LOG=WARNING`
   - `PYTHONUNBUFFERED=1`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONWARNINGS=ignore` (question G5), `HOME=/tmp`
7. **No secret in the file.** No `ENV` or `ARG` whose name holds `KEY`, `SECRET`, `TOKEN` or `PASSWORD`.
8. **`EXPOSE 8000`** and the command, in exec form: `/app/.venv/bin/uvicorn scia.web.app:create_app --factory --host 0.0.0.0 --port 8000 --log-config /app/logging.json`.
9. **No database file is copied in,** and no `git`, `jq` or dev packages are installed.

### `.dockerignore`

The list from Phase 1 E2: `.git`, `.venv`, `.env*`, `*.env`, `data/*.db*`, `.sessions/`, `.claude/`, `reports/`, `*.log`, `.pytest_cache`, `.ruff_cache`, `docs/screenshots/`, `tests/`. Added: `**/__pycache__`, `.DS_Store`. `tests/test_dockerfile.py` checks every entry is there.

## Out of scope

- The Kubernetes files, the build Job's YAML and the volumes (E3).
- Pushing the image to a registry, and building it in CI.
- The paid timing run (E6) and any model call. The check below makes none.
- Eval scripts in the image (F10), and a second CPU type unless G2 says so.
- A `run_state` file in the image. With none mounted, the guard denies every call (`stopped`), which is the safe default until E3 mounts the ConfigMap.

## The check that proves E2 works

On the laptop, with a container runtime (G1). No model call, no real key.

1. `uv run pytest` passes, including the two new test files.
2. `docker build -t scia:e2 .` succeeds.
3. The build Job, by hand: `docker run --rm --read-only -v scia-patients:/app/patients scia:e2 /app/.venv/bin/python scripts/build_db.py` prints `Built /app/patients/scia.db: ...` with the row counts.
4. The web app: `docker run --read-only --tmpfs /tmp -v scia-patients:/app/patients:ro -v scia-state:/app/state -e SCIA_TOKEN_SECRET=<throwaway> -e ANTHROPIC_API_KEY=not-a-real-key -p 8000:8000 scia:e2`.
5. Then:
   - `curl localhost:8000/healthz` gives 200 `{"status":"ok"}`.
   - `curl localhost:8000/ready` gives 200 `{"status":"ready"}`. Started again without `ANTHROPIC_API_KEY`: 503 `{"status":"not_ready","failed":"api_key"}`.
   - `curl localhost:8000/` returns the page.
   - `docker exec <container> id -u` prints `10001`.
   - Every line the container writes to stdout parses as JSON, and nothing is on stderr.
   - `docker image inspect scia:e2` shows no secret in the environment.

The results go in a devlog entry with the date, the runtime and the CPU type.

## Open questions

Each has a default, marked **(default)**. *Answered 2026-12-05: the Developer chose the default for all five.*

1. **G1. Which container runtime on the laptop?** **Colima, with the `docker` command line, from Homebrew (default):** free and open source / Docker Desktop / OrbStack / Podman.
2. **G2. Which CPU type for the image?** **arm64 for the laptop check now; the cluster's type is decided in E3, when the cluster is known (default)** / linux/amd64 only, as F7's default, built under emulation / both, with `docker buildx`.
3. **G3. Who writes `Dockerfile` and `.dockerignore`?** They are not Python, so commented snippets to uncomment would confuse more than help. **Claude writes them after the tests fail for the right reason, and the Developer reviews the diff (default)** / snippets, as for Python.
4. **G4. How is the `build_db.py` output path given?** **The `SCIA_PATIENT_DB` variable, the same one the web app reads (default)** / a `--out` argument.
5. **G5. Python warnings (Phase 1 F11).** **`PYTHONWARNINGS=ignore`, since a warning can print a value (default)** / route them through logging into the JSON lines.
