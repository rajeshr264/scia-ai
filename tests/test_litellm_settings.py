# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E1 change 3: LiteLLM settings at start-up. Spec: docs/specs/containerize-phase1.md."""

import logging

import litellm
import litellm._logging
import pytest

from scia.router.router import configure_litellm
from scia.web.app import create_app
from tests.test_web import SECRET, ScriptedModel, settings  # noqa: F401 - settings is a fixture

FLAGS = ("redact_messages_in_exceptions", "turn_off_message_logging", "suppress_debug_info")
LITELLM_LOGGERS = ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy")


@pytest.fixture(autouse=True)
def flags_off(monkeypatch):
    """Start each test with the three flags off and LiteLLM's own handler attached, as after
    import. monkeypatch puts the old values back; the handler lists are put back by hand."""
    for flag in FLAGS:
        monkeypatch.setattr(litellm, flag, False)
    saved = {name: list(logging.getLogger(name).handlers) for name in LITELLM_LOGGERS}
    for name in LITELLM_LOGGERS:
        logger = logging.getLogger(name)
        if litellm._logging.handler not in logger.handlers:
            logger.addHandler(litellm._logging.handler)
    yield
    for name, handlers in saved.items():
        logging.getLogger(name).handlers[:] = handlers


def test_turns_on_the_three_flags():
    configure_litellm({})
    for flag in FLAGS:
        assert getattr(litellm, flag) is True, flag


@pytest.mark.parametrize("value", ["WARNING", "ERROR", "INFO", ""])
def test_accepts_a_log_level_other_than_debug(value):
    configure_litellm({"LITELLM_LOG": value})
    assert litellm.redact_messages_in_exceptions is True


@pytest.mark.parametrize("value", ["DEBUG", "debug", "Debug", " DEBUG "])
def test_refuses_debug_logging(value):
    with pytest.raises(RuntimeError, match="LITELLM_LOG"):
        configure_litellm({"LITELLM_LOG": value})


def test_removes_litellms_own_stderr_handler():
    """LiteLLM adds a plain-text stderr handler at import, after uvicorn's --log-config has
    run. Removing it leaves only SCIA's logging setup (E4) for LiteLLM's lines."""
    configure_litellm({})
    for name in LITELLM_LOGGERS:
        assert litellm._logging.handler not in logging.getLogger(name).handlers, name


def test_keeps_other_handlers_on_litellms_loggers():
    other = logging.StreamHandler()
    logging.getLogger("LiteLLM").addHandler(other)
    configure_litellm({})
    assert other in logging.getLogger("LiteLLM").handlers


def test_create_app_turns_on_the_flags(settings):  # noqa: F811
    create_app(settings, secret=SECRET, complete=ScriptedModel())
    for flag in FLAGS:
        assert getattr(litellm, flag) is True, flag


def test_create_app_refuses_debug_logging(settings, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LITELLM_LOG", "DEBUG")
    with pytest.raises(RuntimeError, match="LITELLM_LOG"):
        create_app(settings, secret=SECRET, complete=ScriptedModel())
