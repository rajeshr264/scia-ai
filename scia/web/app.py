# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The FastAPI server behind the chat page (R11, R2 at the web edge, ADR-008).

Spec: docs/specs/web-page.md. Every question goes through ask (module 9), so every
patient record goes through the guard. The only patient read here is the picker list:
id, name and birth date, which every role may see.

Run:
    uv run uvicorn scia.web.app:create_app --factory --host 127.0.0.1

Containers, E1 changes 1, 3 and 4 (docs/specs/containerize-phase1.md): paths from the
environment (hints C1a-C1e; C1f is in scia/audit/log.py), the /healthz and /ready
probes (C4a-C4h), and LiteLLM settings at start-up (M1d).
"""

import dataclasses
import logging
import os
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import litellm
from fastapi import APIRouter, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from scia.agent.loop import AgentConfig, ask
from scia.agent.skills import load_skills
from scia.audit.log import init_audit_db, records_for_request
from scia.auth.tokens import Identity, InvalidToken, issue_token, load_secret, verify_token
from scia.data.loader import open_readonly
from scia.guard.guard import GuardConfig
from scia.guard.rules import load_rules
from scia.router.router import (
    api_key_env,
    configure_litellm,
    fake_completion,
    init_router_db,
    is_openrouter,
    load_router_config,
)
from scia.router.spend import ledger_from_env
from scia.store.db import StoreUnavailable, is_postgres, probe
from scia.tools.tools import TOOLS
from scia.transcript.store import init_transcript_db
from scia.triage.model import HOSPITALIST_ROLE, TRIAGE_STAFF
from scia.web import about, inbox, metrics, use_cases

MAX_QUESTION_CHARS = 1000
MODEL_ERROR = "The assistant could not reach the model. Please try again."
STORE_ERROR = "SCIA could not reach its records, so nothing was looked up. Please try again."
INDEX_HTML = Path(__file__).resolve().parent / "static" / "index.html"
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
logger = logging.getLogger(__name__)

# E1 change 1: each variable replaces one path in default_settings when set and not empty.
DATA_DIR_VAR = "SCIA_DATA_DIR"        # folder for audit.db, router.db, transcript.db
CONFIG_DIR_VAR = "SCIA_CONFIG_DIR"    # folder for rules.yaml, models.yaml
RUN_STATE_VAR = "SCIA_RUN_STATE"      # the kill-switch file itself
PATIENT_DB_VAR = "SCIA_PATIENT_DB"    # the scia.db file itself
SKILLS_DIR_VAR = "SCIA_SKILLS_DIR"    # the skills folder
FAKE_MODEL_VAR = "SCIA_FAKE_MODEL"  # "on": LiteLLM mock replies, for drills (plan rule A4)
DATABASE_URL_VAR = "SCIA_DATABASE_URL"  # P02: Postgres for every changing store; never logged
LOG_TABLES = {"audit_db": "audit", "router_db": "calls", "transcript_db": "steps"}


@dataclass(frozen=True)
class WebSettings:
    """Where every file lives. Tests point these into tmp_path."""

    patient_db: Path  # data/scia.db
    audit_db: Path | str  # data/audit.db, or the Postgres URL (P02)
    router_db: Path | str  # data/router.db, or the Postgres URL
    transcript_db: Path | str  # data/transcript.db, or the Postgres URL
    rules_path: Path  # config/rules.yaml
    models_path: Path  # config/models.yaml
    skills_dir: Path  # skills/
    run_state: Path | str  # config/run_state (guard amendment 1), or the Postgres URL
    use_cases_path: Path | None = None  # config/use_cases.yaml (use-cases spec); None: none
    about_path: Path | None = None  # config/about.yaml (front-page spec); None: no page


class LoginRequest(BaseModel):
    """What the page sends to log in. A role sent along with it is ignored."""

    staff_id: str


class AskRequest(BaseModel):
    """What the page sends with each question. FastAPI answers 422 if it breaks a limit."""

    patient_id: str
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)


# --- 1. Start-up ------------------------------------------------------------------------


def default_settings(root: Path) -> WebSettings:
    """The paths in WebSettings, under the repo root."""
    # 1a. Return WebSettings with each path built from root / "data" / ...,
    #     root / "config" / ... and root / "skills".
    data = root / "data"
    config = root / "config"
    return WebSettings(
        patient_db=data / "scia.db",
        audit_db=data / "audit.db",
        router_db=data / "router.db",
        transcript_db=data / "transcript.db",
        rules_path=config / "rules.yaml",
        models_path=config / "models.yaml",
        skills_dir=root / "skills",
        run_state=config / "run_state",
        use_cases_path=config / "use_cases.yaml",
        about_path=config / "about.yaml",
    )


def settings_from_env(root: Path, environ: Mapping[str, str]) -> WebSettings:
    """default_settings(root), with each path replaced by its variable when that is set
    and not empty (E1 change 1)."""
    # C1a. Start from settings = default_settings(root).
    settings = default_settings(root)

    # C1b. A small helper inside this function: value = environ.get(name, ""). An empty
    #      value counts as unset. Return Path(value) if it is set, else None.
    #      A function inside a function can read environ without being passed it.
    def path_from(name: str) -> Path | None:
        value = environ.get(name, "")
        return Path(value) if value else None  # "" is falsy, so empty counts as unset

    # C1c. For each variable that is set, make a new WebSettings with
    #      dataclasses.replace(settings, ...):
    #        DATA_DIR_VAR   -> audit_db, router_db, transcript_db = folder / "<name>.db"
    #        CONFIG_DIR_VAR -> rules_path = folder / "rules.yaml",
    #                          models_path = folder / "models.yaml" (run_state stays)
    #        RUN_STATE_VAR  -> run_state = that path
    #        PATIENT_DB_VAR -> patient_db = that path
    #        SKILLS_DIR_VAR -> skills_dir = that path
    #      dataclasses.replace makes a copy with only the named fields changed.
    #      WebSettings is frozen, so it can't be changed in place.
    data_dir = path_from(DATA_DIR_VAR)
    if data_dir is not None:
        settings = dataclasses.replace(
            settings,
            audit_db=data_dir / "audit.db",
            router_db=data_dir / "router.db",
            transcript_db=data_dir / "transcript.db",
        )
    config_dir = path_from(CONFIG_DIR_VAR)
    if config_dir is not None:
        settings = dataclasses.replace(
            settings,
            rules_path=config_dir / "rules.yaml",
            models_path=config_dir / "models.yaml",
            use_cases_path=config_dir / "use_cases.yaml",
            about_path=config_dir / "about.yaml",
        )
    run_state = path_from(RUN_STATE_VAR)
    if run_state is not None:
        settings = dataclasses.replace(settings, run_state=run_state)
    patient_db = path_from(PATIENT_DB_VAR)
    if patient_db is not None:
        settings = dataclasses.replace(settings, patient_db=patient_db)
    skills_dir = path_from(SKILLS_DIR_VAR)
    if skills_dir is not None:
        settings = dataclasses.replace(settings, skills_dir=skills_dir)
    # P02. SCIA_DATABASE_URL moves every changing store, and the kill switch, to Postgres.
    #      It wins over SCIA_DATA_DIR and SCIA_RUN_STATE. The patient DB stays a read-only
    #      SQLite file (D9).
    database_url = environ.get(DATABASE_URL_VAR, "")
    if database_url:
        settings = dataclasses.replace(
            settings,
            audit_db=database_url,
            router_db=database_url,
            transcript_db=database_url,
            run_state=database_url,
        )
    # C1d. Return the settings.
    return settings


def build_agent_config(settings: WebSettings, secret: bytes) -> AgentConfig:
    """Load rules, router config and skills; create the three log DBs; build GuardConfig.
    Raise FileNotFoundError naming scripts/build_db.py if patient_db is missing."""
    # 2a. If settings.patient_db doesn't exist, raise FileNotFoundError with a message
    #     that says to run: uv run python scripts/build_db.py
    if not settings.patient_db.exists():
        raise FileNotFoundError(
            f"{settings.patient_db} is missing. Build it with: uv run python scripts/build_db.py"
        )
    # 2b. Create the three log databases: init_audit_db, init_router_db, init_transcript_db.
    init_audit_db(settings.audit_db)
    init_router_db(settings.router_db)
    init_transcript_db(settings.transcript_db)
    # 2c. Build GuardConfig: load_rules(settings.rules_path), the secret, the patient DB,
    #     the audit DB, and TOOLS.
    guard = GuardConfig(
        rules=load_rules(settings.rules_path),
        secret=secret,
        patient_db=settings.patient_db,
        audit_db=settings.audit_db,
        tools=TOOLS,
        run_state=settings.run_state,
    )
    # 2d. Return AgentConfig: the guard, load_router_config(settings.models_path),
    #     the router DB, the transcript DB, and load_skills(settings.skills_dir).
    return AgentConfig(
        guard=guard,
        router=load_router_config(settings.models_path),
        router_db=settings.router_db,
        transcript_db=settings.transcript_db,
        skills=load_skills(settings.skills_dir),
    )


def create_app(
    settings: WebSettings | None = None,
    secret: bytes | None = None,
    complete: Callable[..., Any] = litellm.completion,
) -> FastAPI:
    """Build the config once and return the app. Any start-up error stops the server."""
    # M1d (E1 change 3). First line of the function: configure_litellm(os.environ).
    #      It turns on LiteLLM's redaction switches and refuses LITELLM_LOG=DEBUG.
    configure_litellm(os.environ)
    guard_setting = os.environ.get("SCIA_GUARD")
    if guard_setting is not None and guard_setting != "on":
        raise RuntimeError(
            "SCIA_GUARD must be unset or 'on': the web server never runs with the guard off."
        )
    # 3a. If settings is None, use default_settings(REPO_ROOT).
    # C1e (E1 change 1). Change 3a to settings_from_env(REPO_ROOT, os.environ).
    if settings is None:
        settings = settings_from_env(REPO_ROOT, os.environ)
    # 3b. If secret is None, use load_secret(). It raises RuntimeError if the variable is missing.
    if secret is None:
        secret = load_secret()
    # 3c. Make app = FastAPI(title="SCIA").
    app = FastAPI(title="SCIA")
    # 3d. Keep what the endpoints need on app.state:
    #     app.state.config = build_agent_config(settings, secret)
    #     app.state.complete = complete
    app.state.config = build_agent_config(settings, secret)
    # P02: SCIA_FAKE_MODEL=on swaps in the fake model for drills; a test's own fake wins.
    if complete is litellm.completion:
        complete = pick_complete(os.environ)
        # M4 T0: the shared spend ledger, only for the real or fake model picked from the
        # environment, never for a test's own fake.
        data_dir = (settings.router_db.parent if isinstance(settings.router_db, Path)
                    else REPO_ROOT / "data")
        app.state.config = dataclasses.replace(app.state.config, spend=ledger_from_env(
            os.environ, "scia-web", data_dir / "spend.json"))
    app.state.complete = complete
    # Router amendment 1: OpenRouter is for the evaluation harness only (ADR-006).
    router_config = app.state.config.router
    if is_openrouter(router_config.models[router_config.default]):
        raise RuntimeError(
            "The default model goes through OpenRouter: the web server only calls Anthropic "
            "directly. OpenRouter is for the evaluation harness only."
        )
    # 3e. app.include_router(router), then return app.
    app.include_router(router)
    # P07 (P04 T3): the hospitalist inbox. Tests swap app.state.send_review for a fake.
    app.state.send_review = inbox.sender_from_env()
    app.include_router(inbox.router)
    # Use-cases spec, Part A: the scripts, checked once at start-up; a bad file stops it.
    app.state.use_cases = (
        use_cases.load_use_cases(settings.use_cases_path, settings.patient_db)
        if settings.use_cases_path is not None else [])
    app.include_router(use_cases.router)
    # Front-page spec: the About page, checked once at start-up against the rules, the
    # patients and the use cases; a mismatch stops the server.
    app.state.about = (
        about.about(app.state.config.guard.rules, settings.patient_db, settings.about_path,
                    app.state.use_cases)
        if settings.about_path is not None and settings.about_path.exists() else None)
    app.include_router(about.router)
    # Chat-load spec, Part C: the metrics read chat_load, calls and audit together, so
    # they need the one Postgres database; with SQLite files there are no runs.
    app.state.metrics_target = (settings.audit_db if is_postgres(settings.audit_db)
                                else None)
    app.include_router(metrics.router)
    return app


# --- 2. Helpers -------------------------------------------------------------------------


def pick_complete(environ: Mapping[str, str]) -> Callable[..., Any]:
    """The fake model only when SCIA_FAKE_MODEL is exactly "on"; else the real LiteLLM."""
    return fake_completion if environ.get(FAKE_MODEL_VAR) == "on" else litellm.completion


def bearer_token(authorization: str | None) -> str | None:
    """'Bearer <token>' gives '<token>'. Anything else gives None, which verify_token
    calls missing."""
    # 4a. If authorization is None or doesn't start with "Bearer ", return None.
    if authorization is None or not authorization.startswith("Bearer "):
        return None
    # 4b. Return the text after "Bearer ".
    return authorization.removeprefix("Bearer ")


def check_token(authorization: str | None, secret: bytes) -> Identity:
    """Return the Identity in the header's token, or raise HTTPException 401 with the reason."""
    # 5a. Call verify_token(bearer_token(authorization), secret) and return its result.
    try:
        return verify_token(bearer_token(authorization), secret)
    # 5b. On InvalidToken as error: raise HTTPException(status_code=401, detail=error.reason)
    #     from None.
    except InvalidToken as error:
        raise HTTPException(status_code=401, detail=error.reason) from None


