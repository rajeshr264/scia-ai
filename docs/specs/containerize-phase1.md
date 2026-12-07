# Containers, Phase 1, step 1: inventory and draft spec

- **Status:** Approved by the Developer on 2026-12-04, with seven changes, all made below. E1 is built (2026-12-05): all five changes, with `uv run pytest` at 1039 passed, 4 skipped. E2 is built (2026-12-05), in its own spec, [containers E2](containerize-e2-dockerfile.md). E3 is built (2026-12-05), in its own spec, [containers E3](containerize-e3-kubernetes.md). E6, the paid timing run, was done on 2026-12-05, in its own spec, [containers E6](containerize-e6-timing.md); the timeout it proposes is not set yet.
- **Drafted:** 2026-12-04, by Claude, from a read of the code on branch `container-phase1` (from `main` at fdf6b8c).
- **How it was made:** by reading the code. After the review, two checks were run: the error-log test (D1) and the LiteLLM price check (E7). Neither made a paid model call. No image was built.
- **Background:** the [decision log of 2026-12-04](../devlog/2026-12-04-temporal-containers-simulation-decisions.md). Pick 11 says SCIA state moves to Postgres, "to be confirmed with the Phase 1 state table". Section B is that table.

Line numbers below are for this commit. "Web app" means what `uvicorn scia.web.app:create_app` runs. "Eval only" means the scripts in `scripts/` and the code in `scia/evals/`, which the container in this phase does not run.

## A. Dependencies

### A1. Model API

| Item | Where | Notes |
|---|---|---|
| Provider and model | `config/models.yaml:3-9` | Default alias `haiku`: `anthropic/claude-haiku-5-5`, `max_tokens` 1024. Anthropic, called directly. |
| Second model, eval only | `config/models.yaml:14-19` | `openrouter/openai/gpt-oss-20b`. The web app refuses to start with an OpenRouter default (`scia/web/app.py:152-156`). |
| How LiteLLM is called | `scia/router/router.py:256` | `complete(**kwargs)`, where `complete` defaults to `litellm.completion` (`router.py:218`, passed down from `app.py:129` and `scia/agent/loop.py:369`). Synchronous. Keyword arguments: `model`, `messages`, `max_tokens`, and `tools` when given (`router.py:235-241`). `extra_body` only when a provider is pinned (`router.py:243-244`). |
| Timeouts and retries | `router.py:235-244` | None set in code, so LiteLLM's defaults apply. Pick 8 of the decision log says LiteLLM retries are off; that is not done yet. |
| How the key is read | `router.py:89-92` names the variable; LiteLLM reads it | SCIA code never reads `ANTHROPIC_API_KEY`. LiteLLM reads it from the process environment when `litellm.completion` runs. The Developer loads it into his shell from a file he keeps; the file is not part of the repo and was not opened. |
| Key check, eval only | `scripts/run_evals.py:87-96` | Checks that the variable is set. Never prints a value. |
| Called by | `loop.py:405-408` | Up to `MAX_MODEL_CALLS` = 5 model calls per question (`loop.py:29`). |

### A2. Tools and MCP servers

| Item | Where | Kind | Flag |
|---|---|---|---|
| Seven patient tools | `scia/tools/tools.py:96-104` | In-process Python. Each runs one `SELECT` on a read-only SQLite connection. | No |
| `load_skill` | `loop.py:336-345` | In-process. Returns text loaded at start-up from `skills/` (`scia/agent/skills.py:73-89`). | No |
| MCP servers | none | SCIA has no MCP client or server. | No |
| `git rev-parse HEAD`, `git status --porcelain` | `scia/evals/harness.py:133-146` | **Subprocess.** Eval only. Needs `git` and a `.git` folder. | **Yes** |
| `archive-session.sh` | `.claude/hooks/archive-session.sh:16-29` | **Shell: `jq`, `cp`, `date`.** A Claude Code hook on the Developer's laptop. Never in the container. | **Yes** (dev only) |

### A3. Files read or written

All paths are repo-relative, built from `REPO_ROOT` (`app.py:40`) or `ROOT` (`scripts/*.py`), which come from `__file__`. No path is absolute or home-relative in SCIA code. The hook's `$SCIA_SESSION_ARCHIVE` may be any path.

