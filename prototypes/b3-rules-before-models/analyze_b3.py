"""B3: accuracy, sensitivity and specificity per group across several paid runs.

Reads each run's committed report.json and writes one Markdown table. No model call.

    uv run prototypes/b3-rules-before-models/analyze_b3.py b3-paid-1 b3-paid-2 b3-paid-3
"""

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "docs" / "devlog" / "b3-runs"
POSITIVE = ("Affirmative", "Maybe")  # flagged for a hospitalist, as run_b3.py counts it
OWN_GROUPS = ("rule_beats_sick", "rule_clean", "clean", "single")
METRICS = ("accuracy", "sensitivity", "specificity")


def group_of(tag: str) -> str:
    """The four named tags stand alone; every other tag is pooled as "traps"."""
    return tag if tag in OWN_GROUPS else "traps"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for k successes in n, or None when n is 0."""
    if n == 0:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def counts(pairs: list[tuple[str, str]]) -> dict[str, tuple[int, int]]:
    """metric -> (successes, trials). Sensitivity over gold positives, specificity over
    gold negatives, accuracy over all three labels."""
    pos = [(g, p) for g, p in pairs if g in POSITIVE]
    neg = [(g, p) for g, p in pairs if g not in POSITIVE]
    return {"accuracy": (sum(g == p for g, p in pairs), len(pairs)),
            "sensitivity": (sum(p in POSITIVE for _, p in pos), len(pos)),
            "specificity": (sum(p not in POSITIVE for _, p in neg), len(neg))}


def per_run(report: dict, option: str) -> dict[str, dict[str, tuple[int, int]]]:
    """group -> metric -> (successes, trials) for one run and one option."""
    groups: dict[str, list[tuple[str, str]]] = {"overall": []}
    for case in report["cases"].values():
        pair = (case["gold"], case[option])
        groups["overall"].append(pair)
        groups.setdefault(group_of(case["tag"]), []).append(pair)
    return {g: counts(pairs) for g, pairs in groups.items()}


def cell(runs: list[dict[str, tuple[int, int]]], metric: str) -> str:
    """Mean rate, the spread (min to max) across runs, and the widest Wilson interval."""
    pairs = [r[metric] for r in runs]
    if pairs[0][1] == 0:
        return "n/a"
    rates = [k / n for k, n in pairs]
    bounds = [wilson(k, n) for k, n in pairs]
    low = min(b[0] for b in bounds if b)
    high = max(b[1] for b in bounds if b)
    return (f"{sum(rates) / len(rates):.3f} ({min(rates):.3f}–{max(rates):.3f}; "
            f"CI {low:.2f}–{high:.2f}; n {pairs[0][1]})")


def main(run_ids: list[str]) -> str:
    reports = [json.loads((RUNS / r / "report.json").read_text()) for r in run_ids]
    tags = sorted({c["tag"] for c in reports[0]["cases"].values()} - set(OWN_GROUPS))
    lines = [f"# B3 paid runs: {', '.join(run_ids)}", "",
             ("Made by `uv run prototypes/b3-rules-before-models/analyze_b3.py "
             f"{' '.join(run_ids)}` from the committed reports. Do not edit by hand."), "",
             ("Each cell: mean over the runs (min–max across runs; 95% Wilson interval, the "
             "widest of the runs; n cases per run). Flagged = Affirmative or Maybe. "
             f"\"traps\" pools every other tag: {', '.join(tags)}."), ""]
    for metric in METRICS:
        lines += [f"## {metric.capitalize()}", "",
                  "| Group | (a) rule screen, then model | (b) model for every case |",
                  "|---|---|---|"]
        a_runs = [per_run(r, "a") for r in reports]
        b_runs = [per_run(r, "b") for r in reports]
        for group in ("overall", *OWN_GROUPS, "traps"):
            lines.append(f"| {group} | {cell([r[group] for r in a_runs], metric)} | "
                         f"{cell([r[group] for r in b_runs], metric)} |")
        lines.append("")
    spend = sum(r["run"]["real_spend_usd"] for r in reports)
    lines.append(f"Real spend, these runs: ${spend:.4f}.")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ids = sys.argv[1:]
    text = main(ids)
    (RUNS / "paid-summary.md").write_text(text)
    print(text)
