#!/usr/bin/env python3
"""A failed run may not leave a build stamp behind it.

Owner 2026-12-16 (parent): run #500 finished `failure` at 03:49:20Z and the published feed still said
`feed_built_utc 03:48:56Z`. The stamp is written when the feed is built, which is before the push and before the
steps that check the push, so a late failure publishes a build the lane itself calls failed.

Run: python3 -m unittest tests.test_the_build_stamp_does_not_outlive_a_failed_run -v
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import feed_stamp_matches_the_run as G  # noqa: E402

RUN_START = '2026-12-16T03:24:59Z'


def doc(stamp):
    return {'feed_built_utc': stamp, 'matches': []}


class TheStampAgainstTheRun(unittest.TestCase):
    def test_a_failed_run_that_moved_the_stamp_is_refused(self):
        ok, msg = G.verdict(doc('2026-12-16T03:48:56Z'), RUN_START, 'failure')
        self.assertFalse(ok)
        self.assertIn('did not finish', msg)

    def test_a_failed_run_that_left_the_old_stamp_alone_passes(self):
        ok, msg = G.verdict(doc('2026-12-16T03:10:00Z'), RUN_START, 'failure')
        self.assertTrue(ok)
        self.assertIn('before this run started', msg)

    def test_a_successful_run_may_carry_its_own_stamp(self):
        self.assertTrue(G.verdict(doc('2026-12-16T03:48:56Z'), RUN_START, 'success')[0])

    def test_a_cancelled_run_is_judged_like_a_failure(self):
        self.assertFalse(G.verdict(doc('2026-12-16T03:48:56Z'), RUN_START, 'cancelled')[0])

    def test_no_readable_stamp_is_a_refusal_not_a_pass(self):
        self.assertFalse(G.verdict({'matches': []}, RUN_START, 'success')[0])
        self.assertFalse(G.verdict(doc('not-a-stamp'), RUN_START, 'success')[0])

    def test_a_run_with_no_start_time_cannot_be_judged(self):
        self.assertFalse(G.verdict(doc('2026-12-16T03:48:56Z'), '', 'failure')[0])

    def test_the_command_refuses_a_real_file_from_a_failed_run(self):
        tmp = tempfile.mkdtemp(prefix='feedstamp-')
        path = os.path.join(tmp, 'channels_freq_feed.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc('2026-12-16T03:48:56Z'), fh)
        rc = G.main(['--file', path, '--run-started', RUN_START, '--status', 'failure'])
        self.assertEqual(1, rc)
        rc = G.main(['--file', path, '--run-started', RUN_START, '--status', 'success'])
        self.assertEqual(0, rc)


if __name__ == '__main__':
    unittest.main()
