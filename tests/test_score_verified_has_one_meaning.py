"""score_verified has three values and three meanings, and null is never "not sure".

Measured on the 2026-12-14T14:36Z centre: 378 true, 24 false, 67 null - and all 91 rows carrying score_unproven sat
inside the nulls, so a reader testing `=== false` counted them as proven.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_match_center as bmc  # noqa: E402


def test_no_score_is_null():
    rows = [{'score': None}, {'score': {'home': None, 'away': None}}, {}]
    bmc.settle_score_verified(rows)
    assert all(r['score_verified'] is None for r in rows)


def test_a_score_without_proof_is_false_even_with_a_note():
    rows = [{'score': {'home': 1, 'away': 0}, 'score_verified': None,
             'score_note_ar': 'النتيجة مش مؤكدة', 'score_unproven': {'state': 'unannotated'}},
            {'score': {'home': 2, 'away': 2}}]
    bmc.settle_score_verified(rows)
    assert rows[0]['score_verified'] is False
    assert rows[1]['score_verified'] is False


def test_a_proven_score_stays_true():
    rows = [{'score': {'home': 3, 'away': 1}, 'score_verified': True}]
    assert bmc.settle_score_verified(rows) == 0
    assert rows[0]['score_verified'] is True


def test_the_key_is_present_on_every_row():
    rows = [{'score': None}, {'score': {'home': 1, 'away': 1}}]
    bmc.settle_score_verified(rows)
    assert all('score_verified' in r for r in rows)
