"""The commentator header may not say something the rows contradict.

Pipeline parent 2026-12-11. On the served files `commentators_checked_at` read `2026-12-05T16:00:00Z` while the
newest per-row `commentator_read_at_utc` was `2026-12-09T20:04Z` on match_live and `2026-12-10T11:28Z` on the
centre: the header was a third fact, older than the data it claimed to summarise, and it is the number every lane
and every guard reads. It now comes from the rows, and it carries the coverage beside it so "Dec 10" cannot read
as "everything was checked" - 103 rows carried a stamp out of the 704 that name a commentator.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import commentator_job as J  # noqa: E402
import publish_guard as G  # noqa: E402


def row(key, stamp=None, name=None):
    r = {'match_key': key}
    if stamp:
        r['commentator_read_at_utc'] = stamp
    if name:
        r['commentator_ar'] = name
    return r


class TheHeaderIsDerivedFromTheRows(unittest.TestCase):

    def test_the_newest_row_stamp_is_the_header(self):
        top = J.header_from_rows([row('a', '2026-12-09T02:29:46Z', 'x'),
                                  row('b', '2026-12-10T11:28:53Z', 'y'),
                                  row('c', '2026-12-09T20:04:26Z')])
        self.assertEqual(top['commentators_checked_at'], '2026-12-10T11:28:53Z')

    def test_the_coverage_travels_beside_the_stamp(self):
        top = J.header_from_rows([row('a', '2026-12-10T11:28:53Z', 'x'), row('b', name='y'), row('c')])
        self.assertEqual(top['commentators_rows_read'], 1)
        self.assertEqual(top['commentators_rows_named'], 2)

    def test_a_run_with_no_read_stamp_does_not_erase_the_one_on_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'match_live.json')
            json.dump({'rows': [row('a')], 'commentators_checked_at': '2026-12-10T11:28:53Z'}, open(path, 'w'))
            G.merge_rows(path, [row('a')], ('commentator_ar',), top=J.header_from_rows([row('a')]))
            self.assertEqual(json.load(open(path))['commentators_checked_at'], '2026-12-10T11:28:53Z')

    def test_the_merge_writes_the_derived_header_not_the_run_time(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'match_live.json')
            json.dump({'rows': [row('a')], 'commentators_checked_at': '2026-12-05T16:00:00Z'}, open(path, 'w'))
            rows = [row('a', '2026-12-09T20:04:26Z', 'x')]
            G.merge_rows(path, rows, ('commentator_ar', 'commentator_read_at_utc'),
                         top=J.header_from_rows(rows))
            doc = json.load(open(path))
            self.assertEqual(doc['commentators_checked_at'], '2026-12-09T20:04:26Z')
            self.assertEqual(doc['commentators_rows_read'], 1)
            self.assertEqual(doc['commentators_rows_named'], 1)


if __name__ == '__main__':
    unittest.main()
