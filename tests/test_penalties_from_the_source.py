"""The penalties stat reaches the row, and a zero the source printed stays a zero.

Owner 2026-12-11 (parent): the Egyptian league's twenty rows published `penalties: null` while the source carried
the stat on every one of them. The goals table answers with two stats per row - typeId 1 (goals) and typeId 10
(penalties scored) - and `rows_of` read only the first, so every competition that reached the file through
`league_scorers_ar.json` published a null where the source had a number. Measured on the live response for
c365:552 at 01:16Z: 20 of 20 goals rows carry typeId 10, and صلاح محسن is 5 goals / 4 penalties.

The fixture in tests/fixtures/penalties_552_goals_table.json is that table as 365 answered it, kept so this test
is pinned to the source and not to a rebuild.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_league_scorers_ar as L  # noqa: E402
import build_competition_tables as B  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures',
                       'penalties_552_goals_table.json')


def fixture_table():
    with open(FIXTURE, encoding='utf-8') as fh:
        return json.load(fh)


class TheGoalsTableCarriesTwoStats(unittest.TestCase):
    def test_the_penalties_stat_is_read_from_the_goals_table(self):
        doc = fixture_table()
        rows = L.rows_of(doc, {}, prefer=1, penalties=True)
        by_name = {r['player_ar']: r for r in rows}
        self.assertIn('صلاح محسن', by_name)
        self.assertEqual(by_name['صلاح محسن']['value'], 5)
        self.assertEqual(by_name['صلاح محسن']['penalties'], 4)

    def test_a_zero_the_source_printed_is_a_zero_and_not_a_null(self):
        doc = fixture_table()
        rows = L.rows_of(doc, {}, prefer=1, penalties=True)
        zeros = [r for r in rows if r.get('penalties') == 0]
        self.assertGreater(len(zeros), 0, 'the fixture carries rows the source printed as 0 penalties')
        self.assertTrue(all(r['penalties'] is not None for r in zeros))

    def test_a_row_with_no_penalties_stat_is_null_and_says_nothing_else(self):
        table = {'rows': [{'position': 0, 'entity': {'id': '1', 'name': 'لاعب'},
                           'stats': [{'typeId': 1, 'value': '3'}]}]}
        rows = L.rows_of(table, {}, prefer=1, penalties=True)
        self.assertEqual(rows[0]['value'], 3)
        self.assertIsNone(rows[0]['penalties'])

    def test_the_assists_table_is_not_asked_for_penalties(self):
        table = {'rows': [{'position': 0, 'entity': {'id': '2', 'name': 'صانع'},
                           'stats': [{'typeId': 2, 'value': '7'}, {'typeId': 44, 'value': '0.63'}]}]}
        rows = L.rows_of(table, {}, prefer=2)
        self.assertEqual(rows[0]['value'], 7)
        self.assertNotIn('penalties', rows[0])


class ThePublishedRowCarriesWhatThePipelineRead(unittest.TestCase):
    def test_the_scorers_row_keeps_the_penalties_it_was_handed(self):
        doc = fixture_table()
        parsed = L.rows_of(doc, {}, prefer=1, penalties=True)
        published = B.scorers_rows(parsed, '365scores')
        by_name = {r['player_ar']: r for r in published}
        self.assertEqual(by_name['صلاح محسن']['penalties'], 4)
        self.assertEqual(by_name['صلاح محسن']['value'], 5)
        self.assertEqual(sum(1 for r in published if r.get('penalties') is not None), len(published))


if __name__ == '__main__':
    unittest.main()
