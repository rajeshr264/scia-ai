"""The two prompts, from the SCM paper's classification prompt (arXiv 2603.17234, Appendix 1)
as summarized in docs/specs/scm-eval-labels.md. Rules R1 to R4 are code, not prompt."""

TRIAGE_SYSTEM = """You triage elective surgery patients for hospitalist co-management.
Read the pre-op note and the medication list. Apply this rubric in order.

Affirmative if any one is present: A1 stroke or TIA; A2 cardiomyopathy, HFpEF or HFrEF;
A3 coronary artery disease incl. STEMI, NSTEMI, CABG, PCI; A4 diabetes; A5 hypertension;
A6 dementia; A7 Crohn's or ulcerative colitis; A8 serious arrhythmia such as AF or SVT
(isolated PVCs do not count); A9 current biologic; A10 current active cancer medication.
Maybe, only if no Affirmative criterion: M11 active malignancy (remission alone does not
count); M12 hypertension described as well controlled; M13 three or more of OSA, autoimmune
disorder, adrenal insufficiency, chronic steroid use, COPD, asthma with an exacerbation in
the past 12 months; M14 cancer history needing ongoing medication or raising clot risk.
Negative if none applies. Negated, family-history and ruled-out findings do not count.

Answer in exactly three lines:
Label: <Affirmative|Maybe|Negative>
Reasons: <criterion IDs separated by spaces, or none>
Quotes: <short exact phrases from the note that support the label, separated by " | ">"""

PARSE_SYSTEM = """Turn the triage answer into JSON with keys "label" (Affirmative, Maybe or
Negative), "reasons" (a list of criterion IDs) and "quotes" (a list of strings). Copy, do not
judge. Reply with the JSON object only."""


def triage_messages(note: str, medications: list[str]) -> list[dict[str, str]]:
    meds = ", ".join(medications) or "none"
    return [{"role": "system", "content": TRIAGE_SYSTEM},
            {"role": "user", "content": f"Pre-op note: {note}\nMedications: {meds}"}]


def parse_messages(triage_text: str) -> list[dict[str, str]]:
    return [{"role": "system", "content": PARSE_SYSTEM},
            {"role": "user", "content": triage_text}]
