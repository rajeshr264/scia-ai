# Containers E2: first build and run of the image, 2026-12-05

The check from the [E2 spec](../specs/containerize-e2-dockerfile.md#the-check-that-proves-e2-works), run on the laptop. Every step passed.

- **Runtime:** Colima 0.10.3 with the `docker` CLI 29.10.1 (server 29.5.2), installed from Homebrew (spec question G1).
- **CPU type:** arm64. Python in the image: 3.14.10, `aarch64` (G2).
- **Image:** `scia:e2`, built from `python:3.14-slim` pinned by its multi-arch index digest, with uv 0.13.9. Size 700 MB.
- **No model call, no real key.** `ANTHROPIC_API_KEY` was the text `not-a-real-key`. `SCIA_TOKEN_SECRET` was a throwaway value, made in the shell and never printed or saved.

## Results

| Step | Command, in short | Result |
|---|---|---|
| 1 | `uv run pytest` | 1090 passed, 4 skipped |
| 2 | `docker build -t scia:e2 .` | Built. One warning, below. |
| 3 | Build Job by hand: `build_db.py` with `--read-only` and the `scia-patients` volume | `Built /app/patients/scia.db: 5 patients, 14 encounters, 23 observations, 10 conditions, 10 medications, 3 allergies, 8 staff, 8 care_team` |
| 4 | Web app with `--read-only`, `--tmpfs /tmp`, patients volume read-only, state volume read-write | Started in about one second |
| 5 | `GET /healthz` | 200 `{"status":"ok"}` |
| 5 | `GET /ready` | 200 `{"status":"ready"}` |
| 5 | `GET /ready`, started again without `ANTHROPIC_API_KEY` | 503 `{"status":"not_ready","failed":"api_key"}` |
| 5 | `GET /` | 200, `text/html`, the page |
| 5 | `id -u` in the container | `10001` |
| 5 | stdout and stderr | 8 lines on stdout, every one JSON. Nothing on stderr. No client address in the access lines. |
| 5 | Environment in the image | No name holding a key, secret, token or password |

Also seen:

- The three log databases were made on the state volume at start-up, owned by user 10001.
- Writing to the root filesystem fails, as it should: `touch: cannot touch '/app/x': Read-only file system`.
- LiteLLM started with no outbound fetch to complain about (`LITELLM_LOCAL_MODEL_COST_MAP=True`), and nothing needed `$HOME` during start-up and the probes.

## Warning in the build

`useradd warning: scia's uid 10001 is greater than SYS_UID_MAX 999`. The `--system` flag expects an ID under 1000. The user is made as asked and everything works.

**Fixed the same day:** `--system` dropped from `groupadd` and `useradd`. The rebuild has no warning, and the whole check was run again on it with the same results: build Job, `/healthz` 200, `/ready` 200, `/ready` 503 `api_key` without the key, the page, user 10001, 8 JSON lines on stdout, nothing on stderr.

## Not checked here

- A question through `/api/ask`. It would call the model. That is the paid timing run (E6), approved separately.
- The kill switch. No `run_state` was mounted, so every call would be denied with `stopped`. E3 mounts it.
- amd64. The cluster's CPU type is decided in E3.
