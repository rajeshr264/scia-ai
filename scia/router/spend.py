"""The daily spend cap (plan rule A4; spec docs/specs/cost-tracking.md rules 3 and 7 to 11).

Two ledgers with one interface: reserve before a call, settle or release after it.

- `SpendLedger`: a JSON file {day: {provider: usd}}, days in UTC, under an exclusive lock.
  One machine only. Kept for laptop runs with no Postgres.
- `PostgresSpendLedger` (M4 T0): one `spend` table shared by every scia-llm pod, the eval
  harness and the web app. A call first reserves its worst-case cost under an advisory lock;
  the reservation is refused when today's real spend plus open reservations plus this one
  would pass the cap. So callers spending at once cannot pass the cap together. Fake-model
  calls write rows too (real = false), priced at the list price, and never count."""

import fcntl
import json
import logging
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scia.store.db import INIT_LOCK, StoreUnavailable, connect

DAILY_CAP_USD = 5.0
SPEND_LOCK = 7_310_003  # pg_advisory_xact_lock key: one reservation at a time, all callers
log = logging.getLogger(__name__)

SPEND_SCHEMA = """
CREATE TABLE IF NOT EXISTS spend (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    day          TEXT NOT NULL,
    caller       TEXT NOT NULL,
    provider     TEXT NOT NULL,
    model        TEXT NOT NULL,
    request_id   TEXT NOT NULL,
    real         BOOLEAN NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('reserved', 'spent', 'released')),
    reserved_usd DOUBLE PRECISION NOT NULL,
    usd          DOUBLE PRECISION NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    settled_at   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS spend_day ON spend (day, real, status);
"""

# What counts toward the cap: money spent, plus money held by calls still in flight.
_COUNTED = """SELECT COALESCE(SUM(CASE WHEN status = 'spent' THEN usd
                                  WHEN status = 'reserved' THEN reserved_usd
                                  ELSE 0 END), 0)
              FROM spend WHERE day = ? AND real"""


class SpendCapReached(RuntimeError):
    """Today's real-model spend is at or over the cap: no more real calls today."""


def today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