def list_staff(patient_db: Path) -> list[dict[str, str]]:
    """Every staff member as {"id", "name", "role"}, sorted by id."""
    # 6a. with closing(open_readonly(patient_db)) as conn:
    with closing(open_readonly(patient_db)) as conn:
        # 6b. SELECT Id, NAME, ROLE FROM staff ORDER BY Id.
        rows = conn.execute("SELECT Id, NAME, ROLE FROM staff ORDER BY Id").fetchall()
    # 6c. Return one dict per row with the keys id, name, role.
    # P07: then the synthetic triage hospitalists, who are not in the patient DB.
    return [{"id": staff_id, "name": name, "role": role} for staff_id, name, role in rows] + [
        {"id": staff_id, "name": name, "role": HOSPITALIST_ROLE}
        for staff_id, name in TRIAGE_STAFF.items()]


def find_staff(patient_db: Path, staff_id: str) -> dict[str, str] | None:
    """One staff member as {"id", "name", "role"}, or None if staff_id is unknown."""
    # 7a. Same as list_staff, with WHERE Id = ? and staff_id as the parameter.
    with closing(open_readonly(patient_db)) as conn:
        row = conn.execute(
            "SELECT Id, NAME, ROLE FROM staff WHERE Id = ?",
            (staff_id,),
        ).fetchone()
    # 7b. fetchone(): None means unknown. Otherwise return the dict.
    if row is None:
        if staff_id in TRIAGE_STAFF:  # P07: a synthetic triage hospitalist
            return {"id": staff_id, "name": TRIAGE_STAFF[staff_id], "role": HOSPITALIST_ROLE}
        return None
    found_id, name, role = row
    return {"id": found_id, "name": name, "role": role}


