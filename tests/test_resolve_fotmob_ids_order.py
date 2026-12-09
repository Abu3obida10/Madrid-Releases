"""The id resolver's queue order: a fixture the user is shown goes before one nobody follows, and inside the
followed group the screen's own week goes before backfill. A pure reordering: no row is dropped, none added."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import resolve_fotmob_ids as r  # noqa: E402

CUT = '2026-12-09T03:00:00Z'


def row(key, kick, followed=True):
    return {'match_key': key, 'kickoff_utc': kick, 'followed': followed}


class TheOrder(unittest.TestCase):
    def test_without_the_flag_the_centre_order_is_kept(self):
        rows = [row('a', '2026-12-20T18:00:00Z', False), row('b', '2026-12-09T18:00:00Z', True)]
        self.assertEqual([x['match_key'] for x in r.order_targets(rows)], ['a', 'b'])

    def test_a_followed_fixture_goes_before_one_nobody_follows(self):
        rows = [row('unfollowed', '2026-12-09T18:00:00Z', False), row('followed', '2026-12-20T18:00:00Z', True)]
        got = r.order_targets(rows, True, CUT)
        self.assertEqual([x['match_key'] for x in got], ['followed', 'unfollowed'])

    def test_the_soonest_kickoff_wins_inside_the_followed_group(self):
        rows = [row('next_week', '2026-12-15T18:00:00Z'), row('tonight', '2026-12-09T18:00:00Z'),
                row('tomorrow', '2026-12-10T18:00:00Z')]
        got = r.order_targets(rows, True, CUT)
        self.assertEqual([x['match_key'] for x in got], ['tonight', 'tomorrow', 'next_week'])

    def test_a_fixture_still_to_kick_off_beats_last_weeks_backfill(self):
        rows = [row('last_week', '2026-11-29T16:00:00Z'), row('later_today', '2026-12-09T20:00:00Z')]
        got = r.order_targets(rows, True, CUT)
        self.assertEqual([x['match_key'] for x in got], ['later_today', 'last_week'])

    def test_a_row_with_no_kickoff_sorts_last_inside_its_group(self):
        rows = [row('no_kick', None), row('later_today', '2026-12-09T20:00:00Z')]
        got = r.order_targets(rows, True, CUT)
        self.assertEqual([x['match_key'] for x in got], ['later_today', 'no_kick'])

    def test_no_row_is_dropped_or_invented(self):
        rows = [row('a', '2026-12-09T18:00:00Z'), row('b', None, False), row('c', '2026-12-12T18:00:00Z')]
        got = r.order_targets(rows, True, CUT)
        self.assertEqual(sorted(x['match_key'] for x in got), ['a', 'b', 'c'])
        self.assertEqual(len(got), len(rows))


if __name__ == '__main__':
    unittest.main()
