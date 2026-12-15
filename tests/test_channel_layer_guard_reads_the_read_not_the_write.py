"""The channels lane guard must measure when the source was READ, not when the file was WRITTEN.

Owner 2026-12-15 13:00 Cairo (parent): `channel_layer_guard.py` read the layer's `updated` field. That field moves
every time the file is rewritten, and the lane rewrites it hourly even when it read nothing new, so the guard
passed step 6 of `refresh-channels-30` at 10:00Z on a layer whose newest page read was 27.0 hours old. A guard
that measures a write and calls it freshness is the defect it exists to catch.

These tests are written so a revert to `updated` goes red, and the last one shows why: it runs the old rule on the
same layer and asserts that the old rule passed it.
"""
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import channel_layer_guard as guard  # noqa: E402

FMT = '%Y-%m-%dT%H:%M:%SZ'


def ago(hours):
    return (datetime.datetime.utcnow() - datetime.timedelta(hours=hours)).strftime(FMT)


def layer(updated, fetched):
    return {'schema': 'channel-ys-layer', 'updated': updated,
            'matches': [{'match_key': 'k%d' % i, 'fetched_at': f} for i, f in enumerate(fetched)]}


def run(doc):
    fd, path = tempfile.mkstemp(suffix='.json')
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = guard.main(['channel_layer_guard.py', '--path', path])
    finally:
        os.unlink(path)
    return code, out.getvalue()


class TheGuardReadsTheRead(unittest.TestCase):
    def test_a_file_written_a_minute_ago_from_reads_a_day_old_is_stale(self):
        """The exact shape that passed on 2026-12-15: a fresh write over a layer nobody re-read."""
        code, text = run(layer(ago(1 / 60.0), [ago(27.0)]))
        self.assertEqual(1, code, text)
        self.assertIn('27.0 h', text)
        self.assertIn('past the 12.0 h limit', text)

    def test_a_fresh_read_is_fresh_even_when_the_file_stamp_is_old(self):
        """The other direction: the file stamp must not be able to make a fresh read look stale."""
        code, text = run(layer(ago(30.0), [ago(0.5)]))
        self.assertEqual(0, code, text)
        self.assertIn('fresh', text)

    def test_the_newest_row_wins_not_the_first(self):
        # The first row is the oldest: reading `matches[0]` would call this layer 20 h old.
        code, text = run(layer(ago(1 / 60.0), [ago(20.0), ago(0.2), ago(19.0)]))
        self.assertEqual(0, code, text)
        self.assertIn('0.2 h', text)

    def test_a_layer_with_no_read_time_falls_back_and_says_so(self):
        doc = layer(ago(1 / 60.0), [])
        doc['matches'] = [{'match_key': 'k0'}]
        code, text = run(doc)
        self.assertEqual(0, code, text)
        self.assertIn('FILE WRITE time', text)

    def test_the_old_rule_would_have_passed_the_stale_layer(self):
        """The red proof: read `updated` the way the guard used to and the same layer comes back green."""
        doc = layer(ago(1 / 60.0), [ago(27.0)])
        stamp = datetime.datetime.strptime(doc['updated'], FMT)
        old_age = (datetime.datetime.utcnow() - stamp).total_seconds() / 3600.0
        self.assertLess(old_age, 12.0, 'the old rule should call this layer publishable, which is the bug')
        code, _ = run(doc)
        self.assertEqual(1, code)


if __name__ == '__main__':
    unittest.main()
