#!/usr/bin/env python3
"""One write, one clock read, one instant.

`test_apply_frequencies_patch_stamp` failed in a full run and passed alone. The cause was
not the test: `apply_frequencies_patch` stamped `channels_frequencies.json` in two calls - the marker through
`save_feed`, then `generated_at` written back from the stamp the first call returned, which rewrote the body and
moved the marker a second time. The file then carried two instants for one write, and the two only agreed when both
calls landed inside the same second. The writer now names every stamp field in one call; these tests pin that a
single call moves all of them to one value, and that a second call with an unchanged body moves nothing.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import feed_stamp
import stamp_fields  # noqa: E402

ALL = feed_stamp.STAMP_FIELDS + feed_stamp.MIRROR_FIELDS


class OneClockReadMovesEveryStamp(unittest.TestCase):
    def _doc(self):
        return {'channels': [{'channel_id': 'a', 'satellites': []}], 'updated': 'X', 'updated_at': 'X',
                'generated_at': 'X'}

    def test_one_call_puts_one_instant_in_every_stamp_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'channels_frequencies.json')
            doc = self._doc()
            feed_stamp.save_feed(path, doc, now=dt.datetime(2020, 1, 1, 0, 0, 0), fields=ALL)
            written = json.load(open(path, encoding='utf-8'))
            self.assertEqual(written['updated'], '2020-01-01T00:00:00Z')
            self.assertEqual(written['updated_at'], written['updated'], 'two instants for one write')
            self.assertEqual(written['generated_at'], written['updated'], 'the mirror names a different instant')

    def test_a_second_call_that_changes_nothing_moves_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'channels_frequencies.json')
            feed_stamp.save_feed(path, self._doc(), now=dt.datetime(2020, 1, 1, 0, 0, 0), fields=ALL)
            first = json.load(open(path, encoding='utf-8'))
            feed_stamp.save_feed(path, dict(first), now=dt.datetime(2020, 1, 1, 5, 0, 0), fields=ALL)
            second = json.load(open(path, encoding='utf-8'))
            for f in ALL:
                self.assertEqual(second[f], first[f], '%s moved while the body stood still' % f)

    def test_the_default_is_still_the_marker_only(self):
        # every other writer in the repo asks for the marker and nothing else; widening the default would move a
        # mirror in files that never asked for one
        # 2026-12-18 (parent 09:25 Cairo): the expectation here was two names and the default has been four since
        # 2026-12-13 - `content_updated_at` (the name a gate compares, set by the same call to the same instant) and
        # `generated_utc` (the clock the app measures a file's age by) joined WRITE_STAMPS in stamp_fields.py, which
        # is the one definition this module binds. The test asserted the list it remembered instead of the decision
        # that changed it, so it was red on main. What it protects is unchanged: the default is the writer's own
        # stamp names and nothing wider - the nine-name definition is not the default.
        self.assertEqual(feed_stamp.STAMP_FIELDS,
                         ('updated', 'updated_at', 'content_updated_at', 'generated_utc'))
        self.assertNotEqual(feed_stamp.STAMP_FIELDS, stamp_fields.STAMP_FIELDS,
                            'the whole definition became the default: every writer would move a read clock it never '
                            'asked for')


if __name__ == '__main__':
    unittest.main()
