"""P04 T3, built in P07: the hospitalist inbox panel's two endpoints.

GET  /api/inbox          open triage cases for the logged-in hospitalist (or lead)
POST /api/inbox/review   confirm, or override with a label and a reason; sends the
                         workflow's review Update

The checks are code, not prompt (CLAUDE.md): the token's role must be hospitalist, the case
must be open in this user's own inbox, and the reviewer is the token's user, never a value
from the page. The workflow's validator checks again. The panel holds no patient text:
case ID, label, rubric reason IDs, kind and time only.
"""

import logging
import os
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from scia.store.db import Target, connect, is_postgres
from scia.triage.model import HOSPITALIST_ROLE, LABELS, ReviewInput

log = logging.getLogger(__name__)
router = APIRouter()
SendReview = Callable[[str, ReviewInput], Awaitable[str]]


class ReviewRequest(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=200)
    decision: Literal["confirm", "override"]
    label: str | None = None
    reason: str | None = Field(default=None, max_length=500)


def triage_target(audit_db: Path | str) -> Target:
    """The triage tables live with the other changing stores: Postgres, or triage.db."""
    return audit_db if is_postgres(audit_db) else Path(audit_db).parent / "triage.db"


def open_cases(target: Target, user_id: str) -> list[dict[str, Any]]:
    """Cases sent to this user (new, or escalated to the lead) and not yet closed. Newest
    notice per case. No triage tables yet: an empty inbox."""
    sql = (
        "SELECT i.workflow_id, i.case_id, i.kind, i.label, i.reasons, i.created_at"
        " FROM triage_inbox i WHERE i.recipient = ? AND i.kind IN ('new', 'escalation')"
        " AND NOT EXISTS (SELECT 1 FROM triage_cases c WHERE c.workflow_id = i.workflow_id)"
        " ORDER BY i.created_at")
    try:
        with connect(target) as conn:
            rows = conn.execute(sql, (user_id,)).fetchall()
    except Exception as error:
        if "triage_inbox" in str(error) or "does not exist" in str(error):
            return []
        raise
    latest: dict[str, dict[str, Any]] = {}
    for wid, case_id, kind, label, reasons, created_at in rows:
        latest[wid] = {"workflow_id": wid, "case_id": case_id, "kind": kind, "label": label,
                       "reasons": reasons.split() if reasons else [],
                       "sent_at": created_at}
    return list(latest.values())


def temporal_sender(environ: Mapping[str, str]) -> SendReview:
    """Send the review Update through Temporal, with the payload codec. Connects on first
    use, so the page works without Temporal until a hospitalist reviews."""
    client_box: dict[str, Any] = {}

    async def send(workflow_id: str, review: ReviewInput) -> str:
        from scia.triage.worker import connect as connect_temporal
        if "client" not in client_box:
            client_box["client"] = await connect_temporal(environ)
        handle = client_box["client"].get_workflow_handle(workflow_id)
        return await handle.execute_update("review", review, result_type=str)

    return send


def _identity(request: Request, authorization: str | None) -> Any:
    from scia.web.app import check_token
    identity = check_token(authorization, request.app.state.config.guard.secret)
    if identity.role != HOSPITALIST_ROLE:
        raise HTTPException(status_code=403, detail="the inbox is for hospitalists")
    return identity


@router.get("/api/inbox")
def get_inbox(request: Request,
              authorization: Annotated[str | None, Header()] = None) -> list[dict[str, Any]]:
    identity = _identity(request, authorization)
    target = triage_target(request.app.state.config.guard.audit_db)
    try:
        return open_cases(target, identity.user_id)
    except Exception:  # noqa: BLE001 - fail closed; no error text to the page
        log.error("inbox read failed")  # noqa: TRY400
        raise HTTPException(status_code=503, detail="the inbox is not reachable") from None


@router.post("/api/inbox/review")
async def post_review(request: Request, body: ReviewRequest,
                      authorization: Annotated[str | None, Header()] = None
                      ) -> dict[str, str]:
    identity = _identity(request, authorization)
    if body.decision == "override" and (body.label not in LABELS or not body.reason):
        raise HTTPException(status_code=422, detail="an override needs a label and a reason")
    target = triage_target(request.app.state.config.guard.audit_db)
    try:
        mine = {c["workflow_id"] for c in open_cases(target, identity.user_id)}
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="the inbox is not reachable") from None
    if body.workflow_id not in mine:
        raise HTTPException(status_code=404, detail="not an open case in your inbox")
    review = ReviewInput(reviewer=identity.user_id, decision=body.decision,
                         label=body.label if body.decision == "override" else None,
                         reason=body.reason if body.decision == "override" else None)
    try:
        result = await request.app.state.send_review(body.workflow_id, review)
    except Exception:  # noqa: BLE001 - the validator's text stays in the server log
        log.warning("review not accepted", extra={"workflow_id": body.workflow_id})
        raise HTTPException(status_code=409, detail="the case did not accept the review"
                            ) from None
    log.info("review sent", extra={"workflow_id": body.workflow_id, "outcome": result})
    return {"status": result}


def sender_from_env() -> SendReview:
    return temporal_sender(os.environ)
