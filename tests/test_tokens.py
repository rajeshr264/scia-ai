# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Unit tests for scia/auth/tokens.py. Spec: docs/specs/token.md."""

import base64
import hashlib
import hmac
import json

import pytest

from scia.auth.tokens import (
    MIN_SECRET_BYTES,
    TOKEN_LIFETIME_SECONDS,
    Identity,
    InvalidToken,
    issue_token,
    load_secret,
    verify_token,
)

SECRET = b"test-secret-" + b"x" * 32
OTHER_SECRET = b"other-secret-" + b"y" * 32
NOW = 1_800_000_000  # a fixed time, in Unix seconds


# --- Helpers that follow the spec's token format ---


def b64(data: bytes) -> str:
    """URL-safe base64 with the = padding removed."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(payload_part: str, secret: bytes = SECRET) -> str:
    """The signature part for an encoded payload."""
    return b64(hmac.new(secret, payload_part.encode("ascii"), hashlib.sha256).digest())


def make_token(payload_bytes: bytes, secret: bytes = SECRET) -> str:
    """A correctly signed token around any payload bytes."""
    payload_part = b64(payload_bytes)
    return f"{payload_part}.{sign(payload_part, secret)}"


def payload_of(token: str) -> dict:
    return json.loads(unb64(token.split(".")[0]))


def reason(token, now=NOW, secret=SECRET) -> str:
    """The reason verify_token gives for rejecting a token."""
    with pytest.raises(InvalidToken) as error:
        verify_token(token, secret, now=now)
    return error.value.reason


# --- Tests ---


def test_round_trip():
    """Test 1: a token verifies back to the identity it was issued for."""
    token = issue_token("s03", "nurse", SECRET, now=NOW)
    assert verify_token(token, SECRET, now=NOW) == Identity("s03", "nurse")


def test_round_trip_with_current_time():
    """Test 1: now defaults to the current time."""
    token = issue_token("s03", "nurse", SECRET)
    assert verify_token(token, SECRET) == Identity("s03", "nurse")


def test_payload_fields_and_lifetime():
    """Test 2: exactly four fields, and the token lasts the set lifetime."""
    payload = payload_of(issue_token("s03", "nurse", SECRET, now=NOW))
    assert set(payload) == {"user_id", "role", "iat", "exp"}
    assert payload["user_id"] == "s03"
    assert payload["role"] == "nurse"
    assert payload["iat"] == NOW
    assert payload["exp"] - payload["iat"] == TOKEN_LIFETIME_SECONDS == 900


@pytest.mark.parametrize("token", [None, ""], ids=["none", "empty"])
def test_missing(token):
    """Test 3."""
    assert reason(token) == "missing"


@pytest.mark.parametrize(
    "token",
    ["no-dot-here", "a.b.c", "a.b"],
    ids=["no_dot", "two_dots", "bad_base64"],
)
def test_malformed_shape(token):
    """Test 4. One base64 character can never decode, so "a.b" is bad base64."""
    assert reason(token) == "malformed"


def test_role_changed_to_physician():
    """Test 5: billing cannot make itself a physician."""
    token = issue_token("s05", "billing", SECRET, now=NOW)
    payload = payload_of(token)
    payload["role"] = "physician"
    old_signature = token.split(".")[1]
    forged = f"{b64(json.dumps(payload).encode())}.{old_signature}"
    assert reason(forged) == "bad_signature"


def test_signature_changed():
    """Test 6: a changed signature is rejected."""
    payload_part, signature = issue_token("s03", "nurse", SECRET, now=NOW).split(".")
    changed = sign(payload_part, OTHER_SECRET)
    assert changed != signature
    assert reason(f"{payload_part}.{changed}") == "bad_signature"


def test_other_secret():
    """Test 6: a token made with a different secret is rejected."""
    token = issue_token("s03", "nurse", OTHER_SECRET, now=NOW)
    assert reason(token) == "bad_signature"


@pytest.mark.parametrize(
    "payload_bytes",
    [
        b"not json",
        json.dumps({"user_id": "s03", "role": "nurse", "iat": NOW}).encode(),
        json.dumps(
            {"user_id": "s03", "role": "nurse", "iat": NOW, "exp": NOW + 900, "extra": 1}
        ).encode(),
    ],
    ids=["not_json", "missing_field", "extra_field"],
)
def test_signed_but_bad_payload(payload_bytes):
    """Test 7: a good signature around a bad payload is still malformed."""
    assert reason(make_token(payload_bytes)) == "malformed"


def test_valid_one_second_before_expiry():
    """Test 8."""
    token = issue_token("s03", "nurse", SECRET, now=NOW)
    assert verify_token(token, SECRET, now=NOW + 899) == Identity("s03", "nurse")


def test_expired_at_lifetime():
    """Test 8."""
    token = issue_token("s03", "nurse", SECRET, now=NOW)
    assert reason(token, now=NOW + 900) == "expired"


def test_signature_checked_before_expiry():
    """Test 9: changed and expired reports the change."""
    token = issue_token("s05", "billing", SECRET, now=NOW)
    payload = payload_of(token)
    payload["role"] = "physician"
    forged = f"{b64(json.dumps(payload).encode())}.{token.split('.')[1]}"
    assert reason(forged, now=NOW + 10_000) == "bad_signature"


def test_load_secret_missing(monkeypatch):
    """Test 10."""
    monkeypatch.delenv("SCIA_TOKEN_SECRET", raising=False)
    with pytest.raises(RuntimeError) as error:
        load_secret()
    assert "SCIA_TOKEN_SECRET" in str(error.value)


def test_load_secret_too_short(monkeypatch):
    """Test 10: the message names the variable, never the value."""
    short = "s" * (MIN_SECRET_BYTES - 1)
    monkeypatch.setenv("SCIA_TOKEN_SECRET", short)
    with pytest.raises(RuntimeError) as error:
        load_secret()
    assert "SCIA_TOKEN_SECRET" in str(error.value)
    assert short not in str(error.value)


def test_load_secret_ok(monkeypatch):
    """Test 10."""
    monkeypatch.setenv("SCIA_TOKEN_SECRET", "k" * MIN_SECRET_BYTES)
    assert load_secret() == b"k" * MIN_SECRET_BYTES
