# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Issue and check signed login tokens (R1, R2).

Format: <payload>.<signature>, both URL-safe base64 without = padding.
The signature is HMAC-SHA256 of the encoded payload, keyed with the secret.

Spec: docs/specs/token.md
"""

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass

TOKEN_LIFETIME_SECONDS = 15 * 60
MIN_SECRET_BYTES = 32
SECRET_ENV_VAR = "SCIA_TOKEN_SECRET"
PAYLOAD_FIELDS = {"user_id", "role", "iat", "exp"}

class InvalidToken(Exception):
    """Raised by verify_token. InvalidToken("expired").reason == "expired".
    The reason is one of: "missing", "malformed", "bad_signature", "expired"."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason

@dataclass(frozen=True)
class Identity:
    """Who the token belongs to. frozen=True: it can't be changed after it is made."""

    user_id: str
    role: str


# --- Small helpers. The functions below use them, so write these first. ---


def _b64encode(data: bytes) -> str:
    """URL-safe base64 of data, with the = padding removed, as text."""
    # 2a. base64.urlsafe_b64encode(data) returns bytes that end in = padding.
    # 2b. Strip the b"=" from the right and turn the bytes into text (.decode("ascii")).
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

def _b64decode(text: str) -> bytes:
    """Undo _b64encode. Raise ValueError if text is not valid base64."""
    # 3a. Put the padding back: add "=" * (-len(text) % 4) to the end.
    # 3b. Decode strictly, so stray characters raise instead of being skipped:
    padded = text + "=" * (-len(text) % 4)
    return base64.b64decode(padded, altchars=b"-_", validate=True)

def _sign(payload_part: str, secret: bytes) -> str:
    """The signature part for an encoded payload."""
    # 4a. hmac.new(key, message, hashlib.sha256).digest() gives the raw signature.
    #     The key is secret; the message is payload_part turned into bytes (ASCII).
    # 4b. Return it run through _b64encode.
    digest = hmac.new(secret, payload_part.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(digest)

# --- The three functions in the spec ---


def issue_token(user_id: str, role: str, secret: bytes, now: int | None = None) -> str:
    """Return a signed token that expires TOKEN_LIFETIME_SECONDS after now."""
    # 5a. If now is None, use the current time in whole seconds.
    if now is None:
        now = int(time.time())
    # 5b. Build the payload dict.
    payload = {
              "user_id": user_id,
              "role": role,
              "iat": now,
              "exp": now + TOKEN_LIFETIME_SECONDS,
          }
    # 5c. Dict -> JSON text -> bytes -> base64 text.
    payload_part = _b64encode(json.dumps(payload).encode("utf-8"))
    # 5d. Payload, a dot, then its signature.
    return f"{payload_part}.{_sign(payload_part, secret)}"

def verify_token(token: str | None, secret: bytes, now: int | None = None) -> Identity:
    """Return the Identity in a valid token, or raise InvalidToken."""
    # Check in the spec's order. Never read the payload before 6d passes.
    # 6a. missing
    if not token:
        raise InvalidToken("missing")

    # 6b. malformed: exactly one dot
    parts = token.split(".")
    if len(parts) != 2:
        raise InvalidToken("malformed")
    payload_part, signature_part = parts

    # 6c. malformed: both parts must be valid base64
    try:
        payload_bytes = _b64decode(payload_part)
        _b64decode(signature_part)
    except ValueError:
        raise InvalidToken("malformed") from None

    # 6d. bad_signature: checked before anything in the payload is trusted
    expected = _sign(payload_part, secret)
    if not hmac.compare_digest(expected, signature_part):
        raise InvalidToken("bad_signature")

    # 6e. malformed: the payload must be a JSON object with exactly the four fields
    try:
        payload = json.loads(payload_bytes)
    except ValueError:
        raise InvalidToken("malformed") from None
    if not isinstance(payload, dict) or set(payload) != PAYLOAD_FIELDS:
        raise InvalidToken("malformed")

    # 6f. The time to check against
    if now is None:
        now = int(time.time())

    # 6g. expired
    if now >= payload["exp"]:
        raise InvalidToken("expired")

    # 6h. Valid: say who the token belongs to
    return Identity(user_id=payload["user_id"], role=payload["role"])


def load_secret() -> bytes:
    """Read SCIA_TOKEN_SECRET from the environment. Raise RuntimeError if it is
    missing or shorter than MIN_SECRET_BYTES. The message names the variable,
    never its value."""
    # 7a. Read the variable; None means it is not set.
    value = os.environ.get(SECRET_ENV_VAR)
    if value is None:
        raise RuntimeError(
                  f"{SECRET_ENV_VAR} is not set. Make one with: "
                  'uv run python -c "import secrets; print(secrets.token_hex(32))"'
              )
    # 7b. The HMAC key must be bytes.
    secret = value.encode("utf-8")
    # 7c. Too short: name the variable and the minimum, never the value.
    if len(secret) < MIN_SECRET_BYTES:
        raise RuntimeError(
                  f"{SECRET_ENV_VAR} must be at least {MIN_SECRET_BYTES} bytes long."
              )
    # 7d.
    return secret
