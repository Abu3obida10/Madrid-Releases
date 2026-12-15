"""A fixture that has not kicked off cannot have finished, whatever its row says.

Owner 2026-12-15 (parent 22:41). The return leg of Raja v Al Ahly (`2027-01-15|17:00|ys:101667|ys:101745`) published
`status: finished` with `kickoff_utc: null`. The same two clubs had finished the first leg on 2026-11-29, so the word
was true of one fixture and carried onto the other. On the screen that is a match five weeks away marked as over,
with no result under it - worse than a match that says it does not know.

The old rule in `resolve_status` said "a result read plus a kickoff beyond the play window is finished". It never ran
on a row with no kickoff: a stored `finished` returned before the kickoff was ever looked at, so the absence passed.
These two rows are both in the same test, because a guard that refuses the first leg as well would be a guard that
hides every real result.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 22, 45)


class TheFutureIsNotFinished(unittest.TestCase):
    def test_the_return_leg_with_no_kickoff_is_not_finished(self):
        rec = {'match_key': '2027-01-15|17:00|ys:101667|ys:101745',
               'status': 'finished', 'kickoff_utc': None, 'kickoff_state': 'not_announced',
               'kickoff_time_unknown': True, 'status_as_of': '2026-12-15T12:37:35Z'}
        status, _label, why = B.resolve_status(rec, NOW)
        self.assertIsNone(status, 'a fixture with no kickoff time cannot be published as finished')
        self.assertTrue(why and 'kickoff' in why)
        self.assertEqual(rec.get('status_unresolved_code'), B.FINISHED_WITHOUT_PROOF)
        # the read that claimed it is still on the row, so a reader can see who said so
        self.assertEqual(rec.get('status_as_of'), '2026-12-15T12:37:35Z')

    def test_a_kickoff_still_ahead_is_not_finished(self):
        rec = {'match_key': '2027-01-15|17:00|ys:101667|ys:101745', 'status': 'finished',
               'kickoff_utc': '2027-01-15T17:00:00Z', 'score_home': 2, 'score_away': 1}
        status, _label, _why = B.resolve_status(rec, NOW)
        self.assertIsNone(status)
        self.assertEqual(rec.get('status_unresolved_code'), B.FINISHED_WITHOUT_PROOF)

    def test_the_first_leg_keeps_its_result(self):
        rec = {'match_key': '2026-11-29|16:00|ys:101745|ys:101667', 'status': 'finished',
               'kickoff_utc': '2026-11-29T16:00:00Z', 'score_home': 4, 'score_away': 0}
        status, _label, why = B.resolve_status(rec, NOW)
        self.assertEqual(status, 'finished', 'a played fixture with a result must keep its result')
        self.assertIsNone(why)
        self.assertNotIn('status_unresolved_code', rec)

    def test_a_derived_finished_still_works(self):
        # no stored word at all: the result plus a kickoff beyond the play window is what makes it finished
        rec = {'match_key': '2026-12-01|16:00|ys:1|ys:2',
               'kickoff_utc': '2026-12-01T16:00:00Z', 'score_home': 2, 'score_away': 1}
        status, _label, _why = B.resolve_status(rec, NOW)
        self.assertEqual(status, 'finished')


if __name__ == '__main__':
    unittest.main()
