"""Bake-off B3: rule screen then model (a), or the model for every case (b).

    uv run prototypes/b3-rules-before-models/run_b3.py --run-id b3-fake-1           # fake
    uv run prototypes/b3-rules-before-models/run_b3.py --run-id b3-paid-1 --real \\
        --budget 2.50 --seed 7                                                        # paid

Both options run SCIA's own triage and parse calls through the router (R9) and the shared
spend ledger (M4 T0). Option (a) is P04's code: rules R1 to R4 on the structured fields,
then the model on the note and medications. Option (b) is the strongest fair version: no
code rules, and the model gets the rules and the four structured fields in its prompt.
Without them it could never get the 18 sick-but-excluded cases right.

The fake model's own token counts are fixed (10 in, 20 out), so a fake run sets each reply's
input tokens from LiteLLM's local token counter, and its output tokens from the fake text.
A fake run's labels come from a keyword table: its accuracy is never reported.

The report holds case IDs, labels, tags and counts only: no note text, no quotes."""

import argparse
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import litellm

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scia.provenance import provenance_line, run_provenance
from scia.router.router import call_model, init_router_db, load_router_config
from scia.router.spend import ledger_from_env
from scia.triage import rules
from scia.triage.fake import fake_parse_completion, fake_triage_completion
from scia.triage.model import facts_from_case
from scia.triage.prompts import TRIAGE_SYSTEM, parse_messages, triage_messages

POSITIVE = ("Affirmative", "Maybe")  # flagged for a hospitalist, as the paper counts it
RULES_TEXT = """
Before the rubric, apply these rules to the structured fields. If any rule applies, the
label is Negative whatever the note says, and the reason is the rule ID:
R1 admission is outpatient; R2 location is not main_hospital; R3 managing group is
external_group; R4 planned post-op level is icu."""
B_SYSTEM = TRIAGE_SYSTEM.replace("Read the pre-op note and the medication list.",
                                 "Read the structured fields, the pre-op note and the "
                                 "medication list.") + RULES_TEXT


def b_messages(case: dict[str, Any]) -> list[dict[str, str]]:
    meds = ", ".join(case["medications"]) or "none"
    fields = (f"admission: {case['admission']}; location: {case['location']}; managing group:"
              f" {case['managing_group']}; planned post-op level: "
              f"{case['planned_post_op_level']}")
    return [{"role": "system", "content": B_SYSTEM},
            {"role": "user", "content": f"Structured fields: {fields}\nPre-op note: "
                                        f"{case['pre_op_note']}\nMedications: {meds}"}]


def counted(fake: Any) -> Any:
    """A fake completion whose usage holds realistic token counts (see the module note)."""
    def complete(**kwargs: Any) -> Any:
        reply = fake(**kwargs)
        reply.usage.prompt_tokens = litellm.token_counter(model=kwargs["model"],
                                                          messages=kwargs["messages"])
        reply.usage.completion_tokens = litellm.token_counter(
            model=kwargs["model"], text=reply.choices[0].message.content or "")
        return reply
    return complete


def stratified(cases: list[dict[str, Any]], n: int, seed: int) -> list[dict[str, Any]]:
    """n cases, every tag kept in proportion (at least one each), same pick for a seed."""
    if n >= len(cases):
        return cases
    rng = random.Random(seed)
    by_tag: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in sorted(cases, key=lambda c: c["case_id"]):
        by_tag[c["tag"]].append(c)
    picked = []
    for tag, group in sorted(by_tag.items()):
        k = max(1, round(n * len(group) / len(cases)))
        picked += rng.sample(group, min(k, len(group)))
    return sorted(picked, key=lambda c: c["case_id"])


class Runner:
    def __init__(self, real: bool, run_id: str) -> None:
        self.router = load_router_config(ROOT / "config" / "models.yaml")
        self.log = ROOT / "data" / ("" if real else "fake") / f"b3-router-{run_id}.db"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        init_router_db(self.log)
        env = dict(os.environ, **({} if real else {"SCIA_FAKE_MODEL": "on"}))
        self.spend = ledger_from_env(env, "b3-bakeoff", ROOT / "data" / "spend.json")
        self.triage = litellm.completion if real else counted(fake_triage_completion)
        self.parse = litellm.completion if real else counted(fake_parse_completion)
        self.run_id = run_id

    def model(self, case_id: str, option: str, messages: list[dict[str, str]]) -> dict:
        rid = f"{self.run_id}/{option}/{case_id}"
        t = call_model(self.router, self.log, f"{rid}/llm_triage", messages,
                       complete=self.triage, spend=self.spend)
        p = call_model(self.router, self.log, f"{rid}/llm_parse", parse_messages(t.text or ""),
                       complete=self.parse, spend=self.spend)
        label, reasons, _, ok = rules.parse_reply(p.text or "")
        return {"label": label, "reasons": reasons, "parse_ok": ok, "calls": 2,
                "in": t.input_tokens + p.input_tokens, "out": t.output_tokens + p.output_tokens,
                "cost": t.cost_usd + p.cost_usd}

    def option_a(self, case: dict[str, Any]) -> dict:
        rule = rules.rule_screen(facts_from_case(case))
        if rule:
            return {"label": "Negative", "reasons": [rule], "parse_ok": None, "calls": 0,
                    "in": 0, "out": 0, "cost": 0.0, "route": f"rule:{rule}"}
        out = self.model(case["case_id"], "a",
                         triage_messages(case["pre_op_note"], case["medications"]))
        return out | {"route": "model"}

    def option_b(self, case: dict[str, Any]) -> dict:
        return self.model(case["case_id"], "b", b_messages(case)) | {"route": "model"}