def list_patients(patient_db: Path) -> list[dict[str, str]]:
    """Every patient as {"id", "name", "birth_date"}, sorted by last name.
    Reads only Id, FIRST, LAST and BIRTHDATE: never SSN or address."""
    # 8a. with closing(open_readonly(patient_db)) as conn:
    with closing(open_readonly(patient_db)) as conn:
        # 8b. SELECT Id, FIRST, LAST, BIRTHDATE FROM patients ORDER BY LAST, FIRST.
        rows = conn.execute(
            "SELECT Id, FIRST, LAST, BIRTHDATE FROM patients ORDER BY LAST, FIRST"
        ).fetchall()
    # 8c. Return one dict per row: name is f"{first} {last}".
    return [
        {"id": patient_id, "name": f"{first} {last}", "birth_date": birth_date}
        for patient_id, first, last, birth_date in rows
    ]


def patient_exists(patient_db: Path, patient_id: str) -> bool:
    """True if patient_id is in the patients table."""
    # 9a. with closing(open_readonly(patient_db)) as conn:
    with closing(open_readonly(patient_db)) as conn:
        # 9b. SELECT 1 FROM patients WHERE Id = ?; return whether fetchone() found a row.
        row = conn.execute("SELECT 1 FROM patients WHERE Id = ?", (patient_id,)).fetchone()
    return row is not None


