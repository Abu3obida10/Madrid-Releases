"""Owner 2026-12-09 (parent): the metric said "no source page was ever read" and counted "no page read in this
cycle". A name that lies about its own subject is the defect this audit exists to find, so the metric is now
`not_probed_this_cycle` and reads `probed` - the field that means exactly that.

`probed_ever` is not written by build_match_details_feed.py at all (0 of 916 index rows carry it), so it is a
separate item at that builder's owner. It is deliberately not consulted here: a preference for a field nobody
writes would make this number change meaning the day somebody starts writing it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


class TheMetricCountsThisCycle(unittest.TestCase):
    def metric(self, rows):
        res = {'metrics': {}, 'sets': {}, 'warnings': [], 'errors': []}
        V.check_match_details(res, rows, {})
        return {k: v['count'] for k, v in res['metrics'].items()}

    def row(self, **kw):
        base = {'has': {'venue': True}, 'absent': {}, 'status': 'finished'}
        base.update(kw)
        return base

    def test_a_carried_row_counts_because_no_page_was_read_for_it_this_cycle(self):
        rows = [('k1', self.row(probed=False, probed_ever=True))]
        self.assertEqual(1, self.metric(rows)['not_probed_this_cycle'])

    def test_a_row_read_this_cycle_does_not_count(self):
        rows = [('k1', self.row(probed=True, probed_ever=False))]
        self.assertEqual(0, self.metric(rows)['not_probed_this_cycle'])

    def test_a_row_no_page_was_read_for_counts(self):
        rows = [('k1', self.row(probed=False))]
        self.assertEqual(1, self.metric(rows)['not_probed_this_cycle'])

    def test_the_old_name_is_gone_from_the_gate(self):
        self.assertNotIn('not_probed', V.REPORTING_CHECKS)
        self.assertIn('not_probed_this_cycle', V.REPORTING_CHECKS)

    def test_the_message_says_this_cycle_and_never_says_ever(self):
        res = {'metrics': {}, 'sets': {}, 'warnings': [], 'errors': []}
        V.check_match_details(res, [('k1', self.row(probed=False))], {})
        detail = res['metrics']['not_probed_this_cycle']['detail']
        self.assertIn('this cycle', detail)
        self.assertNotIn('ever', detail)


if __name__ == '__main__':
    unittest.main()