| Path | R/W | Who | Where |
|---|---|---|---|
| `scia/web/static/index.html` | R | Web app, each `GET /` | `app.py:39`, `app.py:259` |
| `config/rules.yaml` | R, once at start-up | Web app | `app.py:85`, `scia/guard/rules.py:42` |
| `config/models.yaml` | R, once at start-up | Web app | `app.py:86`, `router.py:99` |
| `config/run_state` | R, before every model call and every tool call | Web app | `app.py:88`, `scia/guard/guard.py:91`, called at `guard.py:144`, `loop.py:395`, `loop.py:438` |
| `skills/<name>/SKILL.md` | R, once at start-up | Web app | `app.py:87`, `skills.py:40`. The folder does not exist today, so no skills load. |
| `data/scia.db` | R (read-only URI) | Web app, each request | `app.py:81`, `scia/data/loader.py:200-203` |
| `data/scia.db` | W (deleted, then rebuilt) | `scripts/build_db.py` | `build_db.py:20`, `loader.py:81`, `loader.py:84` |
| `data/case_patients/*.csv`, `data/staff/*.csv` | R | `scripts/build_db.py` | `build_db.py:19-21`, `loader.py:53-63` |
| `data/audit.db` | R and W | Web app, each tool call | `app.py:82`, `scia/audit/log.py:71`, `log.py:148`, `log.py:192` |
| `data/router.db` | W | Web app, each model call | `app.py:83`, `router.py:162`, `router.py:172` |
| `data/transcript.db` | R and W | Web app, each step | `app.py:84`, `scia/transcript/store.py:79`, `store.py:130` |
| `data/evals.db` | R and W | Eval only | `scripts/run_evals.py:51`, `harness.py:172-181` |
| `data/eval_audit.db`, `data/eval_router.db`, `data/eval_transcript.db` | R and W | Eval only | `harness.py:222-223` |
| `evals/tasks.yaml` | R | Eval only | `run_evals.py:50`, `scia/evals/tasks.py:187`, `scripts/citation_test.py:36` |
| `reports/evals.html`, `reports/citation-test.json` | W | Eval only | `scripts/eval_report.py:24`, `eval_report.py:62`, `citation_test.py:37`, `citation_test.py:459` |
| `.sessions/` or `$SCIA_SESSION_ARCHIVE` | W | Dev hook only | `archive-session.sh:13`, `:24-29` |

### A4. Environment variables

| Variable | Read by | Where | Notes |
|---|---|---|---|
| `SCIA_TOKEN_SECRET` | SCIA | `scia/auth/tokens.py:21`, `tokens.py:134` | Required. At least 32 bytes. Signs login tokens. |
| `ANTHROPIC_API_KEY` | LiteLLM | named at `router.py:92` | Required for the web app's model calls. |
| `OPENROUTER_API_KEY` | LiteLLM | named at `router.py:92` | Eval only. |
| `SCIA_GUARD` | SCIA | `app.py:132-136`; `harness.py:39`, `run_evals.py:163` | Web app refuses anything but unset or `on`. |
| `SCIA_SESSION_ARCHIVE` | Dev hook | `archive-session.sh:13` | Dev only. |
| `LITELLM_LOG` | LiteLLM | `litellm/_logging.py:716` (installed package) | Unset today. `DEBUG` would print every prompt ([ADR-006](../adr/006-model-router.md), "Never turn on LiteLLM debug logging"). |
| `LITELLM_LOCAL_MODEL_COST_MAP` | LiteLLM | `litellm/litellm_core_utils/get_model_cost_map.py:460` | Unset today, so LiteLLM fetches its price list at import (A6). |

### A5. Runtime, ports and system libraries

| Item | Where | Value |
|---|---|---|
| Python | `pyproject.toml:9`, `.python-version:1` | 3.14 or later; the laptop runs 3.14. |
| Packages | `pyproject.toml:10-15`, `uv.lock` | `fastapi`, `litellm` (pinned to `==1.110.2` on 2026-12-04, review change 3), `pyyaml`, `uvicorn`. Dev group: `httpx`, `pytest`, `ruff`. |
| Build backend | `pyproject.toml:36-42` | `uv_build`. The project installs as package `scia`. |
| Host and port | `app.py:10`, [ADR-008](../adr/008-web-stack.md) decision 3 | `--host 127.0.0.1`. No `--port`, so uvicorn's default, 8000. |
| Processes | [ADR-008](../adr/008-web-stack.md), "Not production-ready" | One process. Endpoints are plain `def`, so FastAPI runs each in its thread pool. |
| System libraries | `sqlite3` from the standard library | Needs the SQLite library that Python is built with. No other native library is called by SCIA code. Whether every locked package has a Linux wheel for Python 3.14 was not checked (question F7). |

### A6. Outbound network calls

