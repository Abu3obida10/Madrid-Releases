"""A removal the builder names is not evidence. The drop has to point at a read taken in this cycle.

Owner 2026-12-15 11:18 Cairo (parent): the caller passed no cycle stamp, so `_ghost_read_ok` measured the read
against `utcnow()`. The guard's own test pinned a read at a fixed date, so it was red from the day it was written,
and in the build every rule-dropped row - the ones handed `{'read': CENTRE_READ}` - was refused whenever the build
ran more than six hours after the centre was read: the run returned 3 and wrote nothing.

So the dates here are derived from the cycle stamp the guard is given, never written as literals, and the rules
pinned are:

  - a read taken inside this cycle passes, however long ago that cycle was;
  - a read from the previous cycle is refused;
  - a read that returned no rows, names no source, or is not a record at all is refused;
  - a bare set of keys carries no read record and excuses nothing.
"""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from scripts.build_match_details_feed import coverage_lost, _ghost_read_ok  # noqa: E402

NOW = datetime.datetime.utcnow().replace(microsecond=0)


def stamp(hours_ago):
    """A read time this many hours before now, in the shape the centre writes."""
    return (NOW - datetime.timedelta(hours=hours_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')


def read(hours_ago, rows=859):
    return {'source': 'match_center.json', 'read_at': stamp(hours_ago), 'rows': rows}


# The stamp the build hands the guard: the time the centre was read for THIS cycle.
CYCLE = stamp(0)


def indexes():
    prev = {'coverage_counts': {'goals': {'present': 10, 'checked_absent': 0}},
            'matches': {'k1': {'has': {'goals': True}}}}
    new = {'coverage_counts': {'goals': {'present': 9, 'checked_absent': 0}}, 'matches': {'k1': {'has': {}}}}
    return prev, new


class TestAGhostNeedsARead(unittest.TestCase):
    def test_a_record_with_no_source_is_not_a_read(self):
        self.assertFalse(_ghost_read_ok({'read_at': stamp(0), 'rows': 5}, CYCLE))
        self.assertFalse(_ghost_read_ok({'source': 'match_center.json', 'rows': 5}, CYCLE))

    def test_a_read_with_no_rows_is_not_a_read(self):
        self.assertFalse(_ghost_read_ok(read(0, rows=0), CYCLE))

    def test_a_read_taken_inside_this_cycle_passes_however_old_the_cycle_is(self):
        # a read 7 hours old on a cycle that is 8 hours old: the read is an hour INTO the cycle, so it is this one
        cycle = stamp(8)
        self.assertTrue(_ghost_read_ok(read(7), cycle))
        self.assertTrue(_ghost_read_ok(read(0), CYCLE))

    def test_a_read_from_the_previous_cycle_is_refused(self):
        # the cycle was read 2 hours ago; the record points at a read 4 hours ago - the cycle before this one
        self.assertFalse(_ghost_read_ok(read(4), stamp(2)))

    def test_a_read_older_than_the_window_is_refused(self):
        self.assertFalse(_ghost_read_ok(read(27), CYCLE))

    def test_a_ghost_on_a_source_nobody_read_is_refused(self):
        prev, new = indexes()
        lost = coverage_lost(prev, new, {'k1': {'fixture': 'a x b'}}, CYCLE)
        self.assertIn('goals', lost, 'a ghost with no read record must not excuse the drop')

    def test_a_ghost_on_a_stale_read_is_refused(self):
        prev, new = indexes()
        self.assertIn('goals', coverage_lost(prev, new, {'k1': {'read': read(4)}}, stamp(2)))

    def test_a_ghost_on_a_read_that_returned_no_rows_is_refused(self):
        prev, new = indexes()
        self.assertIn('goals', coverage_lost(prev, new, {'k1': {'read': read(0, rows=0)}}, CYCLE))

    def test_a_ghost_on_a_read_from_this_cycle_passes(self):
        prev, new = indexes()
        self.assertEqual(coverage_lost(prev, new, {'k1': {'read': read(0)}}, CYCLE), {})

    def test_the_cycle_stamp_and_not_the_clock_decides(self):
        # the same read, one day old, is this cycle's when the cycle was read a day ago and refused when it was
        # read today - which is the whole defect: the answer used to depend on how long after the cycle it ran
        self.assertTrue(_ghost_read_ok(read(24), stamp(25)))
        self.assertFalse(_ghost_read_ok(read(24), stamp(0)))

    def test_a_bare_set_of_keys_excuses_nothing(self):
        prev, new = indexes()
        self.assertIn('goals', coverage_lost(prev, new, {'k1'}, CYCLE))


if __name__ == '__main__':
    unittest.main()
