"""A statistics conflict recorded after a document was built reaches the file the screen reads.

Owner 2026-12-13 (parent): measured on a full `--write` build - `stats_conflicts_recorded` 12, `published` 1,
`not_delivered` 11. The shaping was never the defect: `stats_block()` on the statistics row returns the conflict.

The branch was named by recording `id(docs[key])` at every place that stores a document and printing the line that
stored the id which actually shipped: `docs[mk] = _kept` in the stopped-row path. That row publishes the document an
earlier build wrote, so the statistics block on it is the one it was built with, and a conflict recorded afterwards
had nowhere to land.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as f  # noqa: E402


class TheConflictReachesTheDocument(unittest.TestCase):
    def doc(self):
        return {'match_key': 'k', 'stats': {'rows': [{'key': 'shots', 'home': 1, 'away': 0}],
                                            'source': 'match_stats.json', 'read_at_utc': '2026-12-13T16:00:00Z'}}

    def stats_row(self):
        return {'match_key': 'k', 'stats_conflicts': [
            {'key': 'yellow_cards', 'label_ar': 'كروت صفراء', 'home': 2, 'away': 3, 'status': 'conflict',
             'rule': 'the two readings disagree', 'sources': [{'source': 'a', 'url': 'u', 'home': 2, 'away': 3}]}]}

    def test_the_conflict_is_added_with_both_readings_the_rule_and_the_reason(self):
        d = self.doc()
        self.assertEqual(1, f.a_conflict_recorded_after_the_document_was_built('k', d, self.stats_row()))
        c = d['stats']['conflicts'][0]
        self.assertEqual(('yellow_cards', 2, 3), (c['key'], c['home'], c['away']))
        self.assertEqual('the two readings disagree', c['rule'])
        self.assertIn('the two readings disagree', c['why_served_nothing'])
        self.assertEqual(1, d['stats_conflicts_carried'])

    def test_it_is_not_added_twice(self):
        d = self.doc()
        f.a_conflict_recorded_after_the_document_was_built('k', d, self.stats_row())
        self.assertIsNone(f.a_conflict_recorded_after_the_document_was_built('k', d, self.stats_row()))
        self.assertEqual(1, len(d['stats']['conflicts']))

    def test_a_document_with_no_statistics_block_gets_nothing(self):
        d = {'match_key': 'k'}
        self.assertIsNone(f.a_conflict_recorded_after_the_document_was_built('k', d, self.stats_row()))
        self.assertNotIn('stats', d)

    def test_a_row_with_no_recorded_conflict_changes_nothing(self):
        d = self.doc()
        self.assertIsNone(f.a_conflict_recorded_after_the_document_was_built('k', d, {'match_key': 'k'}))
        self.assertNotIn('conflicts', d['stats'])

    def test_the_stopped_path_is_where_the_document_that_ships_is_stored(self):
        # the branch, named by the measurement; a fix anywhere else is a fix that never runs
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts',
                               'build_match_details_feed.py'), encoding='utf-8') as fh:
            src = fh.read()
        i = src.find('record_conflict_beside_the_value(_kept)')
        j = src.find('docs[mk] = _kept')
        self.assertGreater(i, 0)
        self.assertGreater(j, i)
        self.assertIn('a_conflict_recorded_after_the_document_was_built(\n                mk, _kept', src)


if __name__ == '__main__':
    unittest.main()