def ready_check(config: AgentConfig, environ: Mapping[str, str]) -> str | None:
    """The name of the first check that fails, or None when all pass (E1 change 4).
    Reads only: no write lock on any database, no model call, no audit row."""
    # C4a. The patient DB: inside try, with closing(open_readonly(config.guard.patient_db))
    #      as conn, run "SELECT 1 FROM staff LIMIT 1" and fetchone(). No row, or a
    #      sqlite3.Error or OSError, returns "patient_db". A tuple after except catches
    #      either kind (Ruff's BLE001 refuses a bare "except Exception").
    try:
        with closing(open_readonly(config.guard.patient_db)) as conn:
            row = conn.execute("SELECT 1 FROM staff LIMIT 1").fetchone()
    except (sqlite3.Error, OSError):
        return "patient_db"
    if row is None:  # the file opened but the staff table is empty
        return "patient_db"
    # C4b. The three log DBs, in this order, each with its name:
    #        ("audit_db", config.guard.audit_db), ("router_db", config.router_db),
    #        ("transcript_db", config.transcript_db)
    #      For each: inside try, with closing(open_readonly(path)) as conn, run "SELECT 1".
    #      A sqlite3.Error or OSError returns that name. open_readonly opens with mode=ro,
    #      so a missing file fails and is never created. Never BEGIN, never INSERT: a lock
    #      held by the probe could make a real audit write fail.
    log_dbs = (
        ("audit_db", config.guard.audit_db),
        ("router_db", config.router_db),
        ("transcript_db", config.transcript_db),
    )
    for name, path in log_dbs:  # each item is a (name, path) pair, unpacked in the for
        # P02. Postgres: a read-only SELECT ... LIMIT 0 on the store's own table (rule 8).
        if is_postgres(path):
            if not probe(path, LOG_TABLES[name]):
                return name
            continue
        try:
            with closing(open_readonly(path)) as conn:
                conn.execute("SELECT 1").fetchone()
        except (sqlite3.Error, OSError):
            return name  # the first failure wins, so the order above matters
    # C4c. The key: name = api_key_env(config.router.models[config.router.default]).
    #      If environ.get(name) is missing or empty, return "api_key". Never log the value.
    key_name = api_key_env(config.router.models[config.router.default])
    if not environ.get(key_name):  # missing (None) and empty ("") are both falsy
        return "api_key"
    # C4d. Return None.
    return None


