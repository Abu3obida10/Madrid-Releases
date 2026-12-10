#!/usr/bin/env python3
"""One club the source spells with a word the fold must not remove, scoped to the competition it was read in.

«منتخب السويس بتروجيت» is the Egyptian table's spelling of السويس بتروجيت, and «منتخب» elsewhere means a national
side. These pin the pair as a written name rather than a fold, the scope that keeps it out of every other
competition, the two national names that must stay apart, and the two Saudi clubs that must stay two rows.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def table(*rows):
    return [{'kind': 'league', 'rows': list(rows)}]


def row(rank, name, cid):
    return {'rank': rank, 'name_ar': name, 'source_competitor_id': cid, 'points': 10, 'played': 9,
            'read_at': '2026-12-10T08:20:13Z'}


EGYPT = {'updated_at': 'x', 'competitions': {'دوري ORA': {
    'status': 'league', 'display_ar': 'الدوري المصري', 'keys': ['دوري ORA', 'الدوري المصري'],
    'tables': table(row(1, 'بيراميدز', '9001'), row(2, 'الأهلي', '9002'),
                    row(11, 'منتخب السويس بتروجيت', '9003'))}}}


def fixture(**over):
    rec = {'match_key': '2026-12-10|15:00|ys:103017|ys:517894',
           'competition_ar': 'الدوري المصري',
           'home_ar': 'السويس بتروجيت', 'away_ar': 'بيراميدز'}
    rec.update(over)
    return rec


class ScopedClubAlias(unittest.TestCase):
    def test_the_pair_is_a_written_name_in_its_own_competition(self):
        block, why = feed.standings_sides(fixture(), EGYPT, {})
        self.assertIsNone(why)
        self.assertEqual(block['sides']['home']['rank'], 11)
        self.assertEqual(block['sides']['home']['matched_by'], 'name_scoped_alias')
        self.assertEqual(block['sides']['home']['matched_names'],
                         {'fixture': 'السويس بتروجيت', 'table': 'منتخب السويس بتروجيت'})

    def test_the_pair_does_not_reach_another_competition(self):
        other = {'updated_at': 'x', 'competitions': {'دوري آخر': {
            'status': 'league', 'display_ar': 'دوري آخر',
            'tables': table(row(1, 'منتخب السويس بتروجيت', '9003'), row(2, 'بيراميدز', '9001'))}}}
        block, why = feed.standings_sides(fixture(competition_ar='دوري آخر'), other, {})
        self.assertIsNone(block)
        self.assertEqual(why, 'team_not_in_the_table')

    def test_the_alias_is_not_a_fold_so_a_national_side_is_not_a_club(self):
        self.assertIsNone(feed.scoped_club_alias('منتخب مصر', 'الدوري المصري'))
        self.assertIsNone(feed.scoped_club_alias('منتخب مصر', 'كأس الأمم الأفريقية'))

    def test_the_saudi_clubs_the_pair_was_checked_against_stay_two_rows(self):
        saudi = {'updated_at': 'x', 'competitions': {'دوري روشن السعودي': {
            'status': 'league', 'display_ar': 'الدوري روشن السعودي',
            'tables': table(row(10, 'الخليج', '8001'), row(15, 'الفيصلي', '8002'),
                            row(4, 'الأهلي', '8003'))}}}
        block, why = feed.standings_sides(fixture(competition_ar='دوري روشن السعودي',
                                                 home_ar='الفيصلي السعودي',
                                                 away_ar='الخليج السعودي'), saudi, {})
        self.assertIsNone(why)
        self.assertEqual(block['sides']['home']['rank'], 15)
        self.assertEqual(block['sides']['home']['matched_names']['table'], 'الفيصلي')
        self.assertEqual(block['sides']['away']['rank'], 10)
        self.assertEqual(block['sides']['away']['matched_names']['table'], 'الخليج')
        self.assertEqual(block['sides']['home']['matched_by'], 'name_within_competition')

    def test_the_alias_reaches_the_scorers_table_by_the_same_scope(self):
        scorers = {'updated_at': 'x', 'competitions': {'دوري ORA': {
            'display_ar': 'الدوري المصري', 'keys': ['دوري ORA', 'الدوري المصري'],
            'scorers': [{'rank': 3, 'player_ar': 'لاعب', 'team_ar': 'منتخب السويس بتروجيت',
                         'value': 5, 'read_at': 'x'}]}}}
        block, why = feed.scorers_sides(fixture(), scorers)
        self.assertIsNone(why)
        self.assertEqual(len(block['sides']['home']['players']), 1)
        self.assertEqual(block['sides']['home']['players'][0]['goals'], 5)


if __name__ == '__main__':
    unittest.main()
