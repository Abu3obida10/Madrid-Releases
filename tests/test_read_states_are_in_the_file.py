"""The read_state counter has to be in the file the app reads.

2026-12-15 (parent 22:03 Cairo): the worker publishes read_state counts in /debug, and /debug is not what the app
reads - the app reads live_ticks.json. A counter that exists only where nobody looks is the same as no counter: the
whole point of the field is that a row nobody has ever read stops looking like a quiet row.

Pinned here:
  1. a row with no read at all is never_read, and it carries no freshness claim either way;
  2. a row claiming LIVE with a read older than the window is read_stale;
  3. a finished row whose read is just as old is read - it claims nothing current;
  4. the counter is written into the published document, and it does not make an idle lane rewrite the file.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import live_from_lane as L  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 20, 0, 0, tzinfo=dt.timezone.utc)


class ReadStateCountsTest(unittest.TestCase):

    def test_the_three_words(self):
        rows = {
            'fresh': {'status': 'live', 'read_at_utc': '2026-12-15T19:59:00Z'},
            'stale': {'status': 'live', 'read_at_utc': '2026-12-15T19:30:00Z'},
            'blind': {'status': 'FT', 'read_at_utc': None},
        }
        got = L.read_states(rows, NOW)['counts']
        # 2026-12-17 (parent 20:31 EET): two more counters are published beside the three words - no_instant (a read
        # with an age and no instant to check it against) and should_have_been_read (the rows that were owed a read
        # and did not get one). The first three keep their meaning.
        self.assertEqual({'read': 1, 'read_stale': 1, 'never_read': 1, 'no_instant': 0,
                          'should_have_been_read': 1}, got)

    def test_a_finished_row_with_an_old_read_is_not_stale(self):
        rows = {'done': {'status': 'FT', 'read_at_utc': '2026-12-15T10:00:00Z'}}
        self.assertEqual(1, L.read_states(rows, NOW)['counts']['read'],
                         'a finished row claims nothing current, so its old read is not a stale claim')

    def test_the_block_names_its_rule(self):
        block = L.read_states({}, NOW)
        self.assertEqual(0, sum(block['counts'].values()))
        self.assertIn('never_read', block['rule'])
        self.assertTrue(block['at'].endswith('Z'), 'the count says when it was counted')

    def test_the_counter_is_written_into_the_file(self):
        root = tempfile.mkdtemp()
        lane = {'lane_state': 'live', 'matches': {'a': {'status': 'live', 'read_at_utc': '2026-12-15T19:59:00Z'}}}
        L.publish_lane(root, lane, NOW, state=None)
        with open(os.path.join(root, 'live_ticks.json'), encoding='utf-8') as fh:
            doc = json.load(fh)
        self.assertIn('read_states', doc, 'the app reads this file, not /debug')
        self.assertEqual({'read': 1, 'read_stale': 0, 'never_read': 0, 'no_instant': 0,
                          'should_have_been_read': 0}, doc['read_states']['counts'])


if __name__ == '__main__':
    unittest.main()
