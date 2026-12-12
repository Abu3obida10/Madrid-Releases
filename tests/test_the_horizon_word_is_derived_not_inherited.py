"""A fixture outside the read horizon says so on every build, whatever a lane last said about its page.

2026-12-12: the build let the channel layer's `not_announced_yet` win over the row's own `beyond_source_horizon`,
so 26 fixtures 8 to 12 days out came back as "not announced yet" on the 16:31:45Z build - a word that says the
source answered about this fixture, when the lane has not reached it. The horizon is a property of the kickoff,
so it is derived on every build and it wins.

The same build emptied `channel_ar` on 7 app-only rows: the derivation asked the transponder registry for a name
it does not hold ("تطبيق ثمانية") and wrote the null it got back over a row that had a channel named on it.
"""
import datetime
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B

CENTER = os.path.join(ROOT, 'match_center.json')
NOW = '2026-12-12T16:31:45Z'


class TheHorizonIsDerived(unittest.TestCase):
    def test_eight_days_out_is_outside_the_horizon(self):
        self.assertTrue(B._outside_commentator_horizon({'kickoff_utc': '2026-12-20T16:00:00Z'}, NOW))

    def test_two_days_out_is_inside_it(self):
        self.assertFalse(B._outside_commentator_horizon({'kickoff_utc': '2026-12-14T18:00:00Z'}, NOW))

    def test_a_row_with_no_kickoff_is_not_called_outside(self):
        self.assertFalse(B._outside_commentator_horizon({'kickoff_utc': None}, NOW))

    def test_the_served_file_has_no_row_outside_the_horizon_saying_not_announced(self):
        with open(CENTER, encoding='utf-8') as fh:
            rows = json.load(fh)['matches']
        at = json.load(open(CENTER, encoding='utf-8')).get('updated_at')
        wrong, outside = [], 0
        for row in rows:
            if str(row.get('commentator_state') or '') == 'beyond_source_horizon':
                outside += 1
            if not B._outside_commentator_horizon(row, at):
                continue
            if str(row.get('commentator_state') or '') in ('not_announced_yet', 'not_listed'):
                wrong.append(row.get('match_key'))
        print('walked %d rows: %d outside the horizon, %d of them claiming a source answer'
              % (len(rows), outside, len(wrong)))
        self.assertEqual(wrong, [])


class TheDerivedChannelKeepsItsName(unittest.TestCase):
    def test_an_app_name_lands_on_its_one_arabic_name(self):
        self.assertEqual(B.PLATFORM_AR.get(B.platform_key('تطبيق ثمانية')), 'ثمانية')


class TheRegressionsAreCounted(unittest.TestCase):
    def test_a_channel_that_goes_is_a_loss(self):
        prev = [{'match_key': 'a', 'channel_ar': 'شاهد'}]
        rows = [{'match_key': 'a', 'channel_ar': None}]
        lost, backwards = B.channel_and_state_regressions(prev, rows)
        self.assertEqual(lost, ['a'])
        self.assertEqual(backwards, [])

    def test_a_state_that_moves_backwards_is_a_loss(self):
        prev = [{'match_key': 'b', 'commentator_state': 'beyond_source_horizon'}]
        rows = [{'match_key': 'b', 'commentator_state': 'not_announced_yet'}]
        lost, backwards = B.channel_and_state_regressions(prev, rows)
        self.assertEqual(lost, [])
        self.assertEqual(backwards, ['b'])

    def test_a_new_row_is_not_a_regression(self):
        lost, backwards = B.channel_and_state_regressions([], [{'match_key': 'c', 'channel_ar': None}])
        self.assertEqual((lost, backwards), ([], []))

    def test_a_row_that_gains_a_channel_is_not_a_regression(self):
        prev = [{'match_key': 'd', 'channel_ar': None}]
        rows = [{'match_key': 'd', 'channel_ar': 'شاهد'}]
        self.assertEqual(B.channel_and_state_regressions(prev, rows), ([], []))


if __name__ == '__main__':
    unittest.main()
