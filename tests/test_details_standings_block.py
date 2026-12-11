#!/usr/bin/env python3
"""Where each side of a fixture sits in its competition's table, and the reason it cannot be said.

The table is published whole because the screen shades the two rows, and the two rows are tied to the sides here
rather than left to the reader to find by eye. These pin the id tie, the name tie that only the shared club key
may make, the two ways a tie fails and the reason each one records, the row that publishes nothing because the
competition has no table, and the source every value names.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def table(*rows):
    return {'tables': [{'kind': 'league', 'rows': list(rows)}]}


def row(rank, name, cid, points=30, played=16, read='2026-12-10T08:20:13Z'):
    return {'rank': rank, 'name_ar': name, 'source_competitor_id': cid, 'points': points,
            'played': played, 'read_at': read}


STANDINGS = {'updated_at': '2026-12-10T08:20:12Z',
             'competitions': {'الدوري الإسباني': table(row(1, 'برشلونة', '132'),
                                                        row(2, 'ريال مدريد', '131'),
                                                        row(3, 'ملقا', '133'))}}


def fixture(**over):
    rec = {'match_key': '2026-12-10|18:00|ys:8633|ys:9864',
           'competition_ar': 'الدوري الإسباني',
           'home_ar': 'ريال مدريد', 'away_ar': 'ملقا',
           'home_team_id': 8633, 'away_team_id': 9864}
    rec.update(over)
    return rec


class RebuildTableFull(unittest.TestCase):
    """A carried row whose competition table we hold is rebuilt, not annotated.

    257 rows on the served index at 2026-12-11T07:16:18Z carried no table and no reason. 143 of them are rows
    nobody rebuilt: the competition is in the file and both clubs are in its rows. A reason written over one of
    those would be a note claiming absence over data that exists - the same lie as a `has` that says empty.
    """

    def _doc(self, carries=False, teams=True):
        doc = {'match_key': 'k', 'absent': {}}
        if teams:
            doc['teams'] = {'home': {'name_ar': 'ريال مدريد'}, 'away': {'name_ar': 'ملقا'}}
        if carries:
            doc['teams']['home']['table_full'] = {'position': 1}
        return doc

    def _row(self, **over):
        row = {'competition_ar': 'الدوري الإسباني', 'home_ar': 'ريال مدريد', 'away_ar': 'ملقا',
               'has': {}, 'absent': {}}
        row.update(over)
        return row

    def test_a_carried_row_whose_competition_we_hold_gets_the_table(self):
        rows, docs = {'k': self._row()}, {'k': self._doc()}
        filled, reasoned, skipped = feed.rebuild_table_full(rows, docs, STANDINGS, {}, {})
        self.assertEqual(['k'], filled)
        self.assertEqual(([], 0), (reasoned, skipped))
        self.assertTrue(rows['k']['has']['table_full'])
        self.assertEqual(3, docs['k']['teams']['away']['table_full']['position'])
        self.assertNotIn('table_full', rows['k']['absent'])

    def test_a_row_whose_document_already_carries_the_table_is_not_touched(self):
        rows, docs = {'k': self._row()}, {'k': self._doc(carries=True)}
        self.assertEqual(([], [], 0), feed.rebuild_table_full(rows, docs, STANDINGS, {}, {}))
        self.assertNotIn('table_full', rows['k']['absent'])

    def test_a_competition_with_no_table_gets_the_resolvers_reason(self):
        rows, docs = {'k': self._row(competition_ar='دوري آخر')}, {'k': self._doc()}
        filled, reasoned, _ = feed.rebuild_table_full(rows, docs, STANDINGS, {}, {})
        self.assertEqual(([], ['k']), (filled, reasoned))
        self.assertEqual('no_standings_for_competition', rows['k']['absent']['table_full'])

    def test_a_row_with_no_club_block_is_left_to_the_blocks_own_reason(self):
        rows, docs = {'k': self._row()}, {'k': self._doc(teams=False)}
        self.assertEqual(([], [], 1), feed.rebuild_table_full(rows, docs, STANDINGS, {}, {}))

    def test_the_map_inside_the_document_is_refused_loudly(self):
        """Handed the competitions map, the lookup used to answer "no table" for every row, quietly."""
        with self.assertRaises(ValueError):
            feed.competition_entry(STANDINGS['competitions'], 'الدوري الإسباني')
        self.assertIsNone(feed.competition_entry({}, 'الدوري الإسباني'))


class StandingsSides(unittest.TestCase):
    def test_a_competition_keyed_by_the_sources_own_name_is_found_by_the_name_it_carries(self):
        keyed = {'updated_at': 'x', 'competitions': {'دوري ORA': {
            'status': 'league', 'display_ar': 'الدوري المصري',
            'keys': ['دوري ORA', 'الدوري المصري'], 'aliases': ['الدوري المصري'],
            'tables': [{'kind': 'league', 'rows': [
                {'rank': 1, 'name_ar': 'بيراميدز', 'source_competitor_id': '9001', 'points': 27,
                 'played': 9, 'read_at': '2026-12-10T08:20:13Z'},
                {'rank': 2, 'name_ar': 'الأهلي المصري', 'source_competitor_id': '9002', 'points': 24,
                 'played': 9, 'read_at': '2026-12-10T08:20:13Z'}]}]}}}
        block, why = feed.standings_sides(fixture(competition_ar='الدوري المصري', home_ar='الأهلي المصري',
                                                 away_ar='بيراميدز'), keyed, {})
        self.assertIsNone(why)
        self.assertEqual(block['sides']['home']['rank'], 2)
        self.assertEqual(block['sides']['away']['rank'], 1)

    def test_a_near_name_is_not_a_match_and_another_leagues_table_is_not_used(self):
        other = {'updated_at': 'x', 'competitions': {'دوري ORA': {
            'status': 'league', 'display_ar': 'الدوري المصري', 'keys': ['دوري ORA'],
            'tables': [{'kind': 'league', 'rows': [
                {'rank': 1, 'name_ar': 'الأهلي المصري', 'source_competitor_id': '9002', 'points': 24,
                 'played': 9, 'read_at': '2026-12-10T08:20:13Z'}]}]}}}
        block, why = feed.standings_sides(fixture(competition_ar='الدوري المصري الممتاز'), other, {})
        self.assertIsNone(block)
        self.assertEqual(why, 'no_standings_table_for_competition')

    def test_the_two_rows_are_tied_by_the_sources_own_competitor_id(self):
        block, why = feed.standings_sides(fixture(), STANDINGS, {'131': '8633', '133': '9864'})
        self.assertIsNone(why)
        self.assertEqual(block['sides']['home']['rank'], 2)
        self.assertEqual(block['sides']['away']['rank'], 3)
        self.assertEqual(block['sides']['home']['matched_by'], 'id')
        self.assertEqual(block['sides']['away']['matched_by'], 'id')

    def test_the_whole_table_is_published_so_the_screen_can_shade_two_rows(self):
        block, _ = feed.standings_sides(fixture(), STANDINGS, {'131': '8633', '133': '9864'})
        self.assertEqual([r['rank'] for r in block['table']], [1, 2, 3])
        self.assertEqual(block['table'][0]['team_ar'], 'برشلونة')

    def test_a_name_the_shared_key_calls_the_same_club_ties_the_row_and_says_so(self):
        block, why = feed.standings_sides(fixture(), STANDINGS, {})
        self.assertIsNone(why)
        self.assertEqual(block['sides']['home']['matched_by'], 'name')
        self.assertEqual(block['sides']['home']['matched_names'],
                         {'fixture': 'ريال مدريد', 'table': 'ريال مدريد'})

    def test_the_id_wins_over_a_name_that_would_tie_another_row(self):
        block, _ = feed.standings_sides(fixture(), STANDINGS, {'131': '8633', '132': '9864'})
        self.assertEqual(block['sides']['away']['matched_by'], 'id')
        self.assertEqual(block['sides']['away']['team_ar'], 'برشلونة')

    def test_a_name_no_row_carries_publishes_nothing_and_says_which_failure_it_was(self):
        block, why = feed.standings_sides(fixture(away_ar='فريق مش موجود'), STANDINGS, {})
        self.assertIsNone(block)
        self.assertEqual(why, 'team_not_in_the_table')

    def test_two_rows_claiming_one_name_publish_nothing_instead_of_a_guess(self):
        twice = {'updated_at': 'x', 'competitions': {'الدوري الإسباني': table(
            row(1, 'ريال مدريد', '131'), row(2, 'ريال مدريد ب', '999'), row(2, 'ريال مدريد', '132'))}}
        block, why = feed.standings_sides(fixture(), twice, {})
        self.assertIsNone(block)
        self.assertEqual(why, 'name_matches_more_than_one_row')

    def test_a_competition_missing_from_the_file_is_a_gap_and_says_so(self):
        block, why = feed.standings_sides(fixture(competition_ar='دوري مش موجود'), STANDINGS, {})
        self.assertIsNone(block)
        self.assertEqual(why, 'no_standings_table_for_competition')

    def test_a_cup_the_source_does_not_tabulate_is_not_applicable_not_a_gap(self):
        cups = {'updated_at': 'x', 'competitions': {'كأس ألمانيا': {
            'status': 'no_table_in_source', 'tables': []}}}
        block, why = feed.standings_sides(fixture(competition_ar='كأس ألمانيا'), cups, {})
        self.assertIsNone(block)
        self.assertEqual(why, 'not_applicable:no_table_in_source')

    def test_a_page_that_could_not_be_reached_is_its_own_reason(self):
        down = {'updated_at': 'x', 'competitions': {'الدوري المصري': {
            'status': 'unreachable', 'tables': []}}}
        block, why = feed.standings_sides(fixture(competition_ar='الدوري المصري'), down, {})
        self.assertIsNone(block)
        self.assertEqual(why, 'source_unreachable')

    def test_a_league_the_source_states_and_does_not_tabulate_stays_a_gap(self):
        empty = {'updated_at': 'x', 'competitions': {'الدوري المصري': {
            'status': 'league', 'tables': []}}}
        block, why = feed.standings_sides(fixture(competition_ar='الدوري المصري'), empty, {})
        self.assertIsNone(block)
        self.assertEqual(why, 'no_standings_table_for_competition')

    def test_detail_source_names_the_file_its_build_time_and_the_value_read_time(self):
        block, _ = feed.standings_sides(fixture(), STANDINGS, {'131': '8633', '133': '9864'})
        self.assertEqual(block['detail_source']['file'], 'competition_standings.json')
        self.assertEqual(block['detail_source']['file_updated_at'], '2026-12-10T08:20:12Z')
        self.assertEqual(block['detail_source']['value_read_at_utc'], '2026-12-10T08:20:13Z')

    def test_two_read_times_do_not_borrow_one_and_the_value_says_unknown(self):
        mixed = {'updated_at': 'x', 'competitions': {'الدوري الإسباني': table(
            row(2, 'ريال مدريد', '131', read='2026-12-10T08:20:13Z'),
            row(3, 'ملقا', '133', read='2026-12-09T21:00:00Z'))}}
        block, _ = feed.standings_sides(fixture(), mixed, {'131': '8633', '133': '9864'})
        self.assertIsNone(block['detail_source']['value_read_at_utc'])
        self.assertEqual(block['sides']['away']['read_at_utc'], '2026-12-09T21:00:00Z')

    def test_a_name_another_competitions_table_also_carries_is_marked_for_review(self):
        two = {'updated_at': 'x', 'competitions': {
            'الدوري الإسباني': table(row(2, 'ريال مدريد', '131'), row(3, 'ملقا', '133')),
            'كأس ملك إسبانيا': table(row(1, 'ريال مدريد', '131'))}}
        names = {feed.club_name_key.key('ريال مدريد'): {'الدوري الإسباني', 'كأس ملك إسبانيا'}}
        block, _ = feed.standings_sides(fixture(), two, {}, name_competitions=names)
        self.assertTrue(block['sides']['home']['cross_competition'])
        self.assertFalse(block['sides']['away']['cross_competition'])


if __name__ == '__main__':
    unittest.main()
