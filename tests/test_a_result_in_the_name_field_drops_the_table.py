#!/usr/bin/env python3
"""A table whose team-name field holds a match result is not published.

2026-12-19 (parent 05:31): تصفيات أمم أوروبا carries eight rows named `W SPA/FRA`, `L NET/POR` - results, not clubs.
Measured on the served file at 03:11:18Z: that one competition, eight rows, and no other competition matched the
pattern. The decision: the table leaves the published file until the source is fixed, because a table missing eight
rows claims to be a table, and "not available" is the honest state. The reason is written into `dropped`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_competition_standings_dedup as D


class AResultInTheNameFieldDropsTheTable(unittest.TestCase):
    def test_a_result_row_is_found(self):
        entry = {'tables': [{'rows': [{'name_ar': 'الأهلي'}, {'name_ar': 'W SPA/FRA'}]}]}
        self.assertEqual(D.carries_a_result_string(entry), 'W SPA/FRA')

    def test_a_club_table_is_left_alone(self):
        entry = {'tables': [{'rows': [{'name_ar': 'الأهلي'}, {'name_ar': 'الزمالك'}]}]}
        self.assertIsNone(D.carries_a_result_string(entry))

    def test_a_grouped_table_is_checked_in_every_table(self):
        entry = {'tables': [{'rows': [{'name_ar': 'الأهلي'}]},
                            {'rows': [{'name_ar': 'L NET/POR'}]}]}
        self.assertEqual(D.carries_a_result_string(entry), 'L NET/POR')


if __name__ == '__main__':
    unittest.main()
