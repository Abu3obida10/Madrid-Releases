"""A goal row's source urls are urls, whichever shape the events lane wrote them in.

Owner 2026-12-09: match_events.json began writing `source_urls` as {"url", "read_at_utc", "source"} objects at
01:39Z. `set()` over that shape raises TypeError: unhashable type: 'dict', and from 01:57Z every run of
build_match_details_feed died on it - the index stopped rebuilding and the whole details screen stayed on an
older centre. These cases pin the normalisation: a url is a url in either shape, and two rows citing the same
page are still the same source rather than two goals.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402

OBJ = {'url': 'https://www.365scores.com/ar/football/match/4818348',
       'read_at_utc': '2026-12-09T01:39:59Z', 'source': '365scores'}


class Shapes(unittest.TestCase):
    def test_a_plain_url_and_an_object_give_the_same_url(self):
        self.assertEqual(b.goal_urls({'source_urls': [OBJ['url']]}), [OBJ['url']])
        self.assertEqual(b.goal_urls({'source_urls': [dict(OBJ)]}), [OBJ['url']])

    def test_nothing_to_read_is_an_empty_list(self):
        self.assertEqual(b.goal_urls({}), [])
        self.assertEqual(b.goal_urls({'source_urls': [None, '', {}]}), [])

    def test_two_rows_from_the_same_page_are_not_two_goals(self):
        a = {'team': 'home', 'minute': 40, 'player_ar': 'محمد صلاح', 'source_urls': [dict(OBJ)]}
        c = {'team': 'home', 'minute': 41, 'player_ar': 'محمد صلاح', 'source_urls': [OBJ['url']]}
        self.assertFalse(b.goal_same_event(a, c))

    def test_two_feeds_reporting_one_goal_are_the_same_goal(self):
        a = {'team': 'home', 'minute': 40, 'player_ar': 'محمد صلاح', 'source_urls': [dict(OBJ)]}
        c = {'team': 'home', 'minute': 40, 'player_ar': 'محمد صلاح',
             'source_urls': [{'url': 'https://www.filgoal.com/matches/1', 'read_at_utc': '2026-12-09T01:00:00Z',
                              'source': 'filgoal'}]}
        self.assertTrue(b.goal_same_event(a, c))

    def test_the_merge_does_not_raise_on_the_object_shape(self):
        rows = [{'team': 'home', 'minute': 40, 'player_ar': 'محمد صلاح', 'state': 'two_source_agree',
                 'source_urls': [dict(OBJ)]},
                {'team': 'home', 'minute': 40, 'player_ar': 'محمد صلاح', 'state': 'ysscores',
                 'source_urls': [{'url': 'https://www.ysscores.com/ar/match/1/x', 'read_at_utc': None,
                                  'source': 'ysscores'}]}]
        out, merged = b.goals_merge(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(merged, 1)
        self.assertIn(OBJ['url'], out[0]['source_urls'])


if __name__ == '__main__':
    unittest.main()