def decisions_for(audit_db: Path | str, request_id: str) -> list[dict[str, object]]:
    """The guard's decisions for one request, for the side panel."""
    #      in the record; make it a list.
    return [
        {
            "tool": record.tool,
            "decision": record.decision,
            "reason": record.reason,
            "fields_returned": list(record.fields_returned),
        }
        for record in records_for_request(audit_db, request_id)
    ]


# --- 3. Endpoints -----------------------------------------------------------------------

router = APIRouter()


@router.get("/")
def index() -> FileResponse:
    """The one page."""
    # 11a. Return FileResponse(INDEX_HTML).
    return FileResponse(INDEX_HTML)


@router.get("/healthz")
def healthz() -> dict[str, str]:
    """The process is alive. Reads no file, database or network (E1 change 4)."""
    # C4e. Return {"status": "ok"}.
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request) -> JSONResponse:
    """200 when ready_check passes, 503 naming the failed check (E1 change 4). No token."""
    # C4f. config = request.app.state.config; failed = ready_check(config, os.environ).
    config = request.app.state.config
    failed = ready_check(config, os.environ)
    # C4g. failed is None: return JSONResponse({"status": "ready"}).
    if failed is None:
        return JSONResponse({"status": "ready"})
    # C4h. Otherwise: JSONResponse({"status": "not_ready", "failed": failed},
    #      status_code=503). No paths, no error text in the body.
    return JSONResponse({"status": "not_ready", "failed": failed}, status_code=503)


