#!/usr/bin/env python3
"""The scorers table's rows for the two sides of a fixture, and the reason it cannot be said.

The screen drew the league's twenty scorers above a match most of those men do not play in. These pin the rows
grouped per side with rank and goals, the side that has no row saying so, the ambiguous name withholding the
block instead of guessing a badge, the competition with no table, and the source every value names.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def srow(rank, player, team, goals, read='2026-12-10T11:43:38Z'):
    return {'rank': rank, 'player_ar': player, 'team_ar': team, 'value': goals, 'read_at': read}


SCORERS = {'updated_at': '2026-12-10T11:43:38Z',
           'competitions': {'دوري روشن السعودي': {'scorers': [
               srow(1, 'إيغان توني', 'الأهلي السعودي', 12),
               srow(2, 'كريستيانو رونالدو', 'النصر', 11),
               srow(9, 'سالم الدوسري', 'الهلال', 6)]}}}


def fixture(**over):
    rec = {'match_key': '2026-12-11|17:30|ys:8577|ys:2530',
           'competition_ar': 'دوري روشن السعودي',
           'home_ar': 'الاتحاد السعودي', 'away_ar': 'الأهلي السعودي'}
    rec.update(over)
    return rec


class ScorersSides(unittest.TestCase):
    def test_a_side_with_a_row_is_named_with_the_rank_and_the_goals(self):
        block, why = feed.scorers_sides(fixture(), SCORERS)
        self.assertIsNone(why)
        away = block['sides']['away']['players']
        self.assertEqual(len(away), 1)
        self.assertEqual(away[0]['player_ar'], 'إيغان توني')
        self.assertEqual(away[0]['rank'], 1)
        self.assertEqual(away[0]['goals'], 12)

    def test_a_side_with_no_row_says_so_rather_than_vanishing(self):
        block, _ = feed.scorers_sides(fixture(), SCORERS)
        self.assertEqual(block['sides']['home']['players'], [])
        self.assertEqual(block['sides']['home']['team_ar'], 'الاتحاد السعودي')

    def test_the_table_size_is_published_so_a_partial_list_is_not_read_as_the_whole_one(self):
        block, _ = feed.scorers_sides(fixture(), SCORERS)
        self.assertEqual(block['table_size'], 3)
        self.assertEqual([r['rank'] for r in block['table']], [1, 2, 9])

    def test_an_ambiguous_name_withholds_the_block_instead_of_guessing_a_badge(self):
        ambiguous = {'updated_at': 'x', 'competitions': {'دوري روشن السعودي': {'scorers': [
            srow(1, 'لاعب', 'الأهلي', 9), srow(2, 'لاعب تاني', 'الأهلي السعودي', 8)]}}}
        block, why = feed.scorers_sides(fixture(away_ar='الأهلي'), ambiguous)
        self.assertIsNone(block)
        self.assertEqual(why, 'team_name_is_ambiguous')

    def test_neither_side_in_the_table_publishes_nothing(self):
        block, why = feed.scorers_sides(fixture(home_ar='فريق أ', away_ar='فريق ب'), SCORERS)
        self.assertIsNone(block)
        self.assertEqual(why, 'neither_side_has_a_row_in_the_top_scorers')

    def test_a_competition_with_no_table_publishes_nothing_and_says_so(self):
        block, why = feed.scorers_sides(fixture(competition_ar='دوري مش موجود'), SCORERS)
        self.assertIsNone(block)
        self.assertEqual(why, 'no_scorers_table_for_competition')

    def test_detail_source_names_the_file_and_the_read_time_of_the_rows(self):
        block, _ = feed.scorers_sides(fixture(), SCORERS)
        self.assertEqual(block['detail_source']['file'], 'competition_scorers.json')
        self.assertEqual(block['detail_source']['file_updated_at'], '2026-12-10T11:43:38Z')
        self.assertEqual(block['detail_source']['value_read_at_utc'], '2026-12-10T11:43:38Z')

    def test_two_read_times_do_not_borrow_one(self):
        mixed = {'updated_at': 'x', 'competitions': {'دوري روشن السعودي': {'scorers': [
            srow(1, 'أ', 'الأهلي السعودي', 12, read='2026-12-10T11:00:00Z'),
            srow(2, 'ب', 'النصر', 11, read='2026-12-09T20:00:00Z')]}}}
        block, _ = feed.scorers_sides(fixture(), mixed)
        self.assertIsNone(block['detail_source']['value_read_at_utc'])


if __name__ == '__main__':
    unittest.main()
