"""T2 basic RAG: loading, ranking and search, with a fake encoder and a tiny CSV.

    uv run --group rag pytest prototypes/rag-basic/tests -q

No model download and no real SimSUM file needed."""

import numpy as np
import pytest
import rag

HEADER = ';policy;text;advanced_text\n'


def write_csv(path, rows):
    """rows: list of (index, text). advanced_text is filled with a decoy."""
    lines = [HEADER] + [f'{i};yes;"{t}";"DECOY {t}"\n' for i, t in rows]
    path.write_text(''.join(lines), encoding='utf-8')
    return path


VOCAB = ['cough', 'fever', 'rash', 'knee', 'moles', 'smoker']


class FakeEncoder:
    """Bag of words over VOCAB, normalized, so cosine works like the real thing."""

    def encode(self, texts, normalize_embeddings=True, **kwargs):
        out = []
        for t in texts:
            words = t.lower().split()
            v = np.array([words.count(w) for w in VOCAB], dtype=float) + 1e-6
            if normalize_embeddings:
                v = v / np.linalg.norm(v)
            out.append(v)
        return np.vstack(out)


class FakeTokenizer:
    def __call__(self, texts, **kwargs):
        return {'input_ids': [t.split() for t in texts]}


# load_notes

def test_load_notes_reads_text_by_index_and_stops_at_limit(tmp_path):
    csv = write_csv(tmp_path / 's.csv', [(0, 'zero cough'), (1, 'one fever'),
                                         (2, 'two rash'), (3, 'three knee')])
    notes = rag.load_notes(csv, limit=3)
    assert notes == {0: 'zero cough', 1: 'one fever', 2: 'two rash'}


def test_load_notes_keeps_multiline_text_and_ignores_advanced_text(tmp_path):
    csv = write_csv(tmp_path / 's.csv', [(0, '**History**\nline two'), (1, 'b')])
    notes = rag.load_notes(csv, limit=2)
    assert notes[0] == '**History**\nline two'
    assert 'DECOY' not in notes[0] + notes[1]


def test_load_notes_raises_on_a_missing_id(tmp_path):
    csv = write_csv(tmp_path / 's.csv', [(0, 'a'), (2, 'c'), (3, 'd')])
    with pytest.raises(ValueError):
        rag.load_notes(csv, limit=3)


def test_load_notes_raises_on_a_repeated_id(tmp_path):
    csv = write_csv(tmp_path / 's.csv', [(0, 'a'), (1, 'b'), (1, 'b again')])
    with pytest.raises(ValueError):
        rag.load_notes(csv, limit=2)


# top_k

def test_top_k_returns_best_first():
    ids = [10, 11, 12, 13]
    vecs = np.array([[0.1, 0.0], [0.9, 0.0], [0.5, 0.0], [0.7, 0.0]])
    assert rag.top_k(np.array([1.0, 0.0]), ids, vecs, k=3) == [11, 13, 12]


def test_top_k_breaks_ties_by_lower_id():
    ids = [7, 3, 5, 1]
    vecs = np.array([[0.5, 0.0]] * 4)
    assert rag.top_k(np.array([1.0, 0.0]), ids, vecs, k=3) == [1, 3, 5]


def test_top_k_returns_plain_ints():
    ids = [0, 1, 2]
    vecs = np.eye(3)
    out = rag.top_k(np.array([0.0, 1.0, 0.0]), ids, vecs, k=2)
    assert out[0] == 1
    assert all(type(i) is int for i in out)


# search

@pytest.fixture
def small_corpus(tmp_path, monkeypatch):
    rows = [(0, 'cough cough'), (1, 'fever'), (2, 'rash rash rash'), (3, 'knee'),
            (4, 'moles'), (5, 'smoker cough'), (6, 'fever rash'), (7, 'not in corpus moles')]
    csv = write_csv(tmp_path / 's.csv', rows)
    monkeypatch.setenv('SIMSUM_CSV', str(csv))
    monkeypatch.setattr(rag, 'CORPUS_SIZE', 7)
    monkeypatch.setattr(rag, 'make_encoder', lambda: FakeEncoder())
    monkeypatch.setattr(rag, '_INDEX', None)
    return csv


def test_search_returns_five_distinct_ids_best_first(small_corpus):
    out = rag.search('which patient has a rash')
    assert len(out) == 5
    assert len(set(out)) == 5
    assert out[0] == 2
    assert all(0 <= i < 7 for i in out)


def test_search_never_returns_a_note_past_the_corpus(small_corpus):
    assert 7 not in rag.search('moles moles moles')


def test_search_builds_the_index_once(small_corpus, monkeypatch):
    calls = []

    def counting():
        calls.append(1)
        return FakeEncoder()

    monkeypatch.setattr(rag, 'make_encoder', counting)
    rag.search('cough')
    rag.search('fever')
    assert len(calls) == 1


def test_search_raises_without_simsum_csv(monkeypatch):
    monkeypatch.delenv('SIMSUM_CSV', raising=False)
    monkeypatch.setattr(rag, '_INDEX', None)
    with pytest.raises(RuntimeError, match='SIMSUM_CSV'):
        rag.search('cough')


# truncated

def test_truncated_counts_notes_longer_than_the_limit():
    notes = {0: 'a b c', 1: 'a b c d e', 2: 'a', 3: 'a b c d'}
    assert rag.truncated(notes, FakeTokenizer(), max_tokens=3) == 2
