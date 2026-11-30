# Spec: token

Approved by the Developer on 2026-11-22.

**Goal.** The server can issue a signed token holding a user ID and role, and can reject a token that is missing, broken, changed or expired. This covers R2 and the token part of R1. It is also the PRD's "automatic logoff" safeguard: a token stops working after a set time.

The token is built with Python's own `hmac`, `hashlib`, `base64` and `json` modules ([ADR-004](../adr/004-identity.md) sub-question 1). No new packages.

## Files

| File | What it holds |
|---|---|
| `scia/auth/__init__.py` | Empty |
| `scia/auth/tokens.py` | The code below |
| `tests/test_tokens.py` | Unit tests |

The file is `tokens.py`, not `token.py`, because Python has a standard module named `token`.

## Token format

```
<payload>.<signature>
```

- **payload:** the JSON text `{"user_id": ..., "role": ..., "iat": ..., "exp": ...}`, encoded as URL-safe base64 with the `=` padding removed. `iat` is the time the token was issued and `exp` is when it expires, both in whole Unix seconds.
- **signature:** HMAC-SHA256, keyed with the secret, of the encoded payload (the text before the dot). Encoded the same way as the payload.

The token holds no patient data and no staff name.

## Code

```python
TOKEN_LIFETIME_SECONDS = 15 * 60
MIN_SECRET_BYTES = 32

class InvalidToken(Exception):
    """Raised by verify_token. InvalidToken("expired").reason == "expired".
    The reason is one of: "missing", "malformed", "bad_signature", "expired"."""

@dataclass(frozen=True)
class Identity:
    user_id: str
    role: str

def issue_token(user_id: str, role: str, secret: bytes, now: int | None = None) -> str:
    """Return a signed token that expires TOKEN_LIFETIME_SECONDS after now."""

def verify_token(token: str | None, secret: bytes, now: int | None = None) -> Identity:
    """Return the Identity in a valid token, or raise InvalidToken."""

def load_secret() -> bytes:
    """Read SCIA_TOKEN_SECRET from the environment. Raise RuntimeError if it is
    missing or shorter than MIN_SECRET_BYTES. The message names the variable,
    never its value."""
```

`now` defaults to the current time. Tests pass a fixed `now`, so expiry can be tested without waiting 15 minutes.

## The order verify_token checks in

1. **missing:** the token is `None` or empty.
2. **malformed:** there isn't exactly one `.`, or either part can't be decoded from base64.
3. **bad_signature:** the signature doesn't match. Compared with `hmac.compare_digest`, not `==`, so the time a check takes gives nothing away.
4. **malformed:** the signature is good, but the payload isn't JSON or doesn't have exactly the four fields.
5. **expired:** `now >= exp`.

The signature is checked before anything in the payload is read or trusted. A changed token is reported as changed, even if it is also expired.

## Decisions

- **Lifetime: 15 minutes,** a common clinical workstation timeout. The 10-minute demo fits inside one login. No sliding renewal: after 15 minutes the user picks their name again.
- **The secret is an argument,** not read inside `issue_token` and `verify_token`, so the functions are easy to test. The server calls `load_secret()` once at start-up.
- **The secret comes from `SCIA_TOKEN_SECRET`,** like the API key. It is never printed or written to a file. To make one:
  ```
  uv run python -c "import secrets; print(secrets.token_hex(32))"
  ```
- **One exception with a reason,** not four exception types. The guard (module 5) writes the reason into the audit record.

## Tests the spec implies

1. A token issued for `s03`/`nurse` verifies back to `Identity("s03", "nurse")`.
2. The payload has exactly the fields `user_id`, `role`, `iat` and `exp`, and `exp - iat == TOKEN_LIFETIME_SECONDS`.
3. `None` and `""` raise `missing`.
4. No dot, two dots, or bad base64 raise `malformed`.
5. Changing the role from `billing` to `physician`, keeping the old signature, raises `bad_signature`.
6. A changed signature raises `bad_signature`. So does a token made with a different secret.
7. A correctly signed payload that isn't JSON, or is missing a field, raises `malformed`.
8. Expiry boundary: at `iat + 899` the token is valid; at `iat + 900` it raises `expired`.
9. A token that is both changed and expired raises `bad_signature`, so the signature is checked first.
10. `load_secret()` raises when the variable is missing or shorter than 32 bytes, with a message that names the variable and does not hold the value. It returns the bytes when the secret is long enough.

## Out of scope

The login page and looking up a staff member's role (web module), how the token travels (header or cookie), logout, revoking a token, renewal, checking that the user still exists, and the guard.

## The check that proves it works

```
uv run pytest tests/test_tokens.py
```

All tests pass, including test 5: a billing token with its role changed to physician is rejected.
