"""A predicted XI goes only into an empty side, and never invents a sheet's own stamps.

The screen reads `expected_lineups.json`; `predicted_lineups_history.json` is built beside
it and nobody sees it. This merge is the only path from one to the other, so each of the
owner's conditions is a test here rather than a comment in the merge.

Measured 2026-12-12 on the published files: 79 fixtures, 11 sides added, 3 skipped because
the team's last five sheets never settled on a formation, 81 sides left alone because they
already carry a sheet, and 63 fixtures holding two sides after the merge against 60 before.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import merge_predicted_lineups as m  # noqa: E402
import unittest


def _history(**side):
    row = {'match_key': 'k1', 'home': side.get('home'), 'away': side.get('away')}
    return {'matches': [row]}


def _side(formation='4-3-3', players=None, predicted=True):
    return {'team_id': 1, 'team_name_ar': 'فريق', 'predicted_from_history': predicted,
            'formation': formation, 'starters': players if players is not None else [{'name_ar': 'لاعب'}],
            'lineups_used': [{'match_key': 'old'}], 'has_field_positions': True}


def _expected(home=None, away=None):
    return {'fixtures': [{'match_key': 'k1', 'home': home, 'away': away}]}


class TestAPredictedXiFillsOnlyAnEmptySide(unittest.TestCase):
    def test_a_side_with_no_formation_gets_no_plan(self):
        exp = _expected()
        counts = m.merge(exp, _history(home=_side(formation=None)))
        assert counts['sides_added'] == 0
        assert counts['skipped_no_formation'] == 1
        assert exp['fixtures'][0].get('home') is None

    def test_a_confirmed_side_is_never_overwritten(self):
        confirmed = {'status': 'confirmed', 'formation': '4-4-2', 'starters': [{'name_ar': 'أساسي'}]}
        exp = _expected(home=confirmed)
        counts = m.merge(exp, _history(home=_side()))
        assert counts['sides_added'] == 0
        assert counts['skipped_side_not_empty'] == 1
        assert exp['fixtures'][0]['home'] is confirmed

    def test_the_prediction_never_writes_a_sheets_own_stamps(self):
        exp = _expected()
        m.merge(exp, _history(home=_side()))
        block = exp['fixtures'][0]['home']
        for k in ('first_seen_utc', 'first_seen_ever_utc', 'sheet_last_changed_utc'):
            assert k not in block, '%s belongs to a sheet a source stated, not to a prediction' % k

    def test_the_row_keeps_saying_it_is_predicted_in_every_field(self):
        exp = _expected()
        m.merge(exp, _history(home=_side()))
        block = exp['fixtures'][0]['home']
        assert block['status'] == 'predicted'
        assert block['status_label_ar'] == 'متوقعة'
        assert block['predicted_from_history'] is True
        assert block['source'] == 'predicted_lineups_history'
        assert block['status_source_ar'].startswith('من آخر')

    def test_the_history_row_must_say_it_is_a_prediction(self):
        not_predicted = _side(predicted=False)
        exp = _expected()
        counts = m.merge(exp, _history(home=not_predicted))
        assert counts['sides_added'] == 0

    def test_both_sides_counted_after_the_merge(self):
        exp = _expected()
        counts = m.merge(exp, _history(home=_side(), away=_side()))
        assert counts['sides_added'] == 2
        assert counts['fixtures_with_both_sides_after'] == 1
