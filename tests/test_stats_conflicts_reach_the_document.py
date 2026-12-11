#!/usr/bin/env python3
"""A conflict the stats file recorded is a conflict the document carries.

The details builder shaped the stats block out of `stats` alone, so `stats_conflicts` stopped at match_stats.json and
never reached the document the screen reads: the tab drew an empty field and the file looked clean. Measured on the
served pair 2026-12-11: 10 conflicted fields on 9 rows in match_stats.json, 0 of 1,454 documents carrying the key.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as F  # noqa: E402


def row(key, home, away, status='verified'):
    return {'key': key, 'label_ar': 'تسمية', 'home': home, 'away': away, 'status': status,
            'sources': [{'source': 'ysscores match page', 'url': 'https://example/1',
                         'read_at_utc': '2026-12-11T10:00:00Z', 'home': home, 'away': away}]}


class AConflictReachesTheDocument(unittest.TestCase):
    def test_the_block_carries_the_conflict_with_both_readings(self):
        st = {'updated_at': '2026-12-11T10:46:10Z', 'stats': [row('possession', 55, 45)],
              'stats_conflicts': [dict(row('shots', 26, 6, 'conflict'), rule='the two readings disagree')]}
        b = F.stats_block(st)
        self.assertEqual([r['key'] for r in b['rows']], ['possession'])
        self.assertEqual([c['key'] for c in b['conflicts']], ['shots'])
        self.assertEqual((b['conflicts'][0]['home'], b['conflicts'][0]['away']), (26, 6))
        self.assertEqual(b['conflicts'][0]['rule'], 'the two readings disagree')
        self.assertIsNone(b['conflicts'][0]['served'])
        self.assertTrue(b['conflicts'][0]['why_served_nothing'])

    def test_a_block_with_no_conflict_carries_no_conflict_key(self):
        b = F.stats_block({'updated_at': 'x', 'stats': [row('possession', 55, 45)]})
        self.assertNotIn('conflicts', b)
        self.assertNotIn('unverified', b)

    def test_the_conflict_keeps_the_page_each_reading_came_from(self):
        st = {'updated_at': 'x', 'stats': [row('possession', 55, 45)],
              'stats_conflicts': [dict(row('shots', 26, 6, 'conflict'), rule='r')]}
        c = F.stats_block(st)['conflicts'][0]
        self.assertEqual(c['sources'][0]['url'], 'https://example/1')
        self.assertEqual(c['sources'][0]['read_at_utc'], '2026-12-11T10:00:00Z')

    def test_an_unverified_field_is_carried_too(self):
        st = {'updated_at': 'x', 'stats': [row('possession', 55, 45)],
              'stats_unverified': [row('xg', 1.2, 0.8, 'single-source')]}
        b = F.stats_block(st)
        self.assertEqual([u['key'] for u in b['unverified']], ['xg'])


if __name__ == '__main__':
    unittest.main()
