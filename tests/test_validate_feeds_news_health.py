#!/usr/bin/env python3
"""The news block the app reads must carry its own source health, and must not contradict itself.

Owner 2026-12-09 (parent): the tests that asked this read the published news.json, so they went red and green by
the clock. The question is a guard's, and this is its test.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import validate_feeds as V  # noqa: E402


def run(doc):
    # add_error takes a dict result, not an object: {"errors": [...]}
    res = {'errors': [], 'warnings': []}
    V.check_news_health_block(res, [], {'doc': doc})
    return res['errors']


def block(**over):
    h = {'ok': True, 'failed': [], 'degraded': False,
         'feeds': {'declared': 13, 'read': 5, 'refused_known': 1, 'empty': 0, 'stale': 7, 'throttled_now': 0},
         'degraded_counts': {'refused_known': 1, 'empty': 0, 'stale': 7, 'throttled': 0}}
    h.update(over)
    return h


class TheNewsHealthBlock(unittest.TestCase):
    def test_a_block_that_agrees_with_itself_is_green(self):
        self.assertEqual(run({'source_health': block()}), [])

    def test_a_block_with_no_source_health_is_named(self):
        errs = run({'items': []})
        self.assertTrue(errs)
        self.assertIn('source_health', str(errs[0]))

    def test_a_counter_that_disagrees_with_its_own_list_is_red(self):
        b = block()
        b['degraded_counts']['throttled'] = 2
        errs = run({'source_health': b})
        self.assertTrue(errs, 'a block that says 2 throttled and counts 0 must not pass')
        self.assertIn('throttled', str(errs))

    def test_the_recorded_number_is_zero_and_dated(self):
        self.assertEqual(V.NEWS_HEALTH_DISAGREEMENTS, 0)
        self.assertTrue(V.NEWS_HEALTH_MEASURED)


if __name__ == '__main__':
    unittest.main()
