"""A referee read long before the match is not published; one read inside the file's own freshness window is.

The channel lane reads a ysscores page and records when it read it. A referee is appointed hours before kickoff, so
a stale read can name a referee the appointment replaced. The bound used to be the match's own calendar day, which
refused a name read five hours before kickoff because the clock had crossed midnight (Preston x Middlesbrough, read
2026-12-11T20:31:51Z, kickoff 2026-12-12T12:30Z). It is now the number the centre already uses for the same value,
`VALUE_FRESH_HOURS = 24`, measured against the kickoff the key states. A page that does not name both teams is still
refused before any date is looked at.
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

    def test_a_read_outside_the_freshness_window_is_not_published_and_says_so(self):
        # 2026-12-08T18:41:04Z is 47 hours before this key's kickoff: outside the 24-hour bound the centre uses
        doc = {'absent': {'referee': 'not_read_this_cycle'}}
        self.assertFalse(bf.fill_referee_from_the_live_layer(doc, layer(fetched_at='2026-12-08T18:41:04Z'), KEY))
        self.assertNotIn('referee', doc)
        self.assertEqual(doc['absent']['referee'], 'stale_read')

    def test_a_page_that_does_not_name_both_teams_is_refused(self):
        doc = {'absent': {}}
        self.assertFalse(bf.fill_referee_from_the_live_layer(doc, layer(score=1.0), KEY))
        self.assertNotIn('referee', doc)
        self.assertNotEqual(doc['absent'].get('referee'), 'stale_read')

    def test_the_bound_is_the_keys_own_kickoff(self):
        # kickoff is 2026-12-10T17:45Z: 23 hours either side is inside the bound, 25 hours is outside
        self.assertTrue(bf.layer_read_is_from_the_match_day(layer('2026-12-09T18:45:00Z'), KEY))
        self.assertTrue(bf.layer_read_is_from_the_match_day(layer('2026-12-11T16:45:00Z'), KEY))
        self.assertFalse(bf.layer_read_is_from_the_match_day(layer('2026-12-09T16:45:00Z'), KEY))

    def test_a_read_with_no_time_is_not_from_any_day(self):
        self.assertFalse(bf.layer_read_is_from_the_match_day(layer(''), KEY))
        self.assertFalse(bf.layer_read_is_from_the_match_day(layer(None), KEY))

    def test_a_referee_the_row_already_publishes_is_not_replaced(self):
        doc = {'referee': {'name_ar': 'حكم آخر'}, 'absent': {}}
        self.assertFalse(bf.fill_referee_from_the_live_layer(doc, layer(), KEY))
        self.assertEqual(doc['referee']['name_ar'], 'حكم آخر')


if __name__ == '__main__':
    unittest.main()
