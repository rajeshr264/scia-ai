"""P04 T3 (built in P07): the hospitalist inbox endpoints. Spec: docs/specs/simulation.md,
rule 10. The review Update goes to a fake sender here; the k3s drill sends it for real."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scia.auth.tokens import issue_token
from scia.triage.model import CaseOutcome, EffectInput, ReviewInput
from scia.triage.store import init_triage_store, record_close, write_effect
from scia.web.app import create_app
from scia.web.inbox import open_cases, triage_target
from tests.test_web import SECRET, settings  # noqa: F401 - the fixture

WID = "sim-r1-triage-SCM-013"


class FakeSender:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[str, ReviewInput]] = []
        self.fail = fail

    async def __call__(self, workflow_id: str, review: ReviewInput) -> str:
        if self.fail:
            raise RuntimeError("case is not awaiting review (reviewed)")
        self.sent.append((workflow_id, review))
        return "recorded"


@pytest.fixture
def triage_db(settings) -> Path:  # noqa: F811
    db = triage_target(settings.audit_db)
    init_triage_store(db)
    write_effect(db, "triage_inbox", EffectInput(f"{WID}/notify/new", "SCM-013", WID, "new",
                                                 "hosp-ortho-1", "Affirmative", ["A5"]))
    write_effect(db, "triage_inbox", EffectInput("other/notify/new", "SCM-020", "other",
                                                 "new", "hosp-neuro-1", "Maybe", []))
    return db


@pytest.fixture
def app(settings, triage_db):  # noqa: F811
    app = create_app(settings, secret=SECRET)
    app.state.send_review = FakeSender()
    return app


def headers(user: str, role: str = "hospitalist") -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user, role, SECRET)}"}


def test_a_hospitalist_sees_only_their_own_open_cases_and_no_patient_text(app):
    body = TestClient(app).get("/api/inbox", headers=headers("hosp-ortho-1")).json()
    assert body == [{"workflow_id": WID, "case_id": "SCM-013", "kind": "new",
                     "label": "Affirmative", "reasons": ["A5"],
                     "sent_at": body[0]["sent_at"]}]


@pytest.mark.parametrize("role", ["physician", "nurse", "billing", "front_desk"])
def test_other_roles_are_refused_the_inbox(app, role):
    client = TestClient(app)
    assert client.get("/api/inbox", headers=headers("s01", role)).status_code == 403
    response = client.post("/api/inbox/review", headers=headers("s01", role),
                           json={"workflow_id": WID, "decision": "confirm"})
    assert response.status_code == 403
    assert app.state.send_review.sent == []


def test_no_token_is_refused(app):
    assert TestClient(app).get("/api/inbox").status_code == 401


def test_confirm_sends_the_update_with_the_reviewer_from_the_token(app):
    response = TestClient(app).post(
        "/api/inbox/review", headers=headers("hosp-ortho-1"),
        json={"workflow_id": WID, "decision": "confirm", "reviewer": "lead-hosp-1"})
    assert response.json() == {"status": "recorded"}
    assert app.state.send_review.sent == [(WID, ReviewInput("hosp-ortho-1", "confirm"))]


def test_override_needs_a_label_and_a_reason(app):
    client = TestClient(app)
    bad = client.post("/api/inbox/review", headers=headers("hosp-ortho-1"),
                      json={"workflow_id": WID, "decision": "override", "label": "Maybe"})
    assert bad.status_code == 422
    good = client.post("/api/inbox/review", headers=headers("hosp-ortho-1"),
                       json={"workflow_id": WID, "decision": "override", "label": "Maybe",
                             "reason": "PMH says controlled"})
    assert good.status_code == 200
    assert app.state.send_review.sent == [
        (WID, ReviewInput("hosp-ortho-1", "override", "Maybe", "PMH says controlled"))]


def test_a_case_in_someone_elses_inbox_cannot_be_reviewed(app):
    response = TestClient(app).post("/api/inbox/review", headers=headers("hosp-neuro-1"),
                                    json={"workflow_id": WID, "decision": "confirm"})
    assert response.status_code == 404
    assert app.state.send_review.sent == []


def test_a_closed_case_leaves_the_inbox(app, triage_db):
    record_close(triage_db, CaseOutcome(
        "SCM-013", WID, "2026-12-07", "model", "Affirmative", "Affirmative", "reviewed",
        "hosp-ortho-1", 0, 2, 20, 40, 0.00002, 5.0, None, 0))
    assert open_cases(triage_db, "hosp-ortho-1") == []


def test_a_rejected_update_is_a_409_with_no_detail_from_the_workflow(app):
    app.state.send_review = FakeSender(fail=True)
    response = TestClient(app).post("/api/inbox/review", headers=headers("hosp-ortho-1"),
                                    json={"workflow_id": WID, "decision": "confirm"})
    assert response.status_code == 409
    assert "awaiting" not in response.text


def test_no_triage_tables_means_an_empty_inbox(tmp_path):
    assert open_cases(tmp_path / "empty.db", "hosp-ortho-1") == []


def test_hospitalists_can_log_in_with_the_hospitalist_role(app):
    body = TestClient(app).post("/api/login", json={"staff_id": "lead-hosp-1"}).json()
    assert body["role"] == "hospitalist"
