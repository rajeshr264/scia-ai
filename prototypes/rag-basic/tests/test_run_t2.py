"""T2 measurement: the answer key, hit or miss, recall@5 and the report."""

from pathlib import Path

import pytest
import run_t2
import yaml

KEY = Path(__file__).resolve().parent.parent / 'answer_key.yaml'


def q(i, note_id, type_='any'):
    return {'id': i, 'type': type_, 'question': f'question {i}?', 'note_id': note_id,
            'phrase': 'p'}


# load_key

def test_the_real_key_has_15_questions_split_5_5_5():
    key = run_t2.load_key(KEY)
    assert len(key) == 15
    types = [k['type'] for k in key]
    assert types.count('own_words') == types.count('other_words') == types.count('any') == 5
    assert len({k['id'] for k in key}) == 15
    assert all(0 <= k['note_id'] < 500 for k in key)


def test_load_key_raises_when_not_15(tmp_path):
    p = tmp_path / 'k.yaml'
    p.write_text(yaml.safe_dump([q(i, i, t) for i, t in enumerate(
        ['own_words'] * 5 + ['other_words'] * 5 + ['any'] * 4)]))
    with pytest.raises(ValueError):
        run_t2.load_key(p)


def test_load_key_raises_when_types_are_not_5_5_5(tmp_path):
    p = tmp_path / 'k.yaml'
    p.write_text(yaml.safe_dump([q(i, i, t) for i, t in enumerate(
        ['own_words'] * 6 + ['other_words'] * 4 + ['any'] * 5)]))
    with pytest.raises(ValueError):
        run_t2.load_key(p)


# score and recall

def test_score_marks_a_hit_only_when_the_right_id_is_in_the_top_5():
    key = [q(1, 42), q(2, 7)]
    answers = {'question 1?': [1, 2, 42, 3, 4], 'question 2?': [1, 2, 3, 4, 5]}
    records = run_t2.score(key, lambda text: answers[text])
    assert [r['hit'] for r in records] == [True, False]
    assert records[1]['returned'] == [1, 2, 3, 4, 5]
    assert records[0]['note_id'] == 42


def test_score_ignores_ids_past_the_fifth():
    records = run_t2.score([q(1, 9)], lambda text: [1, 2, 3, 4, 5, 9])
    assert records[0]['hit'] is False
    assert len(records[0]['returned']) == 5


def test_recall_at_5_is_hits_over_questions():
    records = [{'hit': True}, {'hit': True}, {'hit': True}, {'hit': False}]
    assert run_t2.recall_at_5(records) == 0.75


def test_recall_at_5_raises_on_no_questions():
    with pytest.raises(ValueError):
        run_t2.recall_at_5([])


# report

def test_report_shows_each_result_recall_and_every_miss():
    key = [q(1, 42), q(2, 7)]
    answers = {'question 1?': [42, 1, 2, 3, 4], 'question 2?': [11, 12, 13, 14, 15]}
    text = run_t2.report(run_t2.score(key, lambda t: answers[t]))
    assert 'HIT' in text
    assert 'MISS' in text
    assert 'recall@5 = 1/2 = 0.500' in text
    misses = text.split('Misses')[1]
    assert 'question 2?' in misses
    assert '[11, 12, 13, 14, 15]' in misses
    assert 'question 1?' not in misses
