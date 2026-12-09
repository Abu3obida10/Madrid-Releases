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
         'not_read': [{'name': 'a', 'state': 'refused'}] + [{'name': 's%d' % i, 'state': 'stale'} for i in range(7)],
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

    def test_an_honest_throttle_is_not_a_disagreement(self):
        # Owner 2026-12-09 (parent 10:20): before this fix the first real throttle read as
        # "degraded_counts.throttled=1 but feeds.throttled=None" and turned the gate red on weather.
        b = block()
        b['feeds'].update({'read': 4, 'throttled_now': 1})
        b['degraded_counts']['throttled'] = 1
        b['not_read'] = [{'name': 'k', 'state': 'throttled'}] + [{'name': 's%d' % i, 'state': 'stale'} for i in range(7)] \
            + [{'name': 'r', 'state': 'refused'}]
        self.assertEqual(run({'source_health': b}), [])

    def test_blocked_is_counted_and_checked_against_its_rows(self):
        b = block()
        b['feeds'].update({'read': 4, 'blocked_now': 1})
        b['degraded_counts']['blocked'] = 1
        b['not_read'] = [{'name': 'k', 'state': 'blocked'}] + [{'name': 's%d' % i, 'state': 'stale'} for i in range(7)] \
            + [{'name': 'r', 'state': 'refused'}]
        self.assertEqual(run({'source_health': b}), [])
        b['not_read'][0]['state'] = 'stale'
        self.assertTrue(run({'source_health': b}), 'a blocked count with no blocked row must be named')

    def test_a_state_outside_the_closed_set_is_named(self):
        b = block()
        b['not_read'] = [{'name': 'x', 'state': 'sleeping'}]
        self.assertIn('sleeping', str(run({'source_health': b})))

    def test_a_desk_refused_for_a_week_is_a_warning_not_an_error(self):
        b = block()
        b['not_read'] = [{'name': 'x', 'state': 'refused', 'review_due': True, 'blocked_days': 9}] \
            + [{'name': 's%d' % i, 'state': 'stale'} for i in range(7)]
        res = {'errors': [], 'warnings': []}
        V.check_news_health_block(res, [], {'doc': {'source_health': b}})
        self.assertEqual(res['errors'], [])
        self.assertEqual([w['check'] for w in res['warnings']], ['news_feed_review_due'])

    def test_the_closed_set_names_every_state_the_builder_can_write(self):
        import build_news_ticker as B
        self.assertTrue(set(B.NOT_READ_REASONS) <= set(V.NEWS_NOT_READ_STATES),
                        'the builder has a state the gate does not know: %s'
                        % sorted(set(B.NOT_READ_REASONS) - set(V.NEWS_NOT_READ_STATES)))

    def test_the_recorded_number_is_zero_and_dated(self):
        self.assertEqual(V.NEWS_HEALTH_DISAGREEMENTS, 0)
        self.assertTrue(V.NEWS_HEALTH_MEASURED)


if __name__ == '__main__':
    unittest.main()
