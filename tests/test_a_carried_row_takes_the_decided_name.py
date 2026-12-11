"""A carried row is published, so it takes the decided name like any row this cycle rebuilt.

Owner 2026-12-11: the details index fix landed in code and the served file still carried `أيوبسبور` and
`ريزه سبور`, because `carry_forward` copies the previous row verbatim for every key the cycle did not rebuild - and
a fixture that has finished is never rebuilt. The id is in the match_key, so the decision reaches a carried row
without matching a name to a club.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as feed  # noqa: E402
import team_names  # noqa: E402

TABLE = {'2166': {'name': 'ريزة سبور'}, '10014': {'name': 'نيوكاسل'}}


def _carry(prev, table=TABLE):
    real = team_names.load
    team_names.load = lambda path=None: table
    try:
        rows = {}
        feed.carry_forward(prev, rows, None)
        return rows
    finally:
        team_names.load = real


class CarriedRowTakesTheDecidedName(unittest.TestCase):
    def test_a_carried_row_takes_the_decided_spelling(self):
        prev = {'2026-12-04|17:00|ys:8637|ys:2166': {'home_ar': 'غلطة سراي', 'away_ar': 'ريزه سبور'}}
        row = _carry(prev)['2026-12-04|17:00|ys:8637|ys:2166']
        self.assertEqual(row['away_ar'], 'ريزة سبور')
        self.assertEqual(row['away_ar_renamed_from'], 'ريزه سبور')
        self.assertEqual(row['home_ar'], 'غلطة سراي')

    def test_a_carried_row_keeps_a_different_name(self):
        prev = {'2026-12-04|17:00|ys:8637|ys:10014': {'away_ar': 'نيوكاسل يونايتد'}}
        row = _carry(prev)['2026-12-04|17:00|ys:8637|ys:10014']
        self.assertEqual(row['away_ar'], 'نيوكاسل يونايتد')
        self.assertNotIn('away_ar_renamed_from', row)

    def test_a_key_with_no_ids_is_carried_untouched(self):
        prev = {'postponed|ys:1': {'home_ar': 'ريزه سبور'}}
        row = _carry(prev)['postponed|ys:1']
        self.assertEqual(row['home_ar'], 'ريزه سبور')

    def test_the_row_still_says_it_was_carried(self):
        prev = {'2026-12-04|17:00|ys:8637|ys:2166': {'away_ar': 'ريزه سبور'}}
        row = _carry(prev)['2026-12-04|17:00|ys:8637|ys:2166']
        self.assertTrue(row.get('carried_forward'))


if __name__ == '__main__':
    unittest.main()
