"""The B1 table: option (a) and option (b), per P07 scenario, from two committed reports.

    uv run python prototypes/b1-durable-engine/compare_b1.py m3m b1a

Cases lost = started minus closed. Duplicate effects = record rows past one per case plus
first notices past one per model case (from each case's counts in the report). Every
number in the B1 memo's results table comes from this script's output."""

import json
import sys
from pathlib import Path

RUNS = Path(__file__).resolve().parents[2] / "docs" / "devlog" / "sim-runs"


def load(run: str) -> dict:
    return json.loads((RUNS / run / "report.json").read_text())


def facts(s: dict) -> dict:
    dup = sum(max(c["writes"] - 1, 0) + max(c["notifies"].get("new", 0) - 1, 0)
              for c in s["cases"].values())
    failed = [c["name"] for c in s["checks"] if not c["passed"]]
    return {"lost": s["started"] - s["closed"], "dup": dup,
            "recover": s.get("time_to_recover_s"), "extra": s.get("extra_model_calls"),
            "result": "pass" if s["passed"] else "FAIL: " + ", ".join(failed)}


def main(a_run: str, b_run: str) -> None:
    a, b = load(a_run), load(b_run)
    b_by = {s["name"]: s for s in b["scenarios"]}
    na = {n["name"]: n["why"] for n in b.get("not_applicable", [])}
    print(f"| # | Scenario | (a) {a_run}: lost / dup / recover s / extra calls / result |"
          f" (b) {b_run}: lost / dup / recover s / extra calls / result |")
    print("|---|---|---|---|")
    totals = {"a": [0, 0], "b": [0, 0]}
    for s in a["scenarios"]:
        fa = facts(s)
        totals["a"][0] += fa["lost"]
        totals["a"][1] += fa["dup"]
        cell_a = f"{fa['lost']} / {fa['dup']} / {fa['recover']} / {fa['extra']} / {fa['result']}"
        if s["name"] in na:
            cell_b = f"N/A: {na[s['name']]}"
        else:
            fb = facts(b_by[s["name"]])
            totals["b"][0] += fb["lost"]
            totals["b"][1] += fb["dup"]
            cell_b = (f"{fb['lost']} / {fb['dup']} / {fb['recover']} / {fb['extra']} / "
                      f"{fb['result']}")
        print(f"| {s['number']:02d} | {s['name']} | {cell_a} | {cell_b} |")
    print(f"\nTotals: (a) lost {totals['a'][0]}, duplicates {totals['a'][1]};"
          f" (b) lost {totals['b'][0]}, duplicates {totals['b'][1]}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
