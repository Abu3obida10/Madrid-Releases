"""A freshness row measures the copy the user sees, not the one the run built.

Owner 2026-12-19 (parent 06:54 EET): input_freshness.json reported match_channels.json as
`fresh · age_h 0.04 · stamp 2026-12-19T04:42:53Z` while the published file stood at
2026-12-19T02:22:15Z for 2.5 hours. The lane builds that file and puts the served copy back
with `git checkout --` before its commit, so the working tree holds a document that is thrown
away - and `input_stale_n: 0` closed the eye that was looking for a frozen feed.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import assert_content_age as aca  # noqa: E402


def _now():
    return aca.parse_stamp('2026-12-19T05:00:00Z')


class TheRowReadsOriginMain(unittest.TestCase):
    def setUp(self):
        self._orig = aca.read_the_published_copy

    def tearDown(self):
        aca.read_the_published_copy = self._orig

    def test_the_stamp_comes_from_the_published_blob_not_the_working_file(self):
        # the published copy is two hours old; a working-tree read would have called it fresh
        aca.read_the_published_copy = lambda path, ref='origin/main': (
            {'last_read_at': '2026-12-19T02:21:46Z'}, 'origin/main')
        ok, line, rec = aca.check({'file': 'match_channels.json', 'key': 'last_read_at',
                                   'max_age_h': 1, 'measured_from': 'origin/main'}, _now())
        self.assertEqual(rec['measured_from'], 'origin/main')
        self.assertEqual(rec['stamp'], '2026-12-19T02:21:46Z')
        self.assertFalse(ok)

    def test_a_fresh_published_copy_passes_and_says_which_copy_it_read(self):
        aca.read_the_published_copy = lambda path, ref='origin/main': (
            {'last_read_at': '2026-12-19T04:59:00Z'}, 'origin/main')
        ok, line, rec = aca.check({'file': 'match_channels.json', 'key': 'last_read_at',
                                   'max_age_h': 1, 'measured_from': 'origin/main'}, _now())
        self.assertTrue(ok)
        self.assertEqual(rec['measured_from'], 'origin/main')

    def test_a_published_copy_that_cannot_be_read_is_a_refusal_not_a_pass(self):
        aca.read_the_published_copy = lambda path, ref='origin/main': (None, 'origin/main has no match_channels.json')
        ok, line, rec = aca.check({'file': 'match_channels.json', 'key': 'last_read_at',
                                   'max_age_h': 1, 'measured_from': 'origin/main'}, _now())
        self.assertFalse(ok)
        self.assertEqual(rec['decision'], 'published_copy_unreadable')
        self.assertIn('origin/main has no match_channels.json', line)


class TheDefaultManifestAsksForIt(unittest.TestCase):
    def test_match_channels_is_measured_on_origin_main(self):
        rows = [e for e in aca.DEFAULT_MANIFEST if e['file'] == 'match_channels.json']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].get('measured_from'), 'origin/main')


if __name__ == '__main__':
    unittest.main()
