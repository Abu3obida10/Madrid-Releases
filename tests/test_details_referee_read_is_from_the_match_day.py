"""A referee read before the day of the match is not published.

The channel lane reads a ysscores page and records when it read it. A referee is appointed hours before kickoff, so
a name read the day before can be a name that changed. These tests pin the boundary: a read from the match's own day
publishes the name, an older read leaves the field absent with `stale_read`, and a page that does not name both teams
is still refused before the date is even looked at.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as bf  # noqa: E402

KEY = '2026-12-10|17:45|ys:1957|ys:9826'


def layer(fetched_at='2026-12-10T09:00:00Z', referee='جاسبر فيرجوت', score=2.0):
    return {'referee': referee, 'url': 'https://www.ysscores.com/ar/match/6112340/x',
            'fetched_at': fetched_at, 'match_score': score}


class TheReadIsFromTheMatchDay(unittest.TestCase):
    def test_a_read_on_the_match_day_is_published(self):
        doc = {'absent': {'referee': 'not_read_this_cycle'}}
        self.assertTrue(bf.fill_referee_from_the_live_layer(doc, layer(), KEY))
        self.assertEqual(doc['referee']['name_ar'], 'جاسبر فيرجوت')
        self.assertNotIn('referee', doc['absent'])

    def test_a_read_the_day_before_is_not_published_and_says_so(self):
        doc = {'absent': {'referee': 'not_read_this_cycle'}}
        self.assertFalse(bf.fill_referee_from_the_live_layer(doc, layer(fetched_at='2026-12-09T18:41:04Z'), KEY))
        self.assertNotIn('referee', doc)
        self.assertEqual(doc['absent']['referee'], 'stale_read')

    def test_a_page_that_does_not_name_both_teams_is_refused(self):
        doc = {'absent': {}}
        self.assertFalse(bf.fill_referee_from_the_live_layer(doc, layer(score=1.0), KEY))
        self.assertNotIn('referee', doc)
        self.assertNotEqual(doc['absent'].get('referee'), 'stale_read')

    def test_the_day_is_the_keys_own_date(self):
        self.assertTrue(bf.layer_read_is_from_the_match_day(layer('2026-12-10T23:59:00Z'), KEY))
        self.assertFalse(bf.layer_read_is_from_the_match_day(layer('2026-12-11T00:01:00Z'), KEY))
        self.assertFalse(bf.layer_read_is_from_the_match_day(layer('2026-12-09T23:59:00Z'), KEY))

    def test_a_read_with_no_time_is_not_from_any_day(self):
        self.assertFalse(bf.layer_read_is_from_the_match_day(layer(''), KEY))
        self.assertFalse(bf.layer_read_is_from_the_match_day(layer(None), KEY))

    def test_a_referee_the_row_already_publishes_is_not_replaced(self):
        doc = {'referee': {'name_ar': 'حكم آخر'}, 'absent': {}}
        self.assertFalse(bf.fill_referee_from_the_live_layer(doc, layer(), KEY))
        self.assertEqual(doc['referee']['name_ar'], 'حكم آخر')


if __name__ == '__main__':
    unittest.main()
