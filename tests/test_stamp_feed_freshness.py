"""The served feed says when it was last looked at, so a stale file is a lane that did not run.

Measured on refresh-channels-30 run 48343589567 (2026-12-09 16:00:55Z): the job spent 34.0 of its 45 minutes in
one step, 20.8 of them in forward_walk.py and the rest in the page fetch, and match_channels.json stood at
15:53:37Z while the cadence is 30 minutes. A file that only moves when a row moves cannot show that, because a
quiet cycle and a dead lane leave the same bytes.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import stamp_feed_freshness as S


class TheStampMovesOnAQuietCycle(unittest.TestCase):

    def test_checked_at_is_written_and_the_marker_follows_it(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'match_channels.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'matches': [], 'updated_at': '2026-12-09T15:53:37Z'}, f)
            moved, marker = S.stamp(path, checked_at='2026-12-09T17:00:00Z')
            doc = json.load(open(path, encoding='utf-8'))
            self.assertEqual(doc['checked_at'], '2026-12-09T17:00:00Z')
            self.assertEqual(doc['updated_at'], marker)
            self.assertTrue(moved, 'a run that only looked still has to move the marker')

    def test_the_rows_are_not_touched(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'match_channels.json')
            rows = [{'match_key': '2026-12-10|20:00|ys:1|ys:2', 'channel_state': 'announced'}]
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'matches': rows}, f)
            S.stamp(path, checked_at='2026-12-09T17:00:00Z')
            doc = json.load(open(path, encoding='utf-8'))
            self.assertEqual(doc['matches'], rows)


class TheStampIsRefusedOnAFailedCycle(unittest.TestCase):
    """A marker that moves when nothing was read says "updated" while the source was never asked."""

    def _log(self, d, rounds):
        import os
        os.makedirs(os.path.join(d, 'pipeline'), exist_ok=True)
        path = os.path.join(d, 'pipeline', 'ys_fetch_log.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'rounds': rounds}, f)
        return path

    def test_a_round_that_errored_blocks_the_stamp(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = self._log(d, [{'at': '2026-12-09T17:00:00Z', 'pages': 0, 'first_error': '403 from ysscores'}])
            ok, why = S.fetch_round_ok(path)
            self.assertFalse(ok)
            self.assertIn('403', why)

    def test_a_round_that_read_no_page_blocks_the_stamp(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = self._log(d, [{'at': '2026-12-09T17:00:00Z', 'pages': 0, 'first_error': None}])
            ok, _ = S.fetch_round_ok(path)
            self.assertFalse(ok)

    def test_a_clean_round_allows_it(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = self._log(d, [{'at': '2026-12-09T17:00:00Z', 'pages': 2, 'first_error': None}])
            ok, why = S.fetch_round_ok(path)
            self.assertTrue(ok, why)

    def test_no_log_at_all_blocks_it(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            ok, _ = S.fetch_round_ok(os.path.join(d, 'pipeline', 'ys_fetch_log.json'))
            self.assertFalse(ok)


if __name__ == '__main__':
    unittest.main()
