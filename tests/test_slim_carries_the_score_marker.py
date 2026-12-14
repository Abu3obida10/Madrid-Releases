"""The app reads the slim centre, so the score marker has to be on the slim row.

The guard writes score_verified and score_note_ar on the full row (build_match_center.py), and build_center_slim.py
kept seven fields - so the marker never reached the screen. This measures the slim projection itself.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_center_slim as slim  # noqa: E402


def test_every_row_carries_the_key_even_when_it_has_no_value():
    doc = {'schema': 4, 'matches': [
        {'match_key': 'a', 'score': {'home': 1, 'away': 0, 'as_of': 'x'}, 'score_verified': False,
         'score_note_ar': 'النتيجة مش مؤكدة'},
        {'match_key': 'b', 'score': {'home': 2, 'away': 2, 'as_of': 'y'}, 'score_verified': True},
        {'match_key': 'c', 'score': None},
    ]}
    out = slim.slim(doc)
    rows = {r['match_key']: r for r in out['matches']}
    assert rows['a']['score_verified'] is False
    assert rows['a']['score_note_ar'] == 'النتيجة مش مؤكدة'
    assert rows['b']['score_verified'] is True
    assert rows['b']['score_note_ar'] is None, 'a confirmed row carries no warning'
    assert 'score_verified' in rows['c'], 'the key is present even with no score'
    assert rows['c']['score_verified'] is None, 'absent is not false'
