"""A removal the builder names is not evidence. The drop has to point at a read taken in this cycle."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from scripts.build_match_details_feed import coverage_lost, _ghost_read_ok  # noqa: E402

FRESH = {'source': 'match_center.json', 'read_at': '2026-12-14T08:00:00Z', 'rows': 859}
STALE = {'source': 'match_center.json', 'read_at': '2026-12-13T08:00:00Z', 'rows': 859}
EMPTY = {'source': 'match_center.json', 'read_at': '2026-12-14T08:00:00Z', 'rows': 0}


def indexes():
    prev = {'coverage_counts': {'goals': {'present': 10, 'checked_absent': 0}},
            'matches': {'k1': {'has': {'goals': True}}}}
    new = {'coverage_counts': {'goals': {'present': 9, 'checked_absent': 0}}, 'matches': {'k1': {'has': {}}}}
    return prev, new


class TestAGhostNeedsARead(unittest.TestCase):
    def test_a_record_with_no_source_is_not_a_read(self):
        self.assertFalse(_ghost_read_ok({'read_at': '2026-12-14T08:00:00Z', 'rows': 5}))
        self.assertFalse(_ghost_read_ok({'source': 'match_center.json', 'rows': 5}))

    def test_a_read_with_no_rows_is_not_a_read(self):
        self.assertFalse(_ghost_read_ok(EMPTY))

    def test_a_read_from_an_older_cycle_is_not_this_cycle(self):
        self.assertFalse(_ghost_read_ok(STALE, cycle_stamp='2026-12-14T09:00:00Z'))
        self.assertTrue(_ghost_read_ok(FRESH, cycle_stamp='2026-12-14T09:00:00Z'))

    def test_a_ghost_on_a_source_nobody_read_is_refused(self):
        prev, new = indexes()
        lost = coverage_lost(prev, new, {'k1': {'fixture': 'a x b'}})
        self.assertIn('goals', lost, 'a ghost with no read record must not excuse the drop')

    def test_a_ghost_on_a_stale_read_is_refused(self):
        prev, new = indexes()
        self.assertIn('goals', coverage_lost(prev, new, {'k1': {'read': STALE}}))

    def test_a_ghost_on_a_read_that_returned_no_rows_is_refused(self):
        prev, new = indexes()
        self.assertIn('goals', coverage_lost(prev, new, {'k1': {'read': EMPTY}}))

    def test_a_ghost_on_a_read_from_this_cycle_passes(self):
        prev, new = indexes()
        self.assertEqual(coverage_lost(prev, new, {'k1': {'read': FRESH}}), {})

    def test_a_bare_set_of_keys_excuses_nothing(self):
        prev, new = indexes()
        self.assertIn('goals', coverage_lost(prev, new, {'k1'}))


if __name__ == '__main__':
    unittest.main()
