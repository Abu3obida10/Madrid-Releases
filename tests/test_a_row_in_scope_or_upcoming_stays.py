"""A live row stays if the centre lists it, or if it has not started and kicks off inside the week.

Owner 2026-12-13 (parent 04:46): the scope filter kept only what match_center listed, on the stated belief that "the app
reads the centre, the worker reads the centre". That belief stopped being true when the worker began reading match_live
as a source, so the filter was deleting exactly the rows the worker needed: the file went 462 rows to 384 in one cycle,
all 78 of them `not_started`, and the Yokohama x Nagasaki fixture at 06:00 left the tracked set with them.

The three counts are asserted separately, because a single number that merges "in the centre" with "upcoming" cannot
say which rule kept a row - and that is the defect the count was hiding.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import live_scope  # noqa: E402

NOW = '2026-12-13T02:00:00Z'


def row(key, status='not_started', kickoff='2026-12-13T04:00:00Z'):
    return {'match_key': key, 'status': status, 'kickoff_utc': kickoff}


class ARowInScopeOrUpcomingStays(unittest.TestCase):
    def test_a_row_the_centre_lists_stays(self):
        live = {'rows': [row('a', 'finished', '2026-12-13T01:00:00Z')]}
        self.assertEqual(live_scope.drop_out_of_scope(live, [{'match_key': 'a'}], NOW), (1, 0, 0))
        self.assertEqual([r['match_key'] for r in live['rows']], ['a'])

    def test_an_upcoming_row_the_centre_does_not_list_stays(self):
        live = {'rows': [row('ko')]}
        self.assertEqual(live_scope.drop_out_of_scope(live, [{'match_key': 'other'}], NOW), (0, 1, 0))
        self.assertEqual([r['match_key'] for r in live['rows']], ['ko'])

    def test_a_finished_row_the_centre_does_not_list_goes(self):
        live = {'rows': [row('old', 'finished', '2026-12-12T18:00:00Z')]}
        self.assertEqual(live_scope.drop_out_of_scope(live, [{'match_key': 'other'}], NOW), (0, 0, 1))
        self.assertEqual(live['rows'], [])

    def test_a_fixture_beyond_the_week_is_not_upcoming(self):
        live = {'rows': [row('far', 'not_started', '2026-12-25T18:00:00Z')]}
        self.assertEqual(live_scope.drop_out_of_scope(live, [{'match_key': 'other'}], NOW), (0, 0, 1))

    def test_an_empty_centre_leaves_the_file_exactly_as_it_was(self):
        live = {'rows': [row('a'), row('b')]}
        self.assertIsNone(live_scope.drop_out_of_scope(live, [], NOW))
        self.assertEqual(len(live['rows']), 2)


if __name__ == '__main__':
    unittest.main()
