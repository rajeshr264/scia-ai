# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E1 change 2: JSON logs to stdout. Spec: docs/specs/containerize-phase1.md, section E4."""

import io
import json
import logging
import subprocess
import sys
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from scia.web.app import create_app
from scia.web.logs import ALLOWED_FIELDS, JsonFormatter, log_config
from tests.test_web import SECRET, ScriptedModel, ask_as, settings  # noqa: F401

MARKER = "ZZ-PATIENT-MARKER"
ALWAYS = {"time", "level", "logger", "event"}


def make_record(
    msg: object = "model call failed",
    args: tuple[object, ...] | None = None,
    name: str = "scia.web.app",
    level: int = logging.ERROR,
    exc_info: object = None,
    **extra: object,
) -> logging.LogRecord:
    record = logging.LogRecord(name, level, __file__, 1, msg, args, exc_info)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def formatted(record: logging.LogRecord) -> dict[str, object]:
    line = JsonFormatter().format(record)
    assert "\n" not in line  # one object per line
    return json.loads(line)


def _fail(message: str) -> None:
    raise RuntimeError(message)


def raised_with(message: str) -> tuple[type[BaseException], BaseException, object]:
    try:
        _fail(message)
    except RuntimeError:
        return sys.exc_info()
    raise AssertionError("unreachable")


# --- The formatter -----------------------------------------------------------------------


def test_allowed_fields_are_the_spec_list():
    assert set(ALLOWED_FIELDS) == {
        "request_id", "method", "path", "status", "duration_ms", "model_alias",
        "input_tokens", "output_tokens", "cost_usd", "error_type",
        # P06 (docs/specs/triage-telemetry.md rule 7): IDs only, never patient text.
        "case_id", "workflow_id", "trace_id", "span_id", "step", "attempt", "outcome",
    }


def test_always_has_the_four_fields():
    out = formatted(make_record())
    assert set(out) == ALWAYS
    assert out["level"] == "ERROR"
    assert out["logger"] == "scia.web.app"
    assert out["event"] == "model call failed"


def test_time_is_utc_iso_8601():
    out = formatted(make_record())
    moment = datetime.fromisoformat(str(out["time"]))
    assert moment.utcoffset() is not None
    assert moment.utcoffset().total_seconds() == 0


def test_allowed_extras_are_kept():
    out = formatted(make_record(request_id="abc", model_alias="haiku", input_tokens=12,
                                cost_usd=0.001))
    assert out["request_id"] == "abc"
    assert out["model_alias"] == "haiku"
    assert out["input_tokens"] == 12
    assert out["cost_usd"] == 0.001


def test_other_extras_are_dropped():
    out = formatted(make_record(question=MARKER, patient_id="p1", user_id="s03", rows=[MARKER]))
    assert set(out) == ALWAYS
    assert MARKER not in json.dumps(out)


def test_an_allowed_field_holding_a_non_plain_value_is_dropped():
    out = formatted(make_record(request_id={"text": MARKER}, path=[MARKER]))
    assert "request_id" not in out
    assert "path" not in out


def test_arguments_never_reach_the_line():
    out = formatted(make_record(msg="asked about %s", args=(MARKER,), level=logging.INFO))
    assert out["event"] == "asked about %s"
    assert MARKER not in json.dumps(out)


def test_exception_gives_its_class_name_only():
    out = formatted(make_record(exc_info=raised_with(f"provider said {MARKER}")))
    assert out["error_type"] == "RuntimeError"
    text = json.dumps(out)
    assert MARKER not in text
    assert "Traceback" not in text


def test_a_message_that_is_not_text_gives_its_type_name():
    out = formatted(make_record(msg={"question": MARKER}))
    assert out["event"] == "dict"
    assert MARKER not in json.dumps(out)


def test_litellm_message_text_never_reaches_the_line():
    """LiteLLM puts values into its message with f-strings, so its text isn't safe."""
    out = formatted(make_record(msg=f"Request to litellm: {MARKER}", name="LiteLLM",
                                level=logging.WARNING))
    assert out["event"] == "litellm_log"
    assert MARKER not in json.dumps(out)


def test_litellm_loggers_log_warnings_and_up():
    loggers = log_config()["loggers"]
    assert loggers["LiteLLM"]["level"] == "WARNING"
    assert loggers["LiteLLM Router"]["level"] == "WARNING"


def test_uvicorn_access_line_keeps_method_path_status():
    record = make_record(
        msg='%s - "%s %s HTTP/%s" %d',
        args=("10.0.0.7:5123", "POST", "/api/ask", "1.1", 200),
        name="uvicorn.access",
        level=logging.INFO,
    )
    out = formatted(record)
    assert out["method"] == "POST"
    assert out["path"] == "/api/ask"
    assert out["status"] == 200
    assert "10.0.0.7" not in json.dumps(out)


# --- log_config -------------------------------------------------------------------------


def test_log_config_shape():
    config = log_config()
    assert config["version"] == 1
    assert config["disable_existing_loggers"] is False
    formatters = config["formatters"]
    assert any(f.get("()") == "scia.web.logs.JsonFormatter" for f in formatters.values())
    for handler in config["handlers"].values():
        assert handler["stream"] == "ext://sys.stdout"
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "LiteLLM", "LiteLLM Router"):
        assert name in config["loggers"], name
    assert config["root"]["handlers"]


def test_log_config_writes_json_to_stdout_only():
    """Apply the config in a fresh Python, log an error with the marker, read both streams."""
    script = (
        "import logging, logging.config\n"
        "from scia.web.logs import log_config\n"
        "logging.config.dictConfig(log_config())\n"
        "for name in ('scia.web.app', 'LiteLLM', 'uvicorn.error'):\n"
        "    try:\n"
        f"        raise RuntimeError('{MARKER}')\n"
        "    except RuntimeError:\n"
        f"        logging.getLogger(name).exception('failed %s', '{MARKER}')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True,
    )
    assert MARKER not in result.stdout
    assert MARKER not in result.stderr
    lines = [json.loads(line) for line in result.stdout.splitlines()]
    assert {line["logger"] for line in lines} == {"scia.web.app", "LiteLLM", "uvicorn.error"}
    assert all(line["error_type"] == "RuntimeError" for line in lines)


# --- The check that proves it (spec E4) ---------------------------------------------------


@pytest.fixture
def json_stream():
    """Route the scia.web.app logger through JsonFormatter into a string."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("scia.web.app")
    logger.addHandler(handler)
    yield stream
    logger.removeHandler(handler)


def test_failed_model_call_logs_no_patient_text(settings, json_stream):  # noqa: F811
    fake = ScriptedModel()
    fake.error = RuntimeError(f"provider echoed: {MARKER}")
    client = TestClient(create_app(settings, secret=SECRET, complete=fake))
    response = ask_as(client, "nurse", question=f"What was {MARKER}'s last blood pressure?")
    assert response.status_code == 502
    text = json_stream.getvalue()
    assert MARKER not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert any(
        line["logger"] == "scia.web.app"
        and line["level"] == "ERROR"
        and line["error_type"] == "RuntimeError"
        for line in lines
    )
