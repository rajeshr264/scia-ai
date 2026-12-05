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
        # L1b. For each name in ALLOWED_FIELDS: if the record has it (getattr with a
        #      default) and the value is one of PLAIN (isinstance), copy it in.
        #      Anything else on the record, or a value that isn't plain, is left out.
        # L1c. If record.exc_info is set: "error_type" = record.exc_info[0].__name__.
        #      No message, no traceback.
        # L1d. If record.name == ACCESS_LOGGER and record.args is a tuple of 5 items:
        #      they are (client, method, path, http_version, status). Copy method, path
        #      and status. Drop the client address.
        # L1e. Return json.dumps(the dict). json.dumps writes no newline.
        raise NotImplementedError("E1 change 2: JsonFormatter.format")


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
    raise NotImplementedError("E1 change 2: log_config")
