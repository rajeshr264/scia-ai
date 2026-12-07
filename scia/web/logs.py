# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""JSON log lines for stdout, with no patient fields (E1 change 2).

Spec: docs/specs/containerize-phase1.md, section E4. One JSON object per line. Every line
has time, level, logger and event. Only the fields in ALLOWED_FIELDS may be added, and only
plain values. The message's %s arguments, the exception text and the traceback never reach
a line. The image writes log_config() to a JSON file and passes it to uvicorn --log-config.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

ALLOWED_FIELDS = (
    "request_id",
    "method",
    "path",
    "status",
    "duration_ms",
    "model_alias",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "error_type",
    # P06 (docs/specs/triage-telemetry.md rule 7): IDs only, never patient text.
    "case_id",
    "workflow_id",
    "trace_id",
    "span_id",
    "step",
    "attempt",
    "outcome",
)
PLAIN = (str, int, float, bool, type(None))
ACCESS_LOGGER = "uvicorn.access"
FORMATTER_PATH = "scia.web.logs.JsonFormatter"
LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "LiteLLM", "LiteLLM Router")
LITELLM_PREFIX = "LiteLLM"
LITELLM_EVENT = "litellm_log"  # LiteLLM writes values into its message text with f-strings


class JsonFormatter(logging.Formatter):
    """Turns one log record into one JSON line, keeping only allowed fields."""

    def format(self, record: logging.LogRecord) -> str:
        """One JSON object, no newline inside."""
        # L1a. The four fields every line has:
        #        "time":   datetime.fromtimestamp(record.created, UTC).isoformat()
        #        "level":  record.levelname
        #        "logger": record.name
        #        "event":  record.msg if it is a str, else type(record.msg).__name__
        #      Never record.getMessage(): it fills in the %s arguments, and an argument
        #      may hold patient text.
        #      One exception: if record.name starts with LITELLM_PREFIX, "event" is
        #      LITELLM_EVENT. LiteLLM builds its messages with f-strings, so its message
        #      text itself can hold a prompt.
        if record.name.startswith(LITELLM_PREFIX):
            event = LITELLM_EVENT
        elif isinstance(record.msg, str):
            event = record.msg
        else:
            event = type(record.msg).__name__  # e.g. "dict", never the dict itself
        # "dict[str, Any]" tells the type checker: text keys, any kind of value.
        line: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": event,
        }
        # L1b. For each name in ALLOWED_FIELDS: if the record has it (getattr with a
        #      default) and the value is one of PLAIN (isinstance), copy it in.
        #      Anything else on the record, or a value that isn't plain, is left out.
        #      extra={...} in a log call sets attributes on the record, so hasattr finds them.
        for name in ALLOWED_FIELDS:
            if hasattr(record, name):
                value = getattr(record, name)
                if isinstance(value, PLAIN):  # isinstance takes a tuple of types
                    line[name] = value
        # L1c. If record.exc_info is set: "error_type" = record.exc_info[0].__name__.
        #      No message, no traceback. exc_info is (class, exception, traceback).
        if record.exc_info and record.exc_info[0] is not None:
            line["error_type"] = record.exc_info[0].__name__
        # L1d. If record.name == ACCESS_LOGGER and record.args is a tuple of 5 items:
        #      they are (client, method, path, http_version, status). Copy method, path
        #      and status. Drop the client address.
        #      A leading _ in a name means "unpacked but not used".
        args = record.args
        if record.name == ACCESS_LOGGER and isinstance(args, tuple) and len(args) == 5:
            _client, method, path, _http_version, status = args
            line["method"] = method
            line["path"] = path
            line["status"] = status
        # L1e. Return json.dumps(the dict). json.dumps writes no newline.
        return json.dumps(line)


def log_config() -> dict[str, Any]:
    """A logging.config.dictConfig dictionary: every line through JsonFormatter, to stdout."""
    # L2a. Return a dict with:
    #        "version": 1, "disable_existing_loggers": False,
    #        "formatters": {"json": {"()": FORMATTER_PATH}},
    #        "handlers": {"stdout": {"class": "logging.StreamHandler",
    #                                "formatter": "json", "stream": "ext://sys.stdout"}},
    #        "loggers": one entry per name in LOGGERS:
    #                   {"handlers": ["stdout"], "level": "INFO", "propagate": False},
    #                   except "level": "WARNING" for names starting with LITELLM_PREFIX,
    #        "root": {"handlers": ["stdout"], "level": "INFO"}
    #      propagate False stops a line printing twice through the root logger.
    #      The loggers dict is a dict comprehension: one entry per name, in one expression.
    loggers = {
        name: {
            "handlers": ["stdout"],
            "level": "WARNING" if name.startswith(LITELLM_PREFIX) else "INFO",
            "propagate": False,  # stops a line printing twice through the root logger
        }
        for name in LOGGERS
    }
    return {
        "version": 1,
        "disable_existing_loggers": False,
        # "()" tells dictConfig which class to build, by its import path.
        "formatters": {"json": {"()": FORMATTER_PATH}},
        "handlers": {
            "stdout": {
                "class": "logging.StreamHandler",
                "formatter": "json",
                "stream": "ext://sys.stdout",  # "ext://" means a Python object, here sys.stdout
            },
        },
        "loggers": loggers,
        "root": {"handlers": ["stdout"], "level": "INFO"},
    }