@router.get("/api/staff")
def get_staff(request: Request) -> list[dict[str, str]]:
    """The login pick list. No token: there is no one to check yet."""
    # 12a. config = request.app.state.config
    config: AgentConfig = request.app.state.config
    # 12b. Return list_staff(config.guard.patient_db).
    return list_staff(config.guard.patient_db)


@router.post("/api/login")
def login(request: Request, body: LoginRequest) -> dict[str, str]:
    """Issue a token for one staff member. The role comes from the staff table only."""
    # 13a. config = request.app.state.config
    config: AgentConfig = request.app.state.config
    # 13b. staff = find_staff(config.guard.patient_db, body.staff_id).
    #      If None: raise HTTPException(status_code=404, detail="unknown staff id").
    staff = find_staff(config.guard.patient_db, body.staff_id)
    if staff is None:
        raise HTTPException(status_code=404, detail="unknown staff id")
    # 13c. token = issue_token(staff["id"], staff["role"], config.guard.secret).
    token = issue_token(staff["id"], staff["role"], config.guard.secret)
    # 13d. Return {"token": token, "name": staff["name"], "role": staff["role"]}.
    return {"token": token, "name": staff["name"], "role": staff["role"]}


@router.get("/api/patients")
def get_patients(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> list[dict[str, str]]:
    """The patient picker: every patient (PRD section 5). Needs a valid token."""
    # 14a. config = request.app.state.config
    config: AgentConfig = request.app.state.config
    # 14b. check_token(authorization, config.guard.secret). It raises 401 if bad.
    check_token(authorization, config.guard.secret)
    # 14c. Return list_patients(config.guard.patient_db).
    return list_patients(config.guard.patient_db)


@router.post("/api/ask")
def post_ask(
    request: Request,
    body: AskRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, object]:
    """Answer one question about the picked patient, with the guard's decisions."""
    # 15a. config = request.app.state.config; complete = request.app.state.complete
    config: AgentConfig = request.app.state.config
    complete: Callable[..., Any] = request.app.state.complete
    # 15b. check_token(authorization, config.guard.secret). Raises 401 before anything else.
    check_token(authorization, config.guard.secret)
    if not patient_exists(config.guard.patient_db, body.patient_id):
        raise HTTPException(status_code=404, detail="unknown patient")
    # 15d. token = bearer_token(authorization)
    token = bearer_token(authorization)
    # 15e. try: result = ask(config, token, body.patient_id, body.question, complete=complete)
    #      except Exception: raise HTTPException(status_code=502, detail=MODEL_ERROR) from None.
    #      The exception text never reaches the page.
    try:
        result = ask(config, token, body.patient_id, body.question, complete=complete)
    # P02: the store (Postgres) down is its own failure, a 503, not the model's.
    except StoreUnavailable:
        logger.error("The store could not be reached; the page gets a 503.")  # noqa: TRY400 - no traceback needed
        raise HTTPException(status_code=503, detail=STORE_ERROR) from None
    except Exception:
        logger.exception("The model call failed; the page gets a 502.")
        raise HTTPException(status_code=502, detail=MODEL_ERROR) from None
    # 15f. Return {"request_id": result.request_id, "answer": result.answer,
    #      "stopped": result.stopped,
    #      "decisions": decisions_for(config.guard.audit_db, result.request_id)}.
    return {
        "request_id": result.request_id,
        "answer": result.answer,
        "stopped": result.stopped,
        "decisions": decisions_for(config.guard.audit_db, result.request_id),
    }