def rates(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Accuracy (three labels) and sensitivity and specificity (flagged or not)."""
    n = len(pairs)
    tp = sum(g in POSITIVE and p in POSITIVE for g, p in pairs)
    fn = sum(g in POSITIVE and p not in POSITIVE for g, p in pairs)
    tn = sum(g not in POSITIVE and p not in POSITIVE for g, p in pairs)
    fp = sum(g not in POSITIVE and p in POSITIVE for g, p in pairs)
    return {"n": n, "accuracy": round(sum(g == p for g, p in pairs) / n, 3) if n else None,
            "sensitivity": round(tp / (tp + fn), 3) if tp + fn else None,
            "specificity": round(tn / (tn + fp), 3) if tn + fp else None,
            "tp": tp, "fn": fn, "tn": tn, "fp": fp}


def summarize(cases: list[dict[str, Any]], results: dict[str, dict[str, dict]],
              real: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for option, per_case in results.items():
        rows = list(per_case.values())
        n = len(rows)
        calls = sum(r["calls"] for r in rows)
        summary: dict[str, Any] = {
            "cases": n, "model_calls": calls,
            "model_calls_per_100_cases": round(100 * calls / n, 1),
            "input_tokens": sum(r["in"] for r in rows),
            "output_tokens": sum(r["out"] for r in rows),
            "cost_usd": round(sum(r["cost"] for r in rows), 6),
            "cost_per_case_usd": round(sum(r["cost"] for r in rows) / n, 6),
            "parse_failures": sum(r["parse_ok"] is False for r in rows),
            "routes": dict(Counter(r["route"].split(":")[0] for r in rows)),
            "labels": dict(Counter(r["label"] for r in rows)),
        }
        if real:
            gold = {c["case_id"]: c for c in cases}
            pairs = [(gold[c]["label"], r["label"]) for c, r in per_case.items()]
            summary["overall"] = rates(pairs)
            by_tag: dict[str, list] = defaultdict(list)
            for c, r in per_case.items():
                by_tag[gold[c]["tag"]].append((gold[c]["label"], r["label"]))
            summary["by_tag"] = {t: rates(p) for t, p in sorted(by_tag.items())}
        out[option] = summary
    return out


def estimate(fake_report: dict[str, Any], budget: float) -> dict[str, Any]:
    """Cost of a paid run from the bundled LiteLLM price and a fake run's token counts.
    Output is priced at max_tokens per call (the worst case), and also at the fake run's
    output counts (a floor: real replies are longer than the fake's)."""
    router = load_router_config(ROOT / "config" / "models.yaml")
    m = router.models[router.default]
    price = litellm.model_cost[m.litellm_name.split("/", 1)[1]]
    pin, pout = price["input_cost_per_token"], price["output_cost_per_token"]
    o = fake_report["options"]
    cases = o["a"]["cases"]
    calls = o["a"]["model_calls"] + o["b"]["model_calls"]
    tokens_in = o["a"]["input_tokens"] + o["b"]["input_tokens"]
    worst = tokens_in * pin + calls * m.max_tokens * pout
    floor = tokens_in * pin + (o["a"]["output_tokens"] + o["b"]["output_tokens"]) * pout
    fits = min(cases, int(cases * budget / worst)) if worst else cases
    per_option = {
        k: {"worst_case_usd": round(v["input_tokens"] * pin
                                    + v["model_calls"] * m.max_tokens * pout, 6),
            "worst_case_per_case_usd": round((v["input_tokens"] * pin + v["model_calls"]
                                              * m.max_tokens * pout) / cases, 6),
            "floor_usd": round(v["input_tokens"] * pin + v["output_tokens"] * pout, 6)}
        for k, v in o.items()}
    return {"per_option": per_option, "model": m.litellm_name, "input_per_token": pin,
            "output_per_token": pout,
            "fake_run": fake_report["run"]["run_id"], "cases": cases, "calls": calls,
            "input_tokens": tokens_in, "max_tokens": m.max_tokens,
            "worst_case_usd": round(worst, 4), "floor_usd": round(floor, 4),
            "budget_usd": budget, "cases_that_fit": fits}


def render(report: dict[str, Any]) -> str:
    r = report["run"]
    lines = [f"# B3 run {r['run_id']}", "",
             f"- Command: `{r['command']}`", (f"- Model: {r['model']} ({r['mode']}); seed "
             f"{r['seed']}; cases {r['cases']}; started {r['started_at']}; "
             f"{r['seconds']} s"), f"- Real spend in this run: ${r['real_spend_usd']:.4f}",
             f"- {provenance_line(r)}", "",
             "| Metric | (a) rule screen, then model | (b) model for every case |",
             "|---|---|---|"]
    a, b = report["options"]["a"], report["options"]["b"]
    for key in ("cases", "model_calls", "model_calls_per_100_cases", "input_tokens",
                "output_tokens", "cost_usd", "cost_per_case_usd", "parse_failures",
                "routes", "labels"):
        lines.append(f"| {key} | {a[key]} | {b[key]} |")
    if "overall" in a:
        for key in ("accuracy", "sensitivity", "specificity"):
            lines.append(f"| {key} (overall) | {a['overall'][key]} | {b['overall'][key]} |")
        lines += ["", ("Per tag (accuracy / sensitivity / specificity; n/a: no case of that "
                      "kind in the tag)"), "", "| Tag | n | (a) | (b) |", "|---|---|---|---|"]
        for tag in a["by_tag"]:
            def cell(x: dict) -> str:
                return " / ".join("n/a" if x[k] is None else f"{x[k]:.2f}"
                                  for k in ("accuracy", "sensitivity", "specificity"))
            lines.append(f"| {tag} | {a['by_tag'][tag]['n']} | {cell(a['by_tag'][tag])} | "
                         f"{cell(b['by_tag'][tag])} |")
    else:
        lines += ["", ("Fake model: labels come from a keyword table, so accuracy is not "
                      "reported.")]
    if report.get("estimate"):
        e = report["estimate"]
        lines += ["", "## Paid-run estimate", "",
                  (f"From fake run {e['fake_run']}: {e['calls']} calls, {e['input_tokens']} "
                  f"input tokens for {e['cases']} cases; bundled LiteLLM price "
                  f"${e['input_per_token'] * 1e6:.2f} / ${e['output_per_token'] * 1e6:.2f} "
                  f"per million (in / out); output at max_tokens {e['max_tokens']}."),
                  (f"Worst case ${e['worst_case_usd']}; floor ${e['floor_usd']}; budget "
                  f"${e['budget_usd']}: {e['cases_that_fit']} cases fit."), "",
                  "| Option | worst case | worst case per case | floor |", "|---|---|---|---|",
                  *(f"| ({k}) | ${v['worst_case_usd']} | ${v['worst_case_per_case_usd']} | "
                    f"${v['floor_usd']} |" for k, v in e["per_option"].items())]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run-id", required=True)
    p.add_argument("--real", action="store_true", help="the paid run (needs the API key)")
    p.add_argument("--budget", type=float, default=2.50)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--sample", type=int, help="cases; default all 200 (fake) or what fits")
    p.add_argument("--estimate-from", help="a fake run ID: write the paid-run estimate only")
    args = p.parse_args(argv)
    out = ROOT / "docs" / "devlog" / "b3-runs" / args.run_id
    cases = [json.loads(line) for line in
             (ROOT / "data" / "eval" / "scm_cases.jsonl").read_text().splitlines()]
    if args.estimate_from:
        fake = json.loads((out.parent / args.estimate_from / "report.json").read_text())
        print(json.dumps(estimate(fake, args.budget), indent=1))
        return 0
    if out.exists():
        raise SystemExit(f"run ID {args.run_id} was used before; pick a new one")
    if args.real and not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("the paid run needs ANTHROPIC_API_KEY in the environment")
    n = args.sample or len(cases)
    picked = stratified(cases, n, args.seed)
    runner = Runner(args.real, args.run_id)
    t0 = time.monotonic()
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    results: dict[str, dict[str, dict]] = {"a": {}, "b": {}}
    with ThreadPoolExecutor(5) as pool:
        for option, fn in (("a", runner.option_a), ("b", runner.option_b)):
            for case, res in zip(picked, pool.map(fn, picked), strict=True):
                results[option][case["case_id"]] = res
    real_spend = sum(r["cost"] for o in results.values() for r in o.values()) if args.real \
        else 0.0
    report = {"run": {"run_id": args.run_id, "mode": "real" if args.real else "fake",
                      "model": runner.router.models[runner.router.default].litellm_name,
                      "seed": args.seed, "cases": len(picked), "started_at": started,
                      "seconds": round(time.monotonic() - t0),
                      "real_spend_usd": round(real_spend, 6),
                      "command": "uv run prototypes/b3-rules-before-models/run_b3.py "
                                 + " ".join(argv), **run_provenance()},
              "options": summarize(cases, results, args.real),
              "cases": {c["case_id"]: {"tag": c["tag"], "gold": c["label"],
                                       "a": results["a"][c["case_id"]]["label"],
                                       "a_route": results["a"][c["case_id"]]["route"],
                                       "b": results["b"][c["case_id"]]["label"]}
                        for c in picked}}
    if not args.real:
        report["estimate"] = estimate(report, args.budget)
    out.mkdir(parents=True)
    (out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True))
    (out / "report.md").write_text(render(report))
    print(render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
