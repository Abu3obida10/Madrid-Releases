"""A row inside the window is re-verified against the document the app is served.

Owner 2026-12-09 13:56 Cairo (parent): the index upgraded a row from a file under lineups/ and never from
expected_lineups.json. Measured on the file published at 2026-12-09T11:38Z: 25 rows said `unavailable` while the
published document carried eleven players for that fixture, and today's two Egyptian rows had been frozen at a
2026-12-07 verdict since the day they were created. These pin the rule that replaces it.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import index_lineups_window as ilw  # noqa: E402


def published(home=11, away=11, checked='2026-12-09T11:38:00+00:00', source='365scores', status='predicted'):
    sides = {}
    for s, n in (('home', home), ('away', away)):
        sides[s] = {'starters': [{'player_id': i} for i in range(n)], 'source': source, 'status': status}
    return {'match_key': 'k', 'checked_at': checked, **sides}


class ThePublishedDocumentReVerifiesARow(unittest.TestCase):

    def test_a_row_that_knows_nothing_takes_the_published_xi(self):
        row = {'lineup_type': 'unavailable', 'checked_at': None, 'file': None}
        merged, upgraded, refreshed = ilw.apply_published(row, published())
        self.assertTrue(upgraded)
        self.assertTrue(refreshed)
        self.assertEqual(merged['lineup_type'], 'predicted')
        self.assertEqual(merged['checked_at'], '2026-12-09T11:38:00+00:00')
        self.assertEqual(merged['source'], '365scores')
        self.assertIsNone(merged['file'])

    def test_a_none_row_frozen_on_another_day_is_refreshed(self):
        row = {'lineup_type': 'none', 'checked_at': '2026-12-07T14:44:13+00:00', 'file': None}
        merged, upgraded, refreshed = ilw.apply_published(row, published())
        self.assertTrue(refreshed)
        self.assertTrue(upgraded)
        self.assertEqual(merged['checked_at'], '2026-12-09T11:38:00+00:00')

    def test_a_predicted_row_with_a_newer_published_read_takes_the_read_time(self):
        row = {'lineup_type': 'predicted', 'checked_at': '2026-12-07T14:44:13+00:00', 'file': None}
        merged, upgraded, refreshed = ilw.apply_published(row, published())
        self.assertTrue(refreshed)
        self.assertFalse(upgraded, 'the row knew the same amount; only its read time moved')
        self.assertEqual(merged['checked_at'], '2026-12-09T11:38:00+00:00')

    def test_a_row_that_already_knows_more_is_left_alone(self):
        row = {'lineup_type': 'predicted', 'checked_at': '2026-12-09T12:00:00+00:00', 'file': None}
        merged, upgraded, refreshed = ilw.apply_published(row, published(checked='2026-12-09T11:38:00+00:00'))
        self.assertIs(merged, row)
        self.assertFalse(refreshed)

    def test_a_row_pointing_at_a_published_file_keeps_it(self):
        row = {'lineup_type': 'standard', 'file': 'lineups/x.json', 'checked_at': '2026-12-07T10:00:00+00:00'}
        merged, upgraded, refreshed = ilw.apply_published(row, published())
        self.assertIs(merged, row)
        self.assertFalse(refreshed, 'the announced sheet on disk outranks the published document')

    def test_a_fixture_with_no_published_xi_is_untouched(self):
        row = {'lineup_type': 'none', 'checked_at': '2026-12-07T14:44:13+00:00', 'file': None}
        merged, upgraded, refreshed = ilw.apply_published(row, published(home=0, away=0))
        self.assertIs(merged, row)
        self.assertFalse(refreshed)

    def test_the_sides_keep_their_own_status(self):
        merged, _u, _r = ilw.apply_published({'lineup_type': 'none'}, published(status='confirmed'))
        self.assertEqual(merged['status_by_side'], {'home': 'confirmed', 'away': 'confirmed'})
        self.assertEqual(merged['lineup_type'], 'predicted',
                         'a sheet with no file rides where the shard reads it; its sides say it is announced')


if __name__ == '__main__':
    unittest.main()
