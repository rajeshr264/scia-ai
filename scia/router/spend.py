"""The daily spend cap (plan rule A4; spec docs/specs/cost-tracking.md rule 3).

A JSON file {day: {provider: usd}}, days in UTC, read and written under an exclusive lock so
parallel callers on one machine never lose an addition. The fake model is never given one."""

import fcntl
import json
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

DAILY_CAP_USD = 5.0


class SpendCapReached(RuntimeError):
    """Today's real-model spend is at or over the cap: no more real calls today."""


@dataclass
class SpendLedger:
    path: Path
    cap_usd: float = DAILY_CAP_USD
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @staticmethod
    def today() -> str:
        return datetime.now(UTC).strftime("%Y-%m-%d")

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
