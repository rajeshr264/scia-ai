# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Does patient text reach the server's error log when a model call fails?

Spec: docs/specs/containerize-phase1.md, section D1 and the check in E1.
The question holds ZZ-PATIENT-MARKER. The real litellm.completion runs, but against a fake
provider on 127.0.0.1 that answers every request with an error. No paid call is made: the
API base is local and the key is a dummy. The test then looks for the marker in everything
the logger.exception line in scia/web/app.py would print, and in stdout and stderr.
"""

import functools
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import litellm
import pytest
from fastapi.testclient import TestClient

from scia.auth.tokens import issue_token
from scia.web.app import MODEL_ERROR, create_app
from tests.test_web import PATIENT_A, SECRET, STAFF, settings  # noqa: F401 - settings is a fixture

MARKER = "ZZ-PATIENT-MARKER"
QUESTION = f"What was the last blood pressure of {MARKER}?"

# Anthropic-shaped error bodies. None of them quote the request.
ERRORS = {
    400: {"type": "error", "error": {"type": "invalid_request_error", "message": "bad request"}},
    401: {
        "type": "error",
        "error": {"type": "authentication_error", "message": "invalid x-api-key"},
    },
}


class _FakeProvider(BaseHTTPRequestHandler):
    """Answers every POST with the error for the server's status code."""

    status = 400

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = json.dumps(ERRORS[self.status]).encode()
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        """Keep the fake server's own request lines out of stderr."""


@pytest.fixture(params=sorted(ERRORS))
def provider(request):
    """A fake provider on a free local port. Yields its base URL."""
    handler = type("Handler", (_FakeProvider,), {"status": request.param})
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_marker_not_in_error_log(settings, provider, monkeypatch, capfd, caplog):  # noqa: F811
    # No real key can be used, even by mistake.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    complete = functools.partial(
        litellm.completion, api_base=provider, api_key="test-not-a-key", num_retries=0,
    )
    client = TestClient(create_app(settings, secret=SECRET, complete=complete))
    token = issue_token(STAFF["nurse"], "nurse", SECRET)

    # Log levels stay as the server has them (no LITELLM_LOG, root at WARNING). Lowering
    # them here would turn on LiteLLM's debug lines, which print the whole request: that is
    # D2 in the spec, a separate rule.
    response = client.post(
        "/api/ask",
        json={"patient_id": PATIENT_A, "question": QUESTION},
        headers={"Authorization": f"Bearer {token}"},
    )

    # The provider error took the 502 path, so logger.exception ran.
    assert response.status_code == 502
    assert response.json()["detail"] == MODEL_ERROR
    failed = [r for r in caplog.records if r.name == "scia.web.app"]
    assert failed, "the 502 path did not log"
    assert failed[0].exc_info is not None

    # What would reach stderr: each record formatted with its traceback, plus anything
    # written straight to stdout or stderr (LiteLLM has its own stderr handler).
    formatter = logging.Formatter()
    logged = "\n".join(formatter.format(record) for record in caplog.records)
    out, err = capfd.readouterr()
    assert MARKER not in logged
    assert MARKER not in out
    assert MARKER not in err
