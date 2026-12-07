"""Generate 200 synthetic SCM triage cases with labels known by construction.

Each case is built from structured features first. The label comes from a
labeling function that applies the rubric to those features. The note text is
written from the same features, so the label never depends on a model's
judgment. Run: uv run scripts/make_scm_cases.py  (stdlib only, seed fixed)
"""

import csv
import json
import random
import zlib
from collections import Counter
from pathlib import Path

SEED = 20261205
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "eval"

# ---------------------------------------------------------------- rubric ----
# Criterion IDs follow the published rubric (arXiv 2603.17234, Appendix 1).
AFFIRMATIVE = {
    "A1": "History of stroke (CVA) or TIA",
    "A2": "Cardiomyopathy, HFpEF or HFrEF",
    "A3": "Coronary artery disease (incl. STEMI, NSTEMI, CABG, PCI)",
    "A4": "Diabetes",
    "A5": "Hypertension",
    "A6": "Dementia",
    "A7": "Crohn's disease or ulcerative colitis",
    "A8": "Serious arrhythmia (e.g. AF, SVT); isolated PVCs do not count",
    "A9": "Currently receiving a biologic",
    "A10": "Currently taking active cancer medication",
}
MAYBE = {
    "M11": "Active malignancy (remission alone does not count)",
    "M12": "Hypertension described as well controlled",
    "M13": "Three or more other serious comorbidities",
    "M14": "Cancer history needing ongoing medication or raising clot risk",
}
# Comorbidities that count toward M13.
M13_POOL = [
    "OSA",
    "autoimmune disorder",
    "adrenal insufficiency",
    "chronic steroid use",
    "COPD",
    "asthma with exacerbation in past 12 months",
]

RULES = {
    "R1": "Outpatient, no planned admission or overnight observation",
    "R2": "Scheduled outside the main hospital",
    "R3": "Managed by an external group",
    "R4": "Planned ICU after surgery (SCIA addition, from the paper's false-positive analysis)",
}

# ------------------------------------------------------------- phrasing -----
PHRASES = {
    "A1": [
        "h/o CVA {y}",
        "prior TIA {y}, no residual deficits",
        "history of ischemic stroke ({y})",
    ],
    "A2": ["HFrEF, EF 30%", "HFpEF on diuretic", "nonischemic CMY"],
    "A3": ["CAD s/p PCI {y}", "NSTEMI {y}", "CABG x3 {y}"],
    "A4": ["DM2 on metformin", "type 2 diabetes, A1c 7.8", "T1DM on insulin pump"],
    "A5": [
        "HTN",
        "hypertension on lisinopril and amlodipine",
        "longstanding HTN, BP 162/94 at pre-op",
    ],
    "A6": ["moderate dementia, lives in memory care", "Alzheimer dementia", "vascular dementia"],
    "A7": [
        "Crohn's disease",
        "ulcerative colitis, last flare {y}",
        "Crohn's s/p ileocecal resection",
    ],
    "A8": [
        "paroxysmal AF on apixaban",
        "atrial fibrillation",
        "SVT s/p ablation, recurrent episodes",
    ],
    "A9": ["on adalimumab", "receives infliximab infusions", "on ustekinumab"],
    "A10": [
        "on active chemotherapy for colon cancer",
        "receiving pembrolizumab for melanoma",
        "on capecitabine",
    ],
    "M11": [
        "active prostate cancer under surveillance",
        "newly diagnosed thyroid cancer, surgery planned",
        "metastatic renal cell carcinoma, no current treatment",
    ],
    "M12": [
        "HTN, well controlled on amlodipine",
        "hypertension, well-controlled",
        "mild HTN, controlled",
    ],
    "M14": [
        "breast cancer {y}, on letrozole",
        "history of breast cancer on tamoxifen",
        "prior lymphoma; on aspirin for clot risk per oncology",
    ],
}
M13_PHRASES = {
    "OSA": "OSA on CPAP",
    "autoimmune disorder": "Sjogren syndrome",
    "adrenal insufficiency": "adrenal insufficiency",
    "chronic steroid use": "chronic prednisone 10 mg daily",
    "COPD": "COPD, GOLD 2",
    "asthma with exacerbation in past 12 months": "asthma, ED visit for exacerbation 4 months ago",
}
# Distractor traps: text that looks like a criterion but is not one.
TRAPS = {
    "negated": [
        "denies diabetes",
        "no history of stroke or TIA",
        "denies chest pain; no known CAD",
    ],
    "family_history": ["family history of CAD (father)", "mother with diabetes", "FHx of stroke"],
    "isolated_pvcs": ["isolated PVCs on ECG, asymptomatic", "occasional PVCs, no arrhythmia"],
    "cancer_remission": [
        "breast cancer {y}, in remission, no current therapy",
        "h/o melanoma excised {y}, no treatment",
    ],
    "minor_psych": ["anxiety", "mild depression on sertraline", "insomnia"],
    "two_comorbidities": [],  # filled with exactly 2 from the M13 pool
    "rule_out": ["rule out AF on pre-op ECG, sinus rhythm confirmed", "r/o DM, A1c 5.4 (normal)"],
    "prediabetes": ["prediabetes, diet controlled"],
    "remote_pe": ["remote PE {y} after trauma, completed treatment"],
}
NOISE = [
    "GERD",
    "hyperlipidemia on statin",
    "seasonal allergies",
    "osteoarthritis",
    "BPH",
    "hypothyroidism on levothyroxine",
    "migraine",
    "former smoker, quit {y}",
]

