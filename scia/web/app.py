# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""The FastAPI server behind the chat page (R11, R2 at the web edge, ADR-008).

Spec: docs/specs/web-page.md. Every question goes through ask (module 9), so every
patient record goes through the guard. The only patient read here is the picker list:
id, name and birth date, which every role may see.

Run:
    uv run uvicorn scia.web.app:create_app --factory --host 127.0.0.1
"""

import logging
import os
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import litellm
from fastapi import APIRouter, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from scia.agent.loop import AgentConfig, ask
from scia.agent.skills import load_skills
from scia.audit.log import init_audit_db, records_for_request
from scia.auth.tokens import Identity, InvalidToken, issue_token, load_secret, verify_token
from scia.data.loader import open_readonly
from scia.guard.guard import GuardConfig
from scia.guard.rules import load_rules
from scia.router.router import init_router_db, is_openrouter, load_router_config
from scia.tools.tools import TOOLS
from scia.transcript.store import init_transcript_db

MAX_QUESTION_CHARS = 1000
MODEL_ERROR = "The assistant could not reach the model. Please try again."
INDEX_HTML = Path(__file__).resolve().parent / "static" / "index.html"
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WebSettings:
    """Where every file lives. Tests point these into tmp_path."""

    patient_db: Path  # data/scia.db
    audit_db: Path  # data/audit.db
    router_db: Path  # data/router.db
    transcript_db: Path  # data/transcript.db
    rules_path: Path  # config/rules.yaml
    models_path: Path  # config/models.yaml
    skills_dir: Path  # skills/
    run_state: Path  # config/run_state (guard amendment 1)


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
    )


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
    guard_setting = os.environ.get("SCIA_GUARD")
    if guard_setting is not None and guard_setting != "on":
        raise RuntimeError(
            "SCIA_GUARD must be unset or 'on': the web server never runs with the guard off."
        )
    # 3a. If settings is None, use default_settings(REPO_ROOT).
    if settings is None:
        settings = default_settings(REPO_ROOT)
    # 3b. If secret is None, use load_secret(). It raises RuntimeError if the variable is missing.
    if secret is None:
        secret = load_secret()
    # 3c. Make app = FastAPI(title="SCIA").
    app = FastAPI(title="SCIA")
    # 3d. Keep what the endpoints need on app.state:
    #     app.state.config = build_agent_config(settings, secret)
    #     app.state.complete = complete
    app.state.config = build_agent_config(settings, secret)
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
    return app


# --- 2. Helpers -------------------------------------------------------------------------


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
    return [{"id": staff_id, "name": name, "role": role} for staff_id, name, role in rows]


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


def decisions_for(audit_db: Path, request_id: str) -> list[dict[str, object]]:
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
