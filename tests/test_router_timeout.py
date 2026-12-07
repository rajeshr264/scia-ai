# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""E1 change 5: a model call timeout. Spec: docs/specs/containerize-phase1.md."""

from pathlib import Path

import pytest

from scia.router.router import call_model, init_router_db, load_router_config
from tests.test_web import ScriptedModel, text_response

BASE = (
    "default: haiku\n"
    "models:\n"
    "  haiku:\n"
    "    litellm_name: anthropic/claude-haiku-5-5\n"
    "    input_per_million: 0.10\n"
    "    output_per_million: 0.50\n"
    "    max_tokens: 1024\n"
)


def write_config(tmp_path: Path, extra: str = "") -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(BASE + extra, encoding="utf-8")
    return path


def test_timeout_is_none_when_missing(tmp_path):
    config = load_router_config(write_config(tmp_path))
    assert config.models["haiku"].timeout_seconds is None


@pytest.mark.parametrize(("text", "expected"), [("30", 30.0), ("12.5", 12.5)])
def test_timeout_is_read_as_a_float(tmp_path, text, expected):
    config = load_router_config(write_config(tmp_path, f"    timeout_seconds: {text}\n"))
    value = config.models["haiku"].timeout_seconds
    assert value == expected
    assert isinstance(value, float)


@pytest.mark.parametrize("text", ["0", "-5", "true", '"30"'])
def test_a_bad_timeout_is_refused(tmp_path, text):
    with pytest.raises(ValueError, match="timeout_seconds"):
        load_router_config(write_config(tmp_path, f"    timeout_seconds: {text}\n"))


def test_the_real_models_file_still_loads():
    root = Path(__file__).resolve().parent.parent
    config = load_router_config(root / "config" / "models.yaml")
    assert config.models["haiku"].timeout_seconds == 30.0  # approved 2026-12-06


def _call(tmp_path: Path, extra: str) -> dict[str, object]:
    config = load_router_config(write_config(tmp_path, extra))
    db = tmp_path / "router.db"
    init_router_db(db)
    fake = ScriptedModel()
    fake.replies = [text_response()]
    call_model(config, db, "req-1", [{"role": "user", "content": "hi"}], complete=fake)
    return fake.calls[0]


def test_call_model_passes_the_timeout(tmp_path):
    assert _call(tmp_path, "    timeout_seconds: 30\n")["timeout"] == 30.0


def test_call_model_sends_no_timeout_when_unset(tmp_path):
    assert "timeout" not in _call(tmp_path, "")