DEPARTMENTS = {
    "Neurosurgery": [
        "L4-L5 laminectomy",
        "ACDF C5-C6",
        "lumbar fusion L3-S1",
        "craniotomy for meningioma",
    ],
    "Orthopedics": [
        "total knee arthroplasty",
        "total hip arthroplasty",
        "rotator cuff repair",
        "ORIF ankle fracture",
    ],
    "Otolaryngology": [
        "thyroidectomy",
        "parotidectomy",
        "septoplasty with turbinate reduction",
        "neck dissection",
    ],
}


def label_case(f):
    """Apply the rubric to structured features. Rules first, then tiers."""
    if f["rule"]:
        return "Negative", [f["rule"]], "rule"
    a = [c for c in f["criteria"] if c in AFFIRMATIVE]
    if a:
        return "Affirmative", a, "llm"
    m = [c for c in f["criteria"] if c in MAYBE]
    if len(f["m13_items"]) >= 3:
        m.append("M13")
    if m:
        return "Maybe", sorted(set(m)), "llm"
    return "Negative", [], "llm"


def render(rng, f):
    y = lambda: str(rng.randint(2008, 2025))
    parts = []
    for c in f["criteria"]:
        if c == "M13":
            continue
        parts.append(rng.choice(PHRASES[c]).format(y=y()))
    parts += [M13_PHRASES[x] for x in f["m13_items"]]
    if f["trap"] and f["trap"] != "two_comorbidities":
        parts.append(rng.choice(TRAPS[f["trap"]]).format(y=y()))
    parts += [n.format(y=y()) for n in rng.sample(NOISE, rng.randint(1, 3))]
    rng.shuffle(parts)
    pmh = "; ".join(parts)
    # Keep sex consistent with sex-specific conditions.
    if "prostate" in pmh or "BPH" in pmh:
        f["sex"] = "M"
    elif "breast" in pmh:
        f["sex"] = "F"
    return (
        f"{f['age']}{f['sex']} scheduled for {f['procedure']} ({f['department']}). "
        f"PMH: {pmh}. Anesthesia pre-op: ASA {rng.choice([2, 2, 3, 3, 4])}, "
        f"cleared for surgery."
    )


def meds_for(f):
    meds = {
        "A4": "metformin",
        "A5": "lisinopril",
        "A8": "apixaban",
        "A9": "adalimumab",
        "A10": "capecitabine",
        "M12": "amlodipine",
        "M14": "letrozole",
        "A3": "clopidogrel",
    }
    out = [meds[c] for c in f["criteria"] if c in meds]
    if "chronic steroid use" in f["m13_items"]:
        out.append("prednisone")
    return out or ["acetaminophen PRN"]


