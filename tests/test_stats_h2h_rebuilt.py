#!/usr/bin/env python3
"""The head-to-head block is built from the source, and a meeting it no longer holds is kept and marked.

The block used to be copied from the previous published file (`if old.get('h2h'): entry['h2h'] = old['h2h']`),
so a meeting the source added or repaired after the first cycle never reached the screen. Measured on
2026-12-10: 174 of the centre's 699 rows carried meetings, while match_h2h.json held them for far more, and
the published block held 1,108 rows of which the source reproduced 893.

The rebuild cannot delete a row a viewer can see: 209 of those rows were older meetings the source no longer
lists, so they stay on the row with `carried: true` and the file they came from.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_stats as S  # noqa: E402


def write_source(doc):
    d = tempfile.mkdtemp()
    p = os.path.join(d, 'match_h2h.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)
    return p


def fixture(key, rows):
    return {'match_key': key, 'matches': rows}


def meeting(utc, home, away, score=(1, 0), league='الدوري المصري'):
    return {'utc': utc, 'home_ar': home, 'away_ar': away, 'score_home': score[0],
            'score_away': score[1], 'league_ar': league}


class BuildFromTheSource(unittest.TestCase):
    def test_a_meeting_in_the_source_reaches_the_row(self):
        p = write_source({'fixtures': [fixture('k1', [meeting('2026-01-01T00:00:00.000Z', 'الأهلي', 'إنبي')])]})
        built = S.build_h2h_meetings(p)
        self.assertEqual(len(built['k1']), 1)
        self.assertEqual(built['k1'][0]['home'], 'الأهلي')
        self.assertEqual(built['k1'][0]['away'], 'إنبي')

    def test_the_row_carries_only_the_fields_the_screen_reads(self):
        p = write_source({'fixtures': [fixture('k1', [meeting('2026-01-01T00:00:00.000Z', 'أ', 'ب', (3, 2))])]})
        row = S.build_h2h_meetings(p)['k1'][0]
        self.assertEqual(sorted(row), ['away', 'awayGoals', 'competition', 'dateUtc', 'home', 'homeGoals'])
        self.assertEqual((row['homeGoals'], row['awayGoals']), (3, 2))

    def test_a_meeting_that_names_one_side_is_not_printed(self):
        p = write_source({'fixtures': [fixture('k1', [meeting('2026-01-01T00:00:00.000Z', 'أ', None)])]})
        self.assertNotIn('k1', S.build_h2h_meetings(p))

    def test_a_key_with_no_printable_meeting_is_absent_not_empty(self):
        p = write_source({'fixtures': [fixture('k1', [])]})
        self.assertEqual(S.build_h2h_meetings(p), {})

    def test_a_missing_source_returns_nothing_and_does_not_raise(self):
        self.assertEqual(S.build_h2h_meetings('/nonexistent/match_h2h.json'), {})


class TheRebuildKeepsWhatTheSourceDropped(unittest.TestCase):
    def test_a_meeting_the_source_no_longer_holds_stays_and_says_where_it_came_from(self):
        built = [{'dateUtc': '2026-01-01T00:00:00.000Z', 'home': 'أ', 'away': 'ب'}]
        previous = [{'dateUtc': '2020-04-04T12:30:00.000Z', 'home': 'أ', 'away': 'ب'}]
        rows, carried = S.merge_h2h(built, previous, 'match_stats.json@2026-12-10T00:00:00Z')
        self.assertEqual(len(rows), 2)
        self.assertEqual(carried, 1)
        kept = [r for r in rows if r.get('carried')]
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]['carried_from'], 'match_stats.json@2026-12-10T00:00:00Z')

    def test_a_meeting_the_source_holds_is_not_duplicated(self):
        built = [{'dateUtc': '2026-01-01T00:00:00.000Z', 'home': 'أ', 'away': 'ب'}]
        previous = [dict(built[0])]
        rows, carried = S.merge_h2h(built, previous, 'match_stats.json@x')
        self.assertEqual(len(rows), 1)
        self.assertEqual(carried, 0)
        self.assertFalse(rows[0].get('carried'))

    def test_nothing_from_either_side_is_no_block(self):
        rows, carried = S.merge_h2h([], None, 'match_stats.json@x')
        self.assertEqual((rows, carried), ([], 0))

    def test_the_same_match_reversed_is_not_the_same_meeting(self):
        built = [{'dateUtc': '2026-01-01T00:00:00.000Z', 'home': 'أ', 'away': 'ب'}]
        previous = [{'dateUtc': '2026-01-01T00:00:00.000Z', 'home': 'ب', 'away': 'أ'}]
        rows, carried = S.merge_h2h(built, previous, 'match_stats.json@x')
        self.assertEqual(len(rows), 2)
        self.assertEqual(carried, 1)


if __name__ == '__main__':
    unittest.main()
