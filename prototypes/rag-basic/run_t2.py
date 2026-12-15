"""T2 measurement: ask the 15 answer-key questions and report recall@5.

    SIMSUM_CSV=data/SimSUM.csv uv run --group rag prototypes/rag-basic/run_t2.py
"""

import os
import sys
from collections import Counter
from pathlib import Path

import yaml

KEY = Path(__file__).resolve().parent / "answer_key.yaml"
QUESTIONS = 15
PER_TYPE = {"own_words": 5, "other_words": 5, "any": 5}


def load_key(path: str | Path) -> list[dict]:
    """The questions. Raises if not 15, or types are not 5 / 5 / 5."""
    key = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if len(key) != QUESTIONS:
        raise ValueError(f"answer key has {len(key)} questions, not {QUESTIONS}")
    counts = Counter(q["type"] for q in key)
    if dict(counts) != PER_TYPE:
        raise ValueError(f"answer key types are {dict(counts)}, not {PER_TYPE}")
    return key


def score(key: list[dict], search_fn) -> list[dict]:
    """One record per question: id, question, note_id, returned (5 IDs), hit."""
    records = []
    for q in key:
        returned = list(search_fn(q["question"]))[:5]
        records.append({
            "id": q["id"],
            "question": q["question"],
            "note_id": q["note_id"],
            "returned": returned,
            "hit": q["note_id"] in returned,
        })
    return records


def recall_at_5(records: list[dict]) -> float:
    """hits / number of questions."""
    if not records:
        raise ValueError("no questions to score")
    return sum(r["hit"] for r in records) / len(records)


def report(records: list[dict]) -> str:
    """Hit or miss per question, recall@5, then each miss with its 5 IDs."""
    lines = []
    for r in records:
        mark = "HIT " if r["hit"] else "MISS"
        lines.append(f"{r['id']:>2} {mark} right={r['note_id']:<3} got={r['returned']}")
    hits = sum(r["hit"] for r in records)
    lines.append("")
    lines.append(f"recall@5 = {hits}/{len(records)} = {recall_at_5(records):.3f}")
    lines.append("")
    lines.append("Misses")
    misses = [r for r in records if not r["hit"]]
    if not misses:
        lines.append("  none")
    for r in misses:
        lines.append(f"  Q{r['id']}: {r['question']}")
        lines.append(f"      right note {r['note_id']}, got {r['returned']}")
    return "\n".join(lines)


def main() -> None:
    """Run the 15 questions against rag.search and print the report."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import rag

    key = load_key(KEY)
    records = score(key, rag.search)
    for r in records:
        ids = r["returned"]
        if len(ids) != 5 or len(set(ids)) != 5 or not all(0 <= i < rag.CORPUS_SIZE for i in ids):
            raise SystemExit(f"Q{r['id']}: bad result {ids}")

    _, _, encoder = rag._INDEX
    notes = rag.load_notes(os.environ["SIMSUM_CSV"])
    cut = rag.truncated(notes, encoder.tokenizer, encoder.max_seq_length)
    print(f"model: {rag.MODEL_NAME} on CPU, notes 0-{rag.CORPUS_SIZE - 1}")
    print(f"notes cut at {encoder.max_seq_length} tokens: {cut} of {len(notes)}")
    print()
    print(report(records))


if __name__ == "__main__":
    main()