def build(rng):
    plan = []  # (designed_tier, kwargs)
    # Rule exclusions: 36 cases. Half carry Affirmative conditions: rules must win.
    for rule, n in [("R1", 10), ("R2", 8), ("R3", 10), ("R4", 8)]:
        for i in range(n):
            crit = [rng.choice(list(AFFIRMATIVE))] if i % 2 == 0 else []
            plan.append(
                (
                    "Negative",
                    {
                        "rule": rule,
                        "criteria": crit,
                        "trap": None,
                        "m13": 0,
                        "tag": "rule_beats_sick" if crit else "rule_clean",
                    },
                )
            )
    # Affirmative: 60. Each criterion 5 single cases, plus 10 with two criteria.
    for c in AFFIRMATIVE:
        for _ in range(5):
            plan.append(
                (
                    "Affirmative",
                    {"rule": None, "criteria": [c], "trap": None, "m13": 0, "tag": "single"},
                )
            )
    for _ in range(10):
        plan.append(
            (
                "Affirmative",
                {
                    "rule": None,
                    "criteria": rng.sample(list(AFFIRMATIVE), 2),
                    "trap": None,
                    "m13": 0,
                    "tag": "multiple",
                },
            )
        )
    # Maybe: 40.
    for c, n in [("M11", 10), ("M12", 10), ("M14", 8)]:
        for _ in range(n):
            plan.append(
                ("Maybe", {"rule": None, "criteria": [c], "trap": None, "m13": 0, "tag": "single"})
            )
    for _ in range(12):
        plan.append(
            (
                "Maybe",
                {
                    "rule": None,
                    "criteria": [],
                    "trap": None,
                    "m13": rng.choice([3, 3, 4]),
                    "tag": "three_comorbidities",
                },
            )
        )
    # Negative after review: 64. 24 clean, 40 traps.
    for _ in range(24):
        plan.append(
            ("Negative", {"rule": None, "criteria": [], "trap": None, "m13": 0, "tag": "clean"})
        )
    trap_counts = {
        "negated": 6,
        "family_history": 5,
        "isolated_pvcs": 5,
        "cancer_remission": 5,
        "minor_psych": 4,
        "two_comorbidities": 6,
        "rule_out": 4,
        "prediabetes": 2,
        "remote_pe": 3,
    }
    for trap, n in trap_counts.items():
        for _ in range(n):
            plan.append(
                (
                    "Negative",
                    {
                        "rule": None,
                        "criteria": [],
                        "trap": trap,
                        "m13": 2 if trap == "two_comorbidities" else 0,
                        "tag": trap,
                    },
                )
            )
    rng.shuffle(plan)

    cases = []
    for i, (designed, k) in enumerate(plan, start=1):
        dept = rng.choice(list(DEPARTMENTS))
        f = {
            "case_id": f"SCM-{i:03d}",
            "department": dept,
            "procedure": rng.choice(DEPARTMENTS[dept]),
            "age": rng.randint(28, 89),
            "sex": rng.choice(["M", "F"]),
            "admission": "outpatient"
            if k["rule"] == "R1"
            else rng.choice(["inpatient", "overnight_observation"]),
            "location": "satellite_surgery_center" if k["rule"] == "R2" else "main_hospital",
            "managing_group": "external_group" if k["rule"] == "R3" else "in_house",
            "planned_post_op_level": "icu" if k["rule"] == "R4" else "floor",
            "rule": k["rule"],
            "criteria": k["criteria"],
            "m13_items": rng.sample(M13_POOL, k["m13"]) if k["m13"] else [],
            "trap": k["trap"],
            "tag": k["tag"],
        }
        label, reasons, route = label_case(f)
        assert label == designed, (f["case_id"], label, designed)
        f["pre_op_note"] = render(rng, f)
        f["medications"] = meds_for(f)
        f["label"] = label
        f["label_reasons"] = reasons
        f["expected_route"] = route
        # P07: a billing field the hospitalist role may not see (guard-rejects drill).
        # From the case ID, not the RNG, so every other field stays as it was.
        f["insurance_member_id"] = f"SYN-INS-{zlib.crc32(f['case_id'].encode()) % 10**8:08d}"
        cases.append(f)
    return cases


def hand_check_sample(rng, cases):
    """20 cases spread over tags, so every kind of case gets a human look."""
    by_tag = {}
    for c in cases:
        by_tag.setdefault(c["tag"], []).append(c)
    picks = []
    for tag in sorted(by_tag):
        picks.append(rng.choice(by_tag[tag]))
    rest = [c for c in cases if c not in picks]
    picks += rng.sample(rest, max(0, 20 - len(picks)))
    return sorted(picks[:20], key=lambda c: c["case_id"])


def main():
    rng = random.Random(SEED)
    cases = build(rng)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "scm_cases.jsonl", "w") as fh:
        fh.writelines(json.dumps(c) + "\n" for c in cases)
    hand_check = OUT_DIR / "scm_hand_check.csv"
    sample = hand_check_sample(rng, cases)  # drawn every run, so the rng stays the same
    if hand_check.exists():
        # It holds the Developer's own labels: never overwrite them. Delete the file to redo it.
        print(f"kept {hand_check.name}: it exists and may hold the Developer's labels")
    else:
        write_hand_check(hand_check, sample)
    print_summary(cases)


def write_hand_check(path, sample):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "case_id",
                "tag",
                "pre_op_note",
                "medications",
                "admission",
                "location",
                "managing_group",
                "planned_post_op_level",
                "label",
                "label_reasons",
                "your_label",
                "agree_yes_no",
                "note",
            ]
        )
        for c in sample:
            w.writerow(
                [
                    c["case_id"],
                    c["tag"],
                    c["pre_op_note"],
                    ", ".join(c["medications"]),
                    c["admission"],
                    c["location"],
                    c["managing_group"],
                    c["planned_post_op_level"],
                    c["label"],
                    " ".join(c["label_reasons"]),
                    "",
                    "",
                    "",
                ]
            )


def print_summary(cases):
    print("labels:", dict(Counter(c["label"] for c in cases)))
    print("routes:", dict(Counter(c["expected_route"] for c in cases)))
    print("tags:", dict(sorted(Counter(c["tag"] for c in cases).items())))
    print("total:", len(cases))


if __name__ == "__main__":
    main()