@dataclass
class SpendLedger:
    path: Path
    cap_usd: float = DAILY_CAP_USD
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @staticmethod
    def today() -> str:
        return today()

    def _update(self, change: tuple[str, str, float] | None) -> dict[str, dict[str, float]]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self.path.open("a+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.seek(0)
            text = fh.read()
            data: dict[str, dict[str, float]] = json.loads(text) if text.strip() else {}
            if change:
                day, provider, usd = change
                day_spend = data.setdefault(day, {})
                day_spend[provider] = round(day_spend.get(provider, 0.0) + usd, 8)
                fh.seek(0)
                fh.truncate()
                json.dump(data, fh, indent=1, sort_keys=True)
            return data

    def total(self, day: str) -> float:
        return sum(self._update(None).get(day, {}).values())

    def check(self, day: str) -> None:
        spent = self.total(day)
        if spent >= self.cap_usd:
            raise SpendCapReached(f"spend on {day} is ${spent:.2f}, cap ${self.cap_usd:.2f}")

    def add(self, day: str, provider: str, usd: float) -> float:
        return sum(self._update((day, provider, usd))[day].values())

    # The shared interface. The file ledger keeps its old rule: refuse at the cap, add after.
    def reserve(self, day: str, provider: str, estimate_usd: float, *,
                request_id: str = "", model: str = "") -> Any:
        self.check(day)
        return (day, provider)

    def settle(self, token: Any, usd: float) -> None:
        day, provider = token
        self.add(day, provider, usd)

    def release(self, token: Any) -> None:
        return None


@dataclass
class PostgresSpendLedger:
    """One ledger for every caller (spec rules 7 to 11). `caller` names who spends, such as
    scia-llm/<pod>, scia-web/<pod> or eval-harness. `real` is False for the fake model."""

    url: str
    caller: str
    real: bool = True
    cap_usd: float = DAILY_CAP_USD

    def __post_init__(self) -> None:
        init_spend_table(self.url)

    @staticmethod
    def today() -> str:
        return today()

    def total(self, day: str) -> float:
        """Real money spent today plus money held by real calls still in flight."""
        with connect(self.url) as conn:
            return float(conn.execute(_COUNTED, (day,)).fetchone()[0])

    def check(self, day: str) -> None:
        if not self.real:
            return
        spent = self.total(day)
        if spent >= self.cap_usd:
            raise SpendCapReached(f"spend on {day} is ${spent:.2f}, cap ${self.cap_usd:.2f}")

    def reserve(self, day: str, provider: str, estimate_usd: float, *,
                request_id: str = "", model: str = "") -> int:
        """Hold estimate_usd for one call, or raise SpendCapReached. A down database raises
        StoreUnavailable: no reservation, no call (fail closed)."""
        with connect(self.url) as conn:
            conn.execute(f"SELECT pg_advisory_xact_lock({SPEND_LOCK})")
            if self.real:
                counted = float(conn.execute(_COUNTED, (day,)).fetchone()[0])
                if counted + estimate_usd > self.cap_usd:
                    conn.raw.rollback()
                    raise SpendCapReached(
                        f"spend on {day} is ${counted:.2f} with calls in flight; a call that"
                        f" may cost ${estimate_usd:.4f} would pass the cap ${self.cap_usd:.2f}")
            row = conn.execute(
                "INSERT INTO spend (day, caller, provider, model, request_id, real, status,"
                " reserved_usd) VALUES (?, ?, ?, ?, ?, ?, 'reserved', ?) RETURNING id",
                (day, self.caller, provider, model, request_id, self.real, estimate_usd),
            ).fetchone()
            conn.commit()
            return int(row[0])

    def _close(self, token: int, status: str, usd: float) -> None:
        try:
            with connect(self.url) as conn:
                conn.execute("UPDATE spend SET status = ?, usd = ?, settled_at = now()"
                             " WHERE id = ? AND status = 'reserved'", (status, usd, token))
                conn.commit()
        except StoreUnavailable:
            # The call already happened. Leave the row reserved: it keeps counting at its
            # worst case, which is never less than the real cost (rule 10).
            log.warning("spend row %s left reserved: Postgres unreachable", token)

    def settle(self, token: int, usd: float) -> None:
        self._close(token, "spent", usd)

    def release(self, token: int) -> None:
        """The call failed before a reply: nothing to pay."""
        self._close(token, "released", 0.0)

    def add(self, day: str, provider: str, usd: float) -> float:
        self.settle(self.reserve(day, provider, 0.0), usd)
        return self.total(day)

    def rows(self, day: str) -> list[dict[str, Any]]:
        with connect(self.url) as conn:
            return conn.fetch_dicts(
                "SELECT caller, provider, model, request_id, real, status, reserved_usd, usd"
                " FROM spend WHERE day = ? ORDER BY id", (day,))


def init_spend_table(url: str) -> None:
    with connect(url) as conn:
        conn.execute(f"SELECT pg_advisory_xact_lock({INIT_LOCK})")
        conn.execute(SPEND_SCHEMA)
        conn.commit()


def caller_name(role: str, environ: Mapping[str, str]) -> str:
    """role/<pod name> inside Kubernetes; the bare role elsewhere (no laptop host names)."""
    pod = environ.get("HOSTNAME") if environ.get("KUBERNETES_SERVICE_HOST") else None
    return f"{role}/{pod}" if pod else role


def ledger_from_env(environ: Mapping[str, str], role: str,
                    default_file: Path) -> SpendLedger | PostgresSpendLedger | None:
    """Postgres when SCIA_DATABASE_URL is set (fake calls write rows marked not real).
    Without it: the file ledger for real calls, none for the fake model."""
    fake = environ.get("SCIA_FAKE_MODEL") == "on"
    url = environ.get("SCIA_DATABASE_URL")
    if url:
        return PostgresSpendLedger(url, caller_name(role, environ), real=not fake)
    if fake:
        return None
    return SpendLedger(Path(environ.get("SCIA_SPEND_FILE", default_file)))
