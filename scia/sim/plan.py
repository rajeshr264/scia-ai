"""The pure parts of the simulator (simulation spec rules 1, 2, 11 and 12): scenario files,
seeded choices, the concurrency count, the open-workflow alert and the run compare.

Every choice comes from random.Random(f"{seed}:{scenario}"), so the same seed picks the same
cases, profiles and fault targets on every run, and one scenario's picks never shift
another's."""

import random
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

PROFILES = ("confirm", "override", "late", "never")
CASE_STATE_KEYS = ("model_label", "final_label", "review_status", "escalation_level",
                   "stop_reason", "writes", "notifies")


@dataclass(frozen=True)
class SimConfig:
    reminder_after_s: float
    escalate_after_s: float
    deadline_after_s: float
    llm_heartbeat_s: float
    fake_model_delay_s: float
    target_open: int
    burst: int
    alert_above: int
    model_slots: int
    clinicians: dict[str, float]


@dataclass(frozen=True)
class Scenario:
    number: int
    name: str
    what: str
    load: dict[str, Any]
    fault: dict[str, Any]
    checks: list[str]
    clinicians: dict[str, float] = field(default_factory=dict)


def load_config(path: Path) -> SimConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    timers = data["timers"]
    return SimConfig(
        reminder_after_s=float(timers["reminder_after_s"]),
        escalate_after_s=float(timers["escalate_after_s"]),
        deadline_after_s=float(timers["deadline_after_s"]),
        llm_heartbeat_s=float(data["llm_heartbeat_s"]),
        fake_model_delay_s=float(data["fake_model_delay_s"]),
        target_open=int(data["load"]["target_open"]), burst=int(data["load"]["burst"]),
        alert_above=int(data["alert"]["open_workflows_above"]),
        model_slots=int(data["model_slots"]), clinicians=dict(data["clinicians"]))


def load_scenarios(folder: Path) -> list[Scenario]:
    """Every NN-name.yaml in the folder, in number order. The name in the file must match."""
    out = []
    for path in sorted(folder.glob("*.yaml")):
        number, name = path.stem.split("-", 1)
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if data["name"] != name:
            raise ValueError(f"{path.name}: name {data['name']!r} does not match the file")
        out.append(Scenario(int(number), name, data["what"], dict(data["load"]),
                            dict(data["fault"]), list(data["checks"]),
                            dict(data.get("clinicians") or {})))
    return out


def rng_for(seed: int, scenario: str) -> random.Random:
    return random.Random(f"{seed}:{scenario}")  # str seeds hash with SHA-512: stable


def pick_cases(seed: int, scenario: str, n: int, pool: list[str]) -> list[str]:
    """n case IDs from the pool, in a seeded order. Sorted pool first, so file order can't
    change the pick."""
    return rng_for(seed, scenario).sample(sorted(pool), n)


def assign_profiles(seed: int, scenario: str, cases: list[str],
                    mix: dict[str, float]) -> dict[str, str]:
    """A clinician profile per case. Counts follow the mix (largest remainder), then a
    seeded shuffle decides who gets which."""
    unknown = set(mix) - set(PROFILES)
    if unknown:
        raise ValueError(f"unknown clinician profiles: {sorted(unknown)}")
    total = sum(mix.values())
    exact = {p: len(cases) * w / total for p, w in mix.items()}
    counts = {p: int(v) for p, v in exact.items()}
    by_remainder = sorted(mix, key=lambda p: (-(exact[p] - counts[p]), PROFILES.index(p)))
    for p in by_remainder[: len(cases) - sum(counts.values())]:
        counts[p] += 1
    profiles = [p for p in PROFILES for _ in range(counts.get(p, 0))]
    rng_for(seed, scenario + ":profiles").shuffle(profiles)
    return dict(zip(cases, profiles, strict=True))


def pick_targets(seed: int, scenario: str, cases: list[str], k: int) -> list[str]:
    return sorted(rng_for(seed, scenario + ":faults").sample(cases, k))


def max_concurrency(events: list[tuple[str, str, int, str, str]]) -> int:
    """Rows of (workflow_id, step, attempt, event, at). The most calls open at one moment.
    A call with a start and no end (cut off by a crash) is left out: its end is unknown."""
    starts: dict[tuple[str, str, int], str] = {}
    spans: list[tuple[str, str]] = []
    for wid, step, attempt, event, at in events:
        key = (wid, step, attempt)
        if event == "start":
            starts[key] = at
        elif event == "end" and key in starts:
            spans.append((starts.pop(key), at))
    points = sorted([(s, 1) for s, _ in spans] + [(e, -1) for _, e in spans],
                    key=lambda p: (p[0], p[1]))  # an end before a start at the same time
    best = open_now = 0
    for _, step_change in points:
        open_now += step_change
        best = max(best, open_now)
    return best


def alert_fires(open_workflows: int, above: int) -> bool:
    """The open-workflow alert (simulation spec rule 12): fires above the threshold."""
    return open_workflows > above


def seconds_between(start: str, end: str) -> float:
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def comparable(report: dict[str, Any]) -> dict[str, Any]:
    """What must match between two runs with the same seed (rule 11): pass/fail per check
    and the end state per case. Timings, IDs, retry counts and costs are left out."""
    return {s["name"]: {"checks": {c["name"]: c["passed"] for c in s["checks"]},
                        "cases": {cid: {k: st[k] for k in CASE_STATE_KEYS}
                                  for cid, st in sorted(s["cases"].items())}}
            for s in report["scenarios"]}


def compare(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    """Lines naming every difference; empty when the two runs gave the same result."""
    left, right = comparable(a), comparable(b)
    lines = []
    for name in sorted(set(left) | set(right)):
        if name not in left or name not in right:
            lines.append(f"{name}: only in {'second' if name not in left else 'first'} run")
            continue
        for part in ("checks", "cases"):
            x, y = left[name][part], right[name][part]
            for key in sorted(set(x) | set(y)):
                if x.get(key) != y.get(key):
                    lines.append(f"{name} {part} {key}: {x.get(key)} != {y.get(key)}")
    return lines
