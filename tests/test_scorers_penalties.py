#!/usr/bin/env python3
"""Penalty goals come out of the row the source already sent.

16:48 Cairo (parent): the published `competition_scorers.json` carried `penalties: null` on all 20 rows of the
Egyptian league while the 365 goals table sends two stats per row - typeId 1 (goals) and typeId 10 (penalties
scored) - and this build read one of them and wrote None for the other. Measured live on 2026-12-10: صلاح محسن
5 goals / 4 penalties, which the FotMob list agrees with. Null stays only for a row where the source sent no such
stat: a missing stat is not a zero.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_competition_tables', os.path.join(ROOT, 'scripts',
                                                                                       'build_competition_tables.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

COMPS = {10: 'مودرن سبورت', 20: 'المصري'}


def goals_table():
    """The shape the source returns for «الأهداف»: goals in typeId 1, penalties scored in typeId 10."""
    return [{'id': 1, 'name': 'الأهداف', 'rows': [
        {'entity': {'id': 122017, 'name': 'محمود ممدوح', 'shortName': 'Mahmoud Mamdouh', 'competitorId': 10,
                    'imageVersion': 3},
         'stats': [{'typeId': 1, 'value': '8'}, {'typeId': 10, 'value': '0'}]},
        {'entity': {'id': 51530, 'name': 'صلاح محسن', 'shortName': 'Salah Mohsen', 'competitorId': 20,
                    'imageVersion': 5},
         'stats': [{'typeId': 1, 'value': '5'}, {'typeId': 10, 'value': '4'}]},
    ]}]


def assists_table():
    """«صناعة»: the value lives in typeId 2 and there is no penalty stat on the row at all."""
    return [{'id': 3, 'name': 'صناعة', 'rows': [
        {'entity': {'id': 177824, 'name': 'خالد أحمد', 'shortName': 'Khaled Ahmed', 'competitorId': 20,
                    'imageVersion': 1},
         'stats': [{'typeId': 2, 'value': '3'}]},
    ]}]


def a_goal_row_with_no_penalty_stat():
    return [{'id': 1, 'name': 'الأهداف', 'rows': [
        {'entity': {'id': 999, 'name': 'لاعب بلا جزاء', 'shortName': 'No Penalty', 'competitorId': 10,
                    'imageVersion': 1},
         'stats': [{'typeId': 1, 'value': '2'}]},
    ]}]


class PenaltyGoalsComeOutOfTheSameRow(unittest.TestCase):
    def test_a_penalty_stat_on_the_goals_row_is_read(self):
        rows = B.direct_rows(goals_table(), ['الأهداف'], COMPS, 1)
        self.assertEqual([r['penalties'] for r in rows], [0, 4], 'penalties were not read from typeId 10')

    def test_the_goals_number_is_unchanged_by_reading_the_second_stat(self):
        rows = B.direct_rows(goals_table(), ['الأهداف'], COMPS, 1)
        self.assertEqual([r['value'] for r in rows], [8, 5])

    def test_a_row_with_no_penalty_stat_stays_null_and_is_not_zero(self):
        rows = B.direct_rows(a_goal_row_with_no_penalty_stat(), ['الأهداف'], COMPS, 1)
        self.assertIsNone(rows[0]['penalties'], 'a missing stat was turned into a zero')

    def test_an_assists_table_reads_no_penalty(self):
        rows = B.direct_rows(assists_table(), ['صناعة'], COMPS, 2)
        self.assertEqual(rows[0]['value'], 3)
        self.assertIsNone(rows[0]['penalties'])

    def test_the_row_count_is_what_the_table_had(self):
        self.assertEqual(len(B.direct_rows(goals_table(), ['الأهداف'], COMPS, 1)), 2)
        self.assertEqual(len(B.direct_rows(assists_table(), ['صناعة'], COMPS, 2)), 1)

    def test_the_number_reaches_the_row_the_file_writes(self):
        rows = B.scorers_rows(B.direct_rows(goals_table(), ['الأهداف'], COMPS, 1), '365scores')
        self.assertEqual([r['penalties'] for r in rows], [0, 4],
                         'direct_rows read the stat and scorers_rows dropped it again')

    def test_the_published_row_shape_is_unchanged(self):
        rows = B.scorers_rows(B.direct_rows(goals_table(), ['الأهداف'], COMPS, 1), '365scores')
        self.assertEqual(set(rows[0]),
                         {'rank', 'player_ar', 'player_en', 'team_ar', 'value', 'penalties', 'matches',
                          'photo', 'source', 'status',
                          # 2026-12-12: the identity the photo path already held, now written as a field
                          'player_id', 'player_id_source'})


if __name__ == '__main__':
    unittest.main()
