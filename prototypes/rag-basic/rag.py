"""T2 basic RAG over SimSUM notes 0-499: one note = one chunk, MiniLM on CPU.

Spec: docs/specs/rag-basic.md"""

import csv
import os
from pathlib import Path

import numpy as np

CORPUS_SIZE = 500
TOP_K = 5
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

# (note_ids, note_vecs, encoder), built on the first search call.
_INDEX = None


def load_notes(path: str | Path, limit: int = CORPUS_SIZE) -> dict[int, str]:
    """Note ID -> `text` for IDs 0 to limit-1. Raises if an ID is missing or repeated."""
    csv.field_size_limit(10**9)
    notes: dict[int, str] = {}
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f, delimiter=";")
        header = next(reader)
        text_col = header.index("text")
        for row in reader:
            note_id = int(row[0])
            if note_id >= limit:
                continue
            if note_id in notes:
                raise ValueError(f"note ID {note_id} is repeated")
            notes[note_id] = row[text_col]
    missing = sorted(set(range(limit)) - notes.keys())
    if missing:
        raise ValueError(f"note IDs missing: {missing[:10]}")
    return notes


def make_encoder():
    """The MiniLM model on the CPU."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME, device="cpu")


def top_k(question_vec, note_ids: list[int], note_vecs, k: int = TOP_K) -> list[int]:
    """The k note IDs with the highest dot product, best first; ties by lower ID."""
    scores = np.asarray(note_vecs) @ np.asarray(question_vec)
    order = sorted(range(len(note_ids)), key=lambda j: (-scores[j], note_ids[j]))
    return [int(note_ids[j]) for j in order[:k]]


def _build_index():
    path = os.environ.get("SIMSUM_CSV")
    if not path:
        raise RuntimeError("set SIMSUM_CSV to the path of SimSUM.csv")
    notes = load_notes(path, CORPUS_SIZE)
    encoder = make_encoder()
    ids = sorted(notes)
    vecs = encoder.encode([notes[i] for i in ids], normalize_embeddings=True)
    return ids, np.asarray(vecs), encoder


def search(question: str) -> list[int]:
    """The top 5 note IDs for the question, best first."""
    global _INDEX
    if _INDEX is None:
        _INDEX = _build_index()
    ids, vecs, encoder = _INDEX
    q = encoder.encode([question], normalize_embeddings=True)[0]
    return top_k(q, ids, vecs, TOP_K)


def truncated(notes: dict[int, str], tokenizer, max_tokens: int) -> int:
    """How many notes have more tokens than the model reads."""
    ids = tokenizer(list(notes.values()))["input_ids"]
    return sum(1 for t in ids if len(t) > max_tokens)
