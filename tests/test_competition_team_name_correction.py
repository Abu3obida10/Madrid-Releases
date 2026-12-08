import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_competition_tables as B  # noqa: E402
import name_corrections as NC  # noqa: E402


def row(team):
    return {'rank': 1, 'player_ar': 'لاعب', 'player_en': None, 'team_ar': team, 'value': 1,
            'penalties': None, 'matches': None, 'photo': None}


def a_table_row(field):
    """(from, to) of the first row in data/name_corrections.json filed under this field."""
    for (f, _key), c in sorted(NC.load().items()):
        if f == field:
            return c['from'], c['to']
    return None, None


class TeamNameCorrection(unittest.TestCase):
    def test_a_team_the_table_names_is_renamed_before_the_row_is_built(self):
        old, new = a_table_row('home_ar')
        self.assertTrue(old)
        rows = B.scorers_rows([row(old)], 'carrier')
        self.assertEqual(rows[0]['team_ar'], new)
        self.assertEqual(rows[0]['team_ar_renamed_from'], old)
        self.assertTrue(rows[0]['name_correction_notes'])

    def test_a_team_the_table_does_not_name_keeps_its_spelling_exactly(self):
        before = row('ريال مدريد')
        rows = B.scorers_rows([dict(before)], 'carrier')
        self.assertEqual(rows[0]['team_ar'], 'ريال مدريد')
        self.assertNotIn('team_ar_renamed_from', rows[0])
        self.assertNotIn('name_correction_notes', rows[0])

    def test_an_away_ar_row_of_the_table_applies_to_a_team_as_well(self):
        old, new = a_table_row('away_ar')
        self.assertTrue(old, 'the table carries away_ar rows')
        rows = B.scorers_rows([row(old)], 'carrier')
        self.assertEqual(rows[0]['team_ar'], new)

    def test_a_stadium_or_competition_row_never_rewrites_a_team(self):
        # only home_ar / away_ar rows are re-filed: a stadium or a competition that shares a club's spelling is not
        # a team name, and rewriting a scorer's team from it would be a correction in the wrong field
        table = B.team_name_table()
        self.assertEqual({f for f, _k in table}, {'team_ar'})
        expected = len({NC.norm(c['from']) for (f, _k), c in NC.load().items() if f in ('home_ar', 'away_ar')})
        self.assertEqual(len(table), expected)
        for field in ('stadium_ar', 'competition_ar'):
            old, _new = a_table_row(field)
            if not old:
                continue
            self.assertNotIn(('team_ar', NC.norm(old)), table)

    def test_the_direct_365_path_corrects_too(self):
        old, new = a_table_row('home_ar')
        tables = [{'name': 'الأهداف', 'rows': [
            {'entity': {'name': 'لاعب', 'shortName': 'لاعب', 'competitorId': 5},
             'stats': [{'typeId': 1, 'value': '3'}]}]}]
        out = B.direct_rows(tables, B.GOALS_TABLE, {5: old}, 1)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['team_ar'], new)
        self.assertEqual(out[0]['team_ar_renamed_from'], old)

    def test_a_name_already_at_its_corrected_value_is_not_touched(self):
        _old, new = a_table_row('home_ar')
        rows = B.scorers_rows([row(new)], 'carrier')
        self.assertEqual(rows[0]['team_ar'], new)
        self.assertNotIn('team_ar_renamed_from', rows[0])

    def test_correcting_twice_changes_nothing_the_second_time(self):
        old, new = a_table_row('home_ar')
        rows = B.scorers_rows([row(old)], 'carrier')
        again = B.correct_team_names(rows)
        self.assertEqual(again, 0)
        self.assertEqual(rows[0]['team_ar'], new)
        self.assertEqual(len(rows[0]['name_correction_notes']), 1)


if __name__ == '__main__':
    unittest.main()
