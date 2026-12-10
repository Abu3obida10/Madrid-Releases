"""A layer read that disagrees with the channel row is recorded with its difference, not dropped as a duplicate.

2026-12-10 (parent): the walker read أندورا x تنريفي off the December 17 listing at 18:00Z, found the pair already
in match_channels on December 16 at 20:00Z, and wrote one sentence about it. The right date sat in the skip list for
three days while the row published the wrong one. The pair being the same is not the question a skip has to answer:
the kickoff is, and a skip that carries neither the row's key nor the gap cannot be audited by anybody.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'scripts'))

import test_ys_day_fixtures as T  # noqa: E402


def feed(kickoff_utc, key='2026-12-08|20:00|ys:8634|ys:8456'):
    return {'matches': [{'match_key': key, 'kickoff_utc': kickoff_utc,
                         'home_ar': 'برشلونة', 'away_ar': 'مان سيتي'}]}


class TheDisagreementIsRecorded(unittest.TestCase):

    def test_a_pair_on_another_day_keeps_its_own_date_and_says_how_far(self):
        rows, skipped, problems, needs = T.build(T.html(T.row()), feed=feed('2026-12-09T20:00:00Z'))
        self.assertEqual(rows, [])
        skip = [s for s in skipped if s.get('code') == 'pair_in_channels_disagrees']
        self.assertEqual(len(skip), 1, skipped)
        s = skip[0]
        self.assertTrue(s['date_differs'])
        self.assertEqual(s['layer_kickoff_utc'], '2026-12-08T20:00:00Z')
        self.assertEqual(s['channels_kickoff_utc'], '2026-12-09T20:00:00Z')
        self.assertEqual(s['gap_hours'], -24.0)
        self.assertEqual(s['match_key'], '2026-12-08|20:00|ys:8634|ys:8456')

    def test_an_hour_on_the_same_day_is_the_same_record(self):
        rows, skipped, _, _ = T.build(T.html(T.row()), feed=feed('2026-12-08T16:00:00Z'))
        s = [x for x in skipped if x.get('code') == 'pair_in_channels_disagrees'][0]
        self.assertFalse(s['date_differs'])
        self.assertEqual(s['gap_hours'], 4.0)

    def test_the_same_minute_is_a_duplicate_and_says_so(self):
        rows, skipped, _, _ = T.build(T.html(T.row()), feed=feed('2026-12-08T20:00:00Z'))
        s = [x for x in skipped if x.get('code') == 'pair_in_channels_same_key']
        self.assertEqual(len(s), 1, skipped)
        self.assertEqual(s[0]['gap_hours'], 0.0)
        self.assertFalse(s[0]['date_differs'])

    def test_every_skip_carries_a_code(self):
        rows, skipped, _, _ = T.build(T.html(T.row()), feed=feed('2026-12-09T20:00:00Z'))
        self.assertEqual([s for s in skipped if not s.get('code')], [])


if __name__ == '__main__':
    unittest.main()
