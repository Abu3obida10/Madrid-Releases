"""The channel layer is measured on the newest page read it holds, not on its content stamp.

`channel_ys_layer.json` carries two clocks: `updated`, which moves whenever the file is rewritten, and one
`fetched_at` per match page. On 2026-12-14 the file said 22:54Z while the newest page behind it had been read at
08:03Z, so a guard that reads the content stamp calls a 27-hour-old layer fresh. These cases pin the guard to the
read, and to the newest one.
"""

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import assert_content_age as guard  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 12, 0, 0, tzinfo=dt.timezone.utc)


def stamp(hours_ago):
    return (NOW - dt.timedelta(hours=hours_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')


class ContentAgeReadsTheNewestRead(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def layer(self, updated_hours_ago, fetched_hours_ago):
        path = os.path.join(self.tmp, 'channel_ys_layer.json')
        doc = {'schema': 1,
               'updated': stamp(updated_hours_ago),
               'matches': [{'match_key': 'k%d' % i, 'fetched_at': None if h is None else stamp(h)}
                           for i, h in enumerate(fetched_hours_ago)]}
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f)
        return path

    def entry(self, path):
        return {'file': path, 'key': 'updated', 'max_age_h': 6,
                'max_of': 'matches.fetched_at', 'schema': None}

    def test_a_moved_content_stamp_does_not_make_the_layer_fresh(self):
        ok, line = guard.check(self.entry(self.layer(1, [27.7, 30.0])), NOW)
        self.assertFalse(ok, line)
        self.assertIn('STALE', line)
        self.assertIn('27.7 h old', line)
        self.assertIn('measured on matches.fetched_at', line)

    def test_the_newest_read_is_the_one_measured(self):
        ok, line = guard.check(self.entry(self.layer(1, [30.0, 1.5, 9.0])), NOW)
        self.assertTrue(ok, line)
        self.assertIn('1.5 h old', line)
        self.assertIn('newest of 3 rows', line)

    def test_rows_that_hold_no_read_cannot_prove_freshness(self):
        ok, line = guard.check(self.entry(self.layer(1, [None, None])), NOW)
        self.assertFalse(ok, line)
        self.assertIn('NO STAMP', line)

    def test_the_layer_is_guarded_and_carries_a_limit(self):
        found = [e for e in guard.DEFAULT_MANIFEST if e['file'] == 'channel_ys_layer.json']
        self.assertEqual(1, len(found), 'the layer every channel is read from must be in the manifest')
        self.assertEqual('matches.fetched_at', found[0]['max_of'])
        self.assertEqual(6, found[0]['max_age_h'])


if __name__ == '__main__':
    unittest.main()
