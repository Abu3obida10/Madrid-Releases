#!/usr/bin/env python3
"""A table read from the source is published even when the league_id link is missing.

Owner 2026-12-09 (parent): البطولة المغربية الاحترافية إنوي (c365:557) and الرابطة الجزائرية المحترفة لكرة القدم
(c365:560) each carry 16 rows fetched from their own standings response, and both were published as "no table for
this competition in match_table.json" because the link layer could not join them to a league_id. The league_id is a
link to another file, not a condition of truth: withholding the table left two screens empty over data that was read
and correct.

The rows are the response to that competition's own GET - one GET per competition id, checked against the expected
name before anything is published - so this is not a table carried over from a neighbour. match_table.json keeps
every competition that has a league_id, and the candidate branch is tried first, so a link that appears later wins
on its own.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_competition_tables as B  # noqa: E402


def tables(rows=2):
    return [{'rows': [{'name_ar': 'فريق %d' % i, 'source_competitor_id': str(i), 'points': i}
                      for i in range(rows)], 'row_count': rows}]


def candidate(lid='71', rows=2):
    return {'league_id': lid,
            'rows': [{'name_ar': 'فريق %d' % i, 'ys_team_id': str(100 + i), 'points': i} for i in range(rows)]}


class ATableWithoutALink(unittest.TestCase):
    def test_source_rows_are_published_with_the_link_recorded_as_unresolved(self):
        out = B.compare_published('البطولة المغربية الاحترافية إنوي', tables(16), {}, {},
                                  {'البطولة المغربية الاحترافية إنوي': {'league_id': None}}, status='league')
        self.assertTrue(out['published'])
        self.assertEqual(out['published_rows'], 16)
        self.assertEqual(out['published_from'], 'source_response')
        self.assertEqual(out['link'], 'unresolved')
        self.assertEqual(out['link_reason'], 'no verified league_id in match_table.json')

    def test_a_competition_with_no_rows_still_publishes_nothing(self):
        out = B.compare_published('x', [], {}, {}, {'x': {'league_id': None}}, status='league')
        self.assertFalse(out['published'])
        self.assertNotIn('published_from', out)

    def test_a_linked_table_comes_from_match_table_and_says_so(self):
        out = B.compare_published('x', tables(), {}, {'71': candidate()}, {'x': {'league_id': '71'}}, status='league')
        self.assertTrue(out['published'])
        self.assertEqual(out['published_from'], 'match_table.json')
        self.assertEqual(out['link'], 'resolved')

    def test_a_cup_or_a_qualifier_publishes_no_single_table(self):
        out = B.compare_published('كأس العالم', tables(48), {}, {}, {'كأس العالم': {'league_id': None}}, status='groups')
        self.assertFalse(out['published'])
        self.assertIn('groups', out['note'])

    def test_a_link_that_appears_later_takes_the_row_over(self):
        lmap = {'x': {'league_id': None}}
        first = B.compare_published('x', tables(), {}, {}, lmap, status='league')
        self.assertEqual(first['published_from'], 'source_response')
        later = B.compare_published('x', tables(), {}, {'71': candidate()}, {'x': {'league_id': '71'}}, status='league')
        self.assertEqual(later['published_from'], 'match_table.json')
        self.assertEqual(later['link'], 'resolved')
        self.assertNotIn('link_reason', later)


if __name__ == '__main__':
    unittest.main()
