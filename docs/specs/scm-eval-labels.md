# SCM triage eval set: 200 synthetic cases with labels by construction

Status: Decided (labels), hand check pending by the Developer.

## Why labels are built, not judged

A model that writes cases and then labels them grades its own work. To avoid that, each case starts as structured features (which rubric criteria it has, which trap it carries, which rule applies). A plain labeling function applies the rubric to those features and produces the label. The note text is written from the same features afterward. So the label is known by design, and a model's opinion never sets it.

Generator: [`scripts/make_scm_cases.py`](../../scripts/make_scm_cases.py) (standard library only, fixed seed, same output every run).
Output: [`data/eval/scm_cases.jsonl`](../../data/eval/scm_cases.jsonl) and [`data/eval/scm_hand_check.csv`](../../data/eval/scm_hand_check.csv).

## Rubric (from the published SCM paper)

Source: Wang, Keyes et al., "Deployment and Evaluation of an EHR-integrated, Large Language Model-Powered Tool to Triage Surgical Patients", arXiv 2603.17234, Appendix 1 (classification prompt).

Rules run first, on structured fields, with no model call:

| ID | Rule (forces Negative) |
|---|---|
| R1 | Outpatient, no planned admission or overnight observation |
| R2 | Scheduled outside the main hospital |
| R3 | Managed by an external group |
| R4 | Planned ICU after surgery. **SCIA addition**, not in the paper's rules: the paper's false-positive review found planned ICU care was a frequent reason for wrong flags, and co-management covers floor patients only |

Then the tiers, in order:

| Tier | Criteria |
|---|---|
| Affirmative (any one) | A1 stroke or TIA · A2 cardiomyopathy, HFpEF or HFrEF · A3 coronary artery disease incl. STEMI, NSTEMI, CABG, PCI · A4 diabetes · A5 hypertension · A6 dementia · A7 Crohn's or ulcerative colitis · A8 serious arrhythmia such as AF or SVT (isolated PVCs do not count) · A9 current biologic · A10 current active cancer medication |
| Maybe (no Affirmative, at least one) | M11 active malignancy (remission alone does not count) · M12 hypertension described as well controlled · M13 three or more of: OSA, autoimmune disorder, adrenal insufficiency, chronic steroid use, COPD, asthma with an exacerbation in the past 12 months · M14 cancer history needing ongoing medication or raising clot risk |
| Negative | None of the above |

Check before citing: the summary of Appendix 1 used for this spec read criterion A2's abbreviation as "CMY"; this spec reads it as cardiomyopathy. The Developer should confirm against the paper.

## What the 200 cases contain

| Group | Cases | Purpose |
|---|---|---|
| Rule exclusions, clean | 18 | Rule screen ends the case with no model call |
| Rule exclusions with Affirmative conditions | 18 | Rules must win even when the patient is sick |
| Affirmative, one criterion | 50 | 5 per criterion A1 to A10 |
| Affirmative, two criteria | 10 | Multiple reasons |
| Maybe, one criterion | 28 | M11 ×10, M12 ×10, M14 ×8 |
| Maybe, three or more comorbidities | 12 | M13 counting |
| Negative, clean | 24 | Nothing qualifies |
| Negative traps | 40 | Text that looks like a criterion but is not one |

Traps: negated ("denies diabetes") ×6, family history ×5, isolated PVCs ×5, cancer in remission with no therapy ×5, minor psychiatric ×4, exactly two comorbidities from the M13 list ×6, rule-out findings ×4, prediabetes ×2, remote treated PE ×3.

Totals: Affirmative 60, Maybe 40, Negative 100. Expected route: 36 by rule, 164 by model.

### Why not the paper's mix

The paper's deployment saw about 23% Affirmative, 2.5% Maybe and 74% Negative. An eval set weights hard and rare cases more than real traffic, so mistakes show up in a small set. Report results per group, not only overall, and do not read overall accuracy as the real-world rate.

## Known ambiguities in the rubric (keep in the hand check)

- Plain "HTN" is Affirmative (A5); "HTN, well controlled" is Maybe (M12). The rubric's own wording makes this boundary thin.
- Tamoxifen and letrozole after cancer are M14 (Maybe) by the rubric, though a reader may call them active cancer medication (A10).
- "Prior lymphoma; on aspirin for clot risk" is M14 by construction; a reader may disagree.

## Hand check (the Developer, about 45 minutes)

Open `data/eval/scm_hand_check.csv`: 20 cases with at least one case of every group. For each, read the note and fields, apply the rubric yourself, fill `your_label` and `agree_yes_no`. Any disagreement means either the generator's wording or the labeling function is wrong: fix the generator, not the label by hand, and rerun.

## Limits

- Notes are short and templated; real pre-op notes are long and messy. Results here are an upper bound on real performance.
- Labels follow the rubric, not clinical judgment. The paper's physicians disagreed with the tool on many flagged cases for reasons outside the rubric (for example "insufficient complexity"); this set cannot measure that.
- Synthetic data only.