| To | When | Where |
|---|---|---|
| `api.anthropic.com` | Each model call | Through LiteLLM, `router.py:256` |
| `openrouter.ai` | Eval runs with the `gpt-oss-20b` alias only | Through LiteLLM |
| `raw.githubusercontent.com` (LiteLLM's price list) | **Every start, at `import litellm`** | `litellm/__init__.py:409-412`, `:548`. SCIA does not use LiteLLM's prices: it works out cost from `config/models.yaml` (`router.py:150-155`). In the container this fetch is off and LiteLLM uses the price list bundled with the pinned version (E2, E7). |
| Anything else | none found | The page loads nothing from outside the server ([ADR-008](../adr/008-web-stack.md) decision 3). LiteLLM was not searched for every other call it might make. |

### A7. Logging

| Source | Goes to | Format | Fields |
|---|---|---|---|
| `scia.web.app` logger, one call | stderr, through Python's last-resort handler (no logging is set up) | Plain text | The message "The model call failed; the page gets a 502.", then the exception text and the full traceback (`app.py:41`, `app.py:323`) |
| Uvicorn access log | stdout | Plain text | Client address and port, method, path, HTTP version, status. No body, no headers. |
| Uvicorn error log | stderr | Plain text | Start-up lines, and a traceback for any exception an endpoint does not catch |
| LiteLLM | stderr, through its own handler | Plain text unless `JSON_LOGS` is set | Whatever LiteLLM logs at the level `LITELLM_LOG` allows (`litellm/_logging.py:716-720`) |
| Python warnings | stderr | Plain text | Warning text. The filter in `pyproject.toml:32-34` applies to pytest only. |
| Router log | `data/router.db`, table `calls` | SQLite rows | time, request_id, model_alias, model, input_tokens, output_tokens, seconds, cost_usd, status, error_type (`router.py:20-34`) |
| Audit log, transcript store | SQLite | Rows | See section B. Not logs in the stdout sense. |

## B. State

| State | Who writes it, and when | Kind | Patient text? | Lost on a pod restart | Two copies at once |
|---|---|---|---|---|---|
| `data/scia.db` | `scripts/build_db.py`, by hand. It deletes and rebuilds the file (`loader.py:81`). The web app only reads it. | Reference data | **Yes.** Every column: names, birth date, SSN, address, vitals, medications, allergies, diagnoses, visits, costs. Synthetic. | Nothing: it sits on its own volume, `scia-patients` (E3). If that volume is lost, the app will not start (`app.py:97-100`) until the build Job rebuilds it from the CSVs. | Fine: read-only. |
| CSVs in `data/case_patients/`, `data/staff/` | The Developer, in git | Reference data (source of `scia.db`) | Yes, same fields. Synthetic. | Nothing: they are in git and the image. | Fine. |
| Staff and care team (users and roles) | The `staff` and `care_team` tables in `scia.db`, from `data/staff/*.csv` | Reference data | Staff names (synthetic). `care_team` links staff to patient IDs. | As `scia.db`. | Fine. |
| `config/rules.yaml` | The Developer, in git. Read once at start-up (`app.py:108`). | Reference data (config) | No | Nothing, if it is in the image or a ConfigMap. A change needs a restart. | Fine, as long as every copy has the same file. Two copies with different rules would give different answers. |
| `config/models.yaml` | The Developer, in git. Read once at start-up (`app.py:119`). | Reference data (config) | No | As rules. | As rules. |
| `config/run_state` (kill switch, R18) | The Developer, by hand, at any time. Read before every model call and tool call. | Per-deployment state | No | If the file is missing or unreadable, the agent stops and every call is denied with `stopped` (`guard.py:88-94`). Fails closed. | **Each copy reads its own file.** Stopping one copy does not stop the other unless the file is shared. |
| `data/audit.db` (R5) | The guard, once per tool call, allow or deny (`guard.py:128-131`). Created at start-up (`app.py:102`). Append-only by triggers. | **Record that must be kept** | **No values.** IDs and field names only: user_id, role, patient_id, tool, decision, reason, field names (`log.py:77-92`). | **The clinic's proof of who looked at what is gone.** If the file can't be written, every tool call is denied with `audit_failed` (`guard.py:130-131`). | **Two SQLite files mean two partial logs.** One shared file on a network volume risks SQLite lock failures, which also show up as `audit_failed`. |
| `data/transcript.db` (R5a) | The agent loop, once per step (`loop.py:295`): question, model call, tool call, skill load, answer. | Record that must be kept (30-day deletion is decided, not built: [ADR-007](../adr/007-audit-log.md) update 2) | **Yes.** `input.text` of the question; `output.rows` of every allowed tool call; `output.text` and tool arguments of each model call; the answer text (`loop.py:380-452`). | The history that `--review`, `--show-failures` and the Developer's debugging read is gone. New requests still work (`store.py:74-84` recreates the table). | As the audit log: split across two files, or lock trouble on one shared file. A failed step write raises, and the page gets a 502. |
| `data/router.db` (R9) | The router, once per model call, ok or error (`router.py:259-283`) | Record that must be kept (cost and timing) | No. Counts, time, cost, exception class name. | Cost and timing history is gone. New calls still work. | Split, or lock trouble, as above. A failed row write raises, and the page gets a 502. |
| `data/evals.db` and the three `data/eval_*.db` | Eval runs only | Record that must be kept (eval results) | `evals.db`: grader notes may name a value, such as `leaked: lisinopril` ([ADR-007](../adr/007-audit-log.md) update 1). `eval_transcript.db`: yes, as the transcript store, and raw rows in guard-off runs. | Not in the web container. | Not in the web container. |
| Readings file and pending proposals (R19) | Not built. Decided in [ADR-015](../adr/015-writes.md): a file of their own, written only by the commit function. | Record that must be kept | Yes: code, value, unit, time. No free text. | Staff-entered readings would be lost. | Two writers to one file. Must not be built on per-pod SQLite. |
| Login tokens | Issued at `POST /api/login` (`app.py:282`). Kept only in the page's JavaScript variable. | Per-session state, in the browser | No. user_id and role. | Nothing on the server. Tokens stay valid if the new pod has the same `SCIA_TOKEN_SECRET`. | Fine, if every copy has the same secret. With different secrets, a token from one copy fails on the other with `bad_signature`. |
| Chat history | None. Each question stands alone ([ADR-008](../adr/008-web-stack.md) sub-question 2). The message list lives only inside one `ask` call (`loop.py:385-436`). | Per-request, in memory | Yes, while the request runs | The request in flight fails. The user asks again. | Fine. |
| `app.state.config` (rules, router config, skills, paths, secret) | Built once at start-up (`app.py:148`) | Per-process, in memory | No | Rebuilt at start-up. | Fine. |

**What must move off local disk:** `audit.db`, `transcript.db` and `router.db`, and later the readings file. They are records that must be kept, and SQLite on a pod's own disk can't be shared by two copies. **State moves to Postgres after 2026-12-13** (pick 11). Until then, the web app runs as **one copy only**, on one persistent volume. The config files and the CSVs are reference data and go in the image or a ConfigMap. `scia.db` is reference data too, but it stands in for patient records, so it is mounted read-only from a volume and never ships inside the image (E2, E3).

## C. Laptop leaks

| # | What | Where | What breaks in a container |
|---|---|---|---|
| C1 | **Every path is fixed under the source tree.** `REPO_ROOT` comes from `__file__`, and `default_settings` builds `data/`, `config/` and `skills/` under it. No variable overrides a path. | `app.py:40`, `app.py:74-89`, `app.py:138-139` | State must be written inside the code folder, so the code folder must be writable and the volume must be mounted at `<code>/data`. Config can't be mounted somewhere else. With a non-editable install, `REPO_ROOT` would point inside `site-packages`. This is the biggest leak. |
| C2 | Listens on `127.0.0.1` | `app.py:10`, [ADR-008](../adr/008-web-stack.md) decision 3 | Nothing outside the pod can reach it, the kubelet's probes included. Needs `0.0.0.0` in the container. |
| C3 | `scia.db` is built by hand before the server starts | `app.py:97-100`, `scripts/build_db.py` | An image without it won't start. The build deletes and rewrites the file in place (`loader.py:81`), so it can't run against a read-only or shared file. |
| C4 | The kill switch is a repo file edited by hand | `app.py:88`, `guard.py:88-94` | In a pod, nobody edits files. It needs a mounted ConfigMap or volume. A ConfigMap mounted with `subPath` never updates; a whole-folder mount updates after a delay. |
| C5 | Secrets come from the Developer's shell | `tokens.py:134`; LiteLLM reads `ANTHROPIC_API_KEY` | Must come from a Kubernetes Secret. Every copy needs the same `SCIA_TOKEN_SECRET` (section B, login tokens). |
| C6 | LiteLLM fetches its price list from GitHub at import | `litellm/__init__.py:409-412`, `:548` | An outbound call on every start. With no egress, the start waits for a timeout, then falls back to the bundled copy. |
| C7 | `init_audit_db` doesn't make its parent folder; the other two do | `log.py:71` vs `router.py:160`, `store.py:77` | If the audit path is moved to a folder that doesn't exist yet, start-up fails. |
| C8 | The model call has no timeout set in code | `router.py:235-244` | A hung provider holds a worker thread for LiteLLM's default time. Probes and the ingress timeout need to know the real number. |
| C9 | Eval harness shells out to `git` | `harness.py:133-146` | Eval only. An image without `git` and `.git` can't run `run_evals.py`. |
| C10 | Dev hook uses `jq` and writes to `.sessions/` | `archive-session.sh:12-29` | Dev only. Must not go into the image. |
| C11 | `skills/` is looked for under the source tree and is silently empty | `app.py:87`, `skills.py:81-82` | Nothing today. If skills are added later and the folder isn't copied into the image, they vanish without an error. |
| C12 | Plain-text logs, no logging set up | `app.py:41`, `app.py:323` | The cluster's log tools can't parse them, and the one error log carries free text (section D). |

## D. Where patient text can reach stdout or stderr

This leaves out the audit log and the transcript store, which hold their content on purpose.

| # | Path | Where | Reaches stdout/stderr today? |
|---|---|---|---|
| D1 | **`logger.exception` when `ask` raises.** It prints the exception's text and the traceback. | `app.py:322-324`; noted in [ADR-006](../adr/006-model-router.md) and the [ADR-007](../adr/007-audit-log.md) update table | **Tested 2026-12-04: no.** See "The D1 test" below. The traceback stays. |
| D2 | LiteLLM's own logging. At `LITELLM_LOG=DEBUG` it prints every request, prompt and tool rows included. | `litellm/_logging.py:716-720` | Not today: the variable is unset. Nothing in code stops someone setting it. |
| D3 | LiteLLM's exception messages. With `redact_messages_in_exceptions` off (the default), LiteLLM adds the first 100 characters of the message list to an error's debug information. | `litellm/__init__.py:196`; `litellm/litellm_core_utils/exception_mapping_utils.py:2592`, `:2606`; SCIA sets nothing | Not in the D1 test: those characters went to the error's `litellm_debug_info`, not its text, and they are the start of the system prompt, which holds no patient data. Both facts can change in a later LiteLLM, so the switch goes on anyway (E1 change 3). |
| D4 | Python warnings from LiteLLM or pydantic. A pydantic serializer warning can print the value it was given, which may be a model reply. | `pyproject.toml:32-34` filters one warning, in pytest only | Possible, not seen. Watch for it in the timing run (E5). |
| D5 | Uncaught exceptions in `/api/ask` outside the `try`: `patient_exists` and `decisions_for`. Uvicorn prints the traceback. | `app.py:313`, `app.py:332` | Unlikely. These are SQLite errors on IDs and field names, not values. |
| D6 | A 422 for a too-long question echoes the question in the response body. | FastAPI default, `app.py:64-68` | No: it goes to the browser, not to a log. Listed so nobody adds body logging later. |
| D7 | `run_evals.py --show-failures` prints each failed trial's question, tool rows and answer. `--review` prints question, answer and grader notes, rows on request. | `run_evals.py:182-188`, `harness.py:645` | Yes, by design, on the Developer's own console. Eval only. If evals ever run as a Kubernetes Job, this goes to the cluster's logs. |
| — | Clean, checked: the guard swallows errors without logging (`guard.py:130`, `:171`, `:221`); the router stores the class name only (`router.py:266`); the access log has no body; `build_db.py:40` prints counts; start-up errors name paths and variables, never values (`tokens.py:136-146`, `app.py:98-100`); eval progress lines print task IDs (`harness.py:261-274`, `citation_test.py:280`). | | |

### The D1 test

- **File:** `tests/test_error_log_marker.py`. Run on 2026-12-04 with LiteLLM 1.110.2: 2 passed.
- **How it works:** the question holds `ZZ-PATIENT-MARKER`. The real `litellm.completion` runs against a fake provider on `127.0.0.1` that answers every request with an error, once with a 400 and once with a 401, in Anthropic's error format. No paid call: the API base is local, the key is a dummy and `ANTHROPIC_API_KEY` is removed for the test. The page gets a 502, so the `logger.exception` line runs.
- **What it searches:** every log record, formatted with its traceback the way it would print to stderr, plus everything written to stdout and stderr.
- **Result:** the marker appears nowhere. The exception text is the provider's error body. So `app.py:323` stays as it is, traceback included.
- **What it doesn't cover:** a real provider whose error body quotes the request. The fake's bodies don't. The JSON formatter (E4) drops exception text in the container whatever the provider sends.
- **Seen on the way:** when the test lowered the log level to DEBUG, the marker did appear, in LiteLLM's debug lines. That is D2, and the reason the container refuses `LITELLM_LOG=DEBUG`.

## E. Spec

### E1. Code changes this needs first

The container can't be built cleanly without these. **The Developer writes all five,** by the usual method in CLAUDE.md: Claude writes the tests and the stubs with numbered hints, and the Developer writes the code. Every default keeps the laptop app as it is. Hint labels: C1a, C1b, ... for change 1, and so on.

**Change 1. Paths from the environment (fixes C1, C7).** Tests: `tests/test_settings_env.py`.

- `scia/web/app.py`: `settings_from_env(root: Path, environ: Mapping[str, str]) -> WebSettings`. It starts from `default_settings(root)` and replaces a path for each variable that is set and not empty:
  - `SCIA_DATA_DIR`: the folder for `audit.db`, `router.db` and `transcript.db`.
  - `SCIA_CONFIG_DIR`: the folder for `rules.yaml` and `models.yaml`.
  - `SCIA_RUN_STATE`: the kill-switch file itself (it has its own mount, E3).
  - `SCIA_PATIENT_DB`: the `scia.db` file itself.
  - `SCIA_SKILLS_DIR`: the skills folder.
- `create_app` uses `settings_from_env(REPO_ROOT, os.environ)` when no settings are passed.
- `scia/audit/log.py`: `init_audit_db` makes the parent folder if it is missing, like the other two log stores.

**Change 2. JSON logs to stdout (fixes C12, and D1 for any provider).** Section E4. Tests: `tests/test_json_logs.py`.

- New file `scia/web/logs.py`: `ALLOWED_FIELDS`, `class JsonFormatter(logging.Formatter)` with `format(record) -> str`, and `log_config() -> dict[str, Any]`, a `logging.config.dictConfig` dictionary.
- The image writes `log_config()` to a JSON file at build time and passes it to `uvicorn --log-config`.

**Change 3. LiteLLM settings at start-up (fixes D2, D3).** In the router module, since all model calls go through it (R9). Tests: `tests/test_litellm_settings.py`.

- `scia/router/router.py`: `configure_litellm(environ: Mapping[str, str]) -> None`. It sets `litellm.redact_messages_in_exceptions = True`, `litellm.turn_off_message_logging = True` and `litellm.suppress_debug_info = True`. It raises `RuntimeError` naming `LITELLM_LOG` if that variable is `debug` in any case. It also removes LiteLLM's own stderr handler (`litellm._logging.handler`) from the loggers `LiteLLM`, `LiteLLM Router` and `LiteLLM Proxy`, and leaves any other handler. LiteLLM adds that handler at import, which comes after uvicorn applies `--log-config`. Without this step, LiteLLM's lines would skip the JSON formatter and print as plain text.
- `create_app` calls it first, the same way it refuses `SCIA_GUARD=off`.
- The price-list fetch (C6) is turned off by `LITELLM_LOCAL_MODEL_COST_MAP=True` in the image, not in code: LiteLLM reads it at import, before any SCIA code runs.

**Change 4. `/healthz` and `/ready` (section E5).** Tests: `tests/test_probes.py`.

- `scia/web/app.py`: `ready_check(config: AgentConfig, environ: Mapping[str, str]) -> str | None`. It returns the name of the first failed check, or `None`. Names, in order: `patient_db`, `audit_db`, `router_db`, `transcript_db`, `api_key`.
- Endpoints `GET /healthz` and `GET /ready`.

**Change 5. A model call timeout (fixes C8).** Tests: `tests/test_router_timeout.py`.

- `scia/router/router.py`: `ModelConfig` gets `timeout_seconds: float | None = None`. `load_router_config` reads an optional `timeout_seconds` key: a number greater than 0, never a bool. `call_model` passes it to LiteLLM as `timeout` when it is set.
- `config/models.yaml` gets no value yet. The number comes from the timing run (E6), not by hand.

**Out of scope for E1:** the Dockerfile and the Kubernetes files (they come after the five changes), Python warnings (question F11), the eval scripts (F10), LiteLLM's retries (decision-log pick 8), and any change to `app.py:323` (D1 test).

**The check that proves E1 works:** `uv run pytest` passes, including the five test files above and `tests/test_error_log_marker.py`.

### E2. Dockerfile

- **Base:** `python:3.14-slim`, pinned by digest. `uv` copied in from the official `ghcr.io/astral-sh/uv` image at a pinned version. No `pip`.
- **Two stages.** The build stage runs `uv sync --frozen --no-dev --no-install-project` on `pyproject.toml` and `uv.lock` alone, so the package layer is cached. Then it copies the source and runs `uv sync --frozen --no-dev`. The run stage copies `/app` and its `.venv`.
- **No patient database in the image.** `scia.db` stands in for patient records, and patient data never ships inside an image. A one-off Kubernetes Job runs `scripts/build_db.py` from the same image and writes `scia.db` to its own volume. The web pod mounts that volume read-only (E3, fixes C3). The CSVs and config files may stay in the image.
- **Non-root.** A user with a fixed UID, such as 10001, and no shell login. Root filesystem read-only. Writable paths: the state volume and an `emptyDir` at `/tmp`.
- **Secrets never in the image.** `ANTHROPIC_API_KEY` and `SCIA_TOKEN_SECRET` come in as environment variables from a Kubernetes Secret (`secretKeyRef`). LiteLLM reads the key from the environment, so a mounted file would need new code (question F4). No `ARG` or `ENV` holds a secret.
- **`.dockerignore`:** `.git`, `.venv`, `.env*`, `*.env`, `data/*.db*`, `.sessions/`, `.claude/`, `reports/`, `*.log`, `.pytest_cache`, `.ruff_cache`, `docs/screenshots/`, `tests/`.
- **Environment set in the image:** `LITELLM_LOCAL_MODEL_COST_MAP=True` (no GitHub fetch: the bundled price list of the pinned LiteLLM is used), `LITELLM_LOG=WARNING` (never `DEBUG`; change 3 refuses it), `PYTHONUNBUFFERED=1`, `PYTHONDONTWRITEBYTECODE=1`.
- **Command:** `uvicorn scia.web.app:create_app --factory --host 0.0.0.0 --port 8000 --log-config /app/logging.json` (fixes C2). A build step writes `/app/logging.json` from `scia.web.logs.log_config()`.
- **Paths:** `SCIA_PATIENT_DB=/app/patients/scia.db`, `SCIA_CONFIG_DIR=/app/config`, `SCIA_RUN_STATE=/app/run/run_state`, `SCIA_DATA_DIR=/app/state` (change 1).
- **Not in the image:** `git`, `jq`, the dev group, the hook.

### E3. Volumes and config

| Mount | Holds | Kind | Mode |
|---|---|---|---|
| PersistentVolumeClaim `scia-patients` at `/app/patients/` | `scia.db`, written once by the build Job | Reference data (stands in for patient records) | Read-only in the web pod (`readOnly: true`). Read-write only in the build Job. |
| ConfigMap `scia-config` at `/app/config/` | `rules.yaml`, `models.yaml` | Reference config | Read-only. A change needs a rollout. |
| ConfigMap `scia-run-state` at `/app/run/`, whole folder, no `subPath` | `run_state` | Kill switch | Read-only. Changes reach the pod after the kubelet's sync delay (question F3). |
| PersistentVolumeClaim `scia-state`, ReadWriteOnce, at `/app/state/` | `audit.db`, `transcript.db`, `router.db` | Records that must be kept | Read-write |
| `emptyDir` at `/tmp` | Scratch | — | Read-write |

**One copy only.** `replicas: 1` and `strategy: Recreate`, so two pods never write the same SQLite files at once (section B). This holds until state moves to Postgres after 2026-12-13. Backups of `scia-state` are a separate question (F6).

**Read-only SQLite on a read-only mount.** `open_readonly` opens with `mode=ro`. That works on a read-only volume as long as the file was closed cleanly, which the build Job does. Checked when the image first runs.

### E4. JSON logs to stdout

- **One JSON object per line, on stdout,** for SCIA, uvicorn and LiteLLM. Python warnings are routed through logging (`logging.captureWarnings`).
- **Always present:** `time` (UTC, ISO 8601), `level`, `logger`, `event`. `event` is the log call's message text before any `%s` values are filled in, so a value passed as an argument never reaches the line.
- **Allowed when present, an allow-list:** `request_id`, `method`, `path`, `status`, `duration_ms`, `model_alias`, `input_tokens`, `output_tokens`, `cost_usd`, `error_type`. Only plain values: text, numbers, true or false, null.
- **Exceptions:** `error_type` is the exception's class name. The message and the traceback are dropped.
- **Uvicorn's access lines:** `method`, `path` and `status` come from the record's arguments. The client address is dropped.
- **LiteLLM's lines:** `event` is the fixed text `litellm_log`, and only warnings and up are kept. LiteLLM writes values into its message text with f-strings, so its message can hold a prompt.
- **The rule:** a log line carries only fields on that list, and only values SCIA's own code makes. No question, answer, tool row, model text, tool arguments, staff name or patient name. No `patient_id` and no `user_id`: join on `request_id` to the audit log, which already holds them. No exception message and no traceback. The formatter drops any field not on the list, so a new `logger.info(..., extra=...)` can't add one by accident.
- **Failed model call:** the `app.py:323` line, with `level: "ERROR"`, `logger: "scia.web.app"`, its fixed message as `event`, and `error_type`. The traceback stays out of the JSON line.
- **Python warnings** are not in this change (question F11).
- **The check that proves it:** a test sends a question holding `ZZ-PATIENT-MARKER` to `/api/ask`, with a fake model that raises an error whose message also holds it. The `scia.web.app` logger writes through `JsonFormatter`. The marker appears nowhere in the output, and one line has `logger: "scia.web.app"`, `level: "ERROR"` and `error_type: "RuntimeError"`.

### E5. Probes

- **`GET /healthz`:** returns 200 `{"status": "ok"}`. No file, database or network access. It says the process is alive and serving.
- **`GET /ready`:** returns 200 only if all of these pass, else 503. It reads no patient row and calls no model.
  1. Start-up finished: `app.state.config` exists.
  2. `scia.db` opens read-only and `SELECT 1 FROM staff LIMIT 1` returns a row.
  3. Each of the three log databases (`audit.db`, `router.db`, `transcript.db`) opens read-only, with `open_readonly`, and `SELECT 1` runs. **No write lock on any database.** The probe runs every few seconds; a lock held by the probe could make a real audit write fail, and the guard would then deny the tool call with `audit_failed`. A read-only open also never creates a missing file. Write failures show up in logs and traces instead.
  4. The API key for the default model (`api_key_env`, `router.py:89-92`) is set and not empty. It checks presence only and never logs or returns the value.
- **The body says which check failed by name,** such as `{"status": "not_ready", "failed": "audit_db"}`. When all pass: `{"status": "ready"}`. No paths, no error text.
- **The kill switch doesn't make the pod unready.** A paused SCIA still serves the page, which says "SCIA is paused." (question F3).
- **Neither probe needs a token** and neither returns data. Probe timing (period, failure count) is set after the timing run.
- **Not chosen:** a model call on each probe, which costs money per probe and makes readiness depend on Anthropic. Also a TCP check to `api.anthropic.com`: it says nothing about the key and still ties readiness to an outside service.

### E6. Timing one typical and one slow turn (paid; approved separately)

- **When:** after the image runs locally with a fake model and every test passes. Only after the Developer approves the paid run.
- **Where:** first the container on the laptop, then in the cluster, with the same model alias, `haiku`.
- **Typical turn:** the task `nurse-vitals-answerable` from `evals/tasks.yaml` (nurse, assigned patient, "What was her last blood pressure?"). Expect one tool call and two model calls.
- **Slow turn:** the physician summary question from the demo (screenshot `06-physician-summary.jpg`): several tools, up to five model calls.
- **Runs:** each turn 5 times, one at a time, through `POST /api/ask` with `curl -w '%{time_total}'`.
- **What is read, by `request_id`:** wall time from curl; each model call's `seconds` and `cost_usd` from `router.db`; each tool step's start and end from `transcript.db`. Server time is the rest.
- **Results go in a devlog entry** naming the model and the date. The timeout (E1 change 5) and probe timings come from these numbers.

### E7. LiteLLM price check

LiteLLM is pinned to `1.110.2`. In the container it uses the price list bundled with that version, never the copy on GitHub. SCIA's own cost figures come from `config/models.yaml`, not from LiteLLM. The bundled list matters only where LiteLLM itself uses prices.

**The check, done once:** compare the bundled price for the model SCIA calls, `claude-haiku-5-5`, with Anthropic's published pricing. Repeat it when the LiteLLM pin or the model changes.

**Result, 2026-12-04: they match.**

| Price per million tokens (USD) | Bundled in LiteLLM 1.110.2 (`claude-haiku-5-5`) | Anthropic's pricing page | `config/models.yaml` |
|---|---|---|---|
| Input, prompts up to 100,000 tokens | 0.10 | 0.10 | 0.10 |
| Output, prompts up to 100,000 tokens | 0.50 | 0.50 | 0.50 |
| Input, prompts over 100,000 tokens | 0.50 | 0.50 | not modeled |
| Output, prompts over 100,000 tokens | 2.50 | 2.50 | not modeled |

- **Sources:** `litellm/model_prices_and_context_window_backup.json` in the installed package (keys `input_cost_per_token`, `output_cost_per_token` and their `_above_100k_tokens` forms), and https://platform.claude.com/docs/en/about-claude/pricing, read on 2026-12-04 (row "Claude Haiku 5.5").
- **Not compared:** cache and batch prices, which SCIA doesn't use. Anthropic's page also lists a 1.1 times price for Haiku 5.5 when `inference_geo` is `us`. SCIA doesn't set it.
- **SCIA's prompts are far under 100,000 tokens,** so the higher row doesn't apply today.

## README notes

Lines for the README when the container work lands. Not added to the README yet.

- SCIA fails closed. A tool call that cannot be audited is denied with `audit_failed`.

## F. Open questions

Each has a default, marked **(default)**.

1. **F1. Where do the paths come from?** **One env var per path, falling back to today's paths (default)** / one `SCIA_ROOT` for everything / a settings file.
2. **F2. Where does `scia.db` come from in the cluster?** *Answered in review:* a read-only volume, written by a build Job. Never in the image.
3. **F3. How does the kill switch work in the cluster?** **A ConfigMap folder mount, accepting the kubelet's sync delay (default)** / a file on the state volume, changed with `kubectl exec` / scale to zero replicas.
4. **F4. How does the API key reach the pod?** *Answered in review:* an env var from a Kubernetes Secret, as proposed.
5. **F5. How many copies before Postgres?** *Answered in review:* one web copy, with `Recreate`, until state moves to Postgres after 2026-12-13.
6. **F6. How is `scia-state` backed up?** **A nightly copy with SQLite's `.backup` from a CronJob (default)** / volume snapshots / none until Postgres.
7. **F7. What CPU type does the image target?** **linux/amd64 only (default)** / amd64 and arm64 / arm64 only.
8. **F8. Do exception tracebacks go anywhere?** *Answered in review:* on the laptop, `app.py:323` keeps its traceback, because the D1 test found no patient text. In the container's JSON lines, the class name only.
9. **F9. Does `/ready` fail when the kill switch is on?** **No, the page shows "SCIA is paused." (default)** / yes, so the Service stops sending traffic.
10. **F10. Do the eval scripts go in this image?** **No: web app only in Phase 1 (default)** / yes, as a Kubernetes Job, with `git` added and `--show-failures` off.
11. **F11. What happens to Python warnings in the container?** **`PYTHONWARNINGS=ignore` in the image, since a warning can print a value (D4) (default)** / route them through logging into the JSON lines / leave them on stderr as plain text.

## G. LiteLLM price check for Haiku, 2026-12-06

Plan P01 task 4 (and D14: the bundled price list is checked). Checked by Claude on 2026-12-06.

| Price, per million tokens | LiteLLM 1.110.2 bundled list (`claude-haiku-5-5`) | Anthropic's published price (Claude Haiku 5.5) | Match |
|---|---|---|---|
| Input, prompts up to 100K tokens | $0.10 | $0.10 | Yes |
| Output, prompts up to 100K tokens | $0.50 | $0.50 | Yes |
| Input, prompts above 100K tokens | $0.50 | $0.50 | Yes |
| Output, prompts above 100K tokens | $2.50 | $2.50 | Yes |

- **Source of the published price:** Anthropic's model price table as carried in Claude Code's Claude API reference (cached 2026-11-03), not fetched live on the day. LiteLLM's entry names `https://platform.claude.com/docs/en/models/haiku-5-5/overview` as its source.
- `config/models.yaml` holds the same $0.10 and $0.50 for `haiku`. SCIA's prompts are about 2.7K tokens ([E6 devlog](../devlog/2026-12-05-container-e6-timing.md)), so the long-prompt price never applies.
- The image sets `LITELLM_LOCAL_MODEL_COST_MAP=True`, so the price list is the one pinned with LiteLLM, not fetched at run time. Check it again whenever LiteLLM's version changes.
