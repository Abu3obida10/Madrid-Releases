#!/usr/bin/env python3
"""The XI, the full table, the rating, the scorer and the Arabic opponent reach the document, with their source.

The screen opens one document per match, so a value that already lives in match_stats.json or
expected_lineups.json has to travel into it or it never reaches the screen. These pin what travels, that every
carried block names the file and the page it came from, that a carried number is marked as stated rather than
computed, and that a field the source does not state leaves no key and a written reason instead of a zero.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

KEY = '2026-12-10|18:00|ys:101752|ys:101745'
REC = {'match_key': KEY, 'home_team_id': 101752, 'away_team_id': 101745}


def lineup_entry(home_rows=3, away_rows=3):
    def side(name, n, status='both'):
        return {'team_name_ar': name, 'formation': '4-3-3', 'status': status,
                'status_label_ar': 'متوقع', 'source': 'fotmob', 'source_url': 'https://example.invalid/%s' % name,
                'first_seen_utc': '2026-12-10T11:50:23Z',
                'starters': [{'name_ar': '%s %d' % (name, i), 'name_latin': 'P%d' % i,
                              'shirt_number': i, 'position': 'GK' if i == 1 else 'MF',
                              'position_ar': 'حارس' if i == 1 else 'وسط', 'photo': None}
                             for i in range(1, n + 1)]}
    return {'match_key': KEY, 'home': side('غزل المحلة', home_rows), 'away': side('الأهلي', away_rows)}


def stats_row(**over):
    row = {
        'match_key': KEY,
        'teamInfo': {
            'home': {'read_at_utc': '2026-12-10T09:36:39Z',
                     'table': {'competition': 'الدوري المصري', 'position': 14, 'points': 9, 'played': 9,
                               'wins': 2, 'draws': 3, 'losses': 4, 'goal_difference': -5,
                               'goals_for': 8, 'goals_against': 13, 'source': 'FotMob',
                               'read_at_utc': '2026-12-10T09:36:39Z'},
                     'team_rating': {'value': 6.72, 'rank': 12, 'competition': 'الدوري المصري',
                                     'source': 'FotMob', 'read_at_utc': '2026-12-10T09:36:39Z'},
                     'top_scorer': {'name': 'محمد حمدي', 'goals': 4, 'source': 'FotMob',
                                    'read_at_utc': '2026-12-10T09:36:39Z'},
                     'assists_leader': {'name': 'أحمد الشناوي', 'assists': 3, 'source': 'FotMob'},
                     'form': {'read_at_utc': '2026-12-10T09:36:39Z',
                              'last5': [{'date_utc': '2026-12-01T15:00:00.000Z', 'home': 'غزل المحلة',
                                         'away': 'الإتحاد السكندري', 'home_id': 101752, 'away_id': 9021},
                                        {'date_utc': '2026-11-24T15:00:00.000Z', 'home': 'سموحة',
                                         'away': 'غزل المحلة', 'home_id': 8850, 'away_id': 101752}]}},
            'away': {'read_at_utc': '2026-12-10T09:36:39Z',
                     'table': {'position': 1, 'points': 25, 'played': 9, 'wins': 8, 'draws': 1, 'losses': 0,
                               'goal_difference': 15, 'goals_for': 21, 'goals_against': 6, 'source': 'FotMob'}},
        },
    }
    row.update(over)
    return row


def doc_with_teams_and_form():
    return {'teams': {'home': {'provenance': {}}, 'away': {'provenance': {}}},
            'form': {'home': {'last5': [
                {'date': '2026-12-01T15:00:00.000Z', 'opponent': 'Al Ittihad Alexandria', 'venue': 'home'},
                {'date': '2026-11-24T15:00:00.000Z', 'opponent': 'Smouha', 'venue': 'away'},
                {'date': '2026-11-01T15:00:00.000Z', 'opponent': 'Unknown FC', 'venue': 'home'}]}}}


class TestStarters(unittest.TestCase):
    def test_every_starter_travels_with_position_and_number(self):
        absent = {}
        block = feed.lineups_carried(lineup_entry(11, 11), absent)
        self.assertEqual(11, len(block['home']['rows']))
        self.assertEqual(11, len(block['away']['rows']))
        self.assertEqual(1, block['home']['rows'][0]['shirt_number'])
        self.assertEqual('حارس', block['home']['rows'][0]['position_ar'])
        self.assertEqual({}, absent)

    def test_the_block_names_the_page_and_the_read_time(self):
        block = feed.lineups_carried(lineup_entry(), {})
        self.assertEqual('https://example.invalid/غزل المحلة', block['home']['source_url'])
        self.assertEqual('2026-12-10T11:50:23Z', block['home']['read_at_utc'])
        self.assertEqual('both', block['home']['status'])

    def test_a_side_without_an_xi_keeps_no_rows_and_a_reason(self):
        entry = lineup_entry()
        entry['away']['starters'] = []
        entry['away']['status'] = 'pending'
        absent = {}
        block = feed.lineups_carried(entry, absent)
        self.assertNotIn('away', block)
        self.assertIn('pending', absent['lineups_away'])
        self.assertEqual(3, len(block['home']['rows']))

    def test_a_fixture_the_file_does_not_carry_says_so(self):
        absent = {}
        self.assertIsNone(feed.lineups_carried(None, absent))
        self.assertTrue(absent['lineups'].startswith('not_in_expected_lineups'))


class TestTheTableAndTheScorersAreOurs(unittest.TestCase):
    """The two blocks the screen asks for on the club, and where they come from now.

    They used to be copied out of `match_stats.json`'s `teamInfo`, and every side of that block was a FotMob team
    page read on 2026-12-04 whose source the owner excludes. The table is computed from our standings file and the
    scorer blocks from our competition lists; the club rating has no permitted source and is named, not published.
    """

    def test_nothing_is_carried_out_of_match_stats_any_more(self):
        absent = {}
        self.assertEqual({}, feed.stats_carried(REC, stats_row(), absent))
        self.assertEqual({}, feed.stats_carried(REC, {}, absent))

    def test_the_table_is_computed_from_the_standings_file(self):
        block = {'competition_ar': 'الدوري المصري', 'as_of': '2026-12-11T04:07:51Z',
                 'sides': {'home': {'rank': 3, 'team_ar': 'الأهلي المصري', 'played': 12, 'won': 8, 'drawn': 3,
                                    'lost': 1, 'goals_for': 19, 'goals_against': 9, 'points': 27}}}
        out, why = feed.table_full_from_standings(block, None)
        self.assertIsNone(why)
        home = out['home']
        self.assertEqual((3, 27, 12, 8, 3, 1, 19, 9, 10),
                         (home['position'], home['points'], home['played'], home['wins'], home['draws'],
                          home['losses'], home['goals_for'], home['goals_against'], home['goal_difference']))
        self.assertEqual('competition_standings', home['source'])
        self.assertTrue(home['derived'])
        self.assertTrue(home['current_table'])
        self.assertEqual('2026-12-11T04:07:51Z', home['as_of'])
        self.assertNotIn('read_at_utc', home)

    def test_the_scorer_block_is_the_competition_list_with_the_club_marked(self):
        doc = {'competitions': {'الدوري المصري': {
            'scorers': [{'rank': 1, 'player_ar': 'لاعب آخر', 'team_ar': 'الزمالك', 'value': 12,
                         'read_at': '2026-12-10T20:58:59Z'},
                        {'rank': 2, 'player_ar': 'محمد حمدي', 'team_ar': 'الأهلي المصري', 'value': 9,
                         'read_at': '2026-12-10T20:58:59Z'}],
            'assists': [{'rank': 1, 'player_ar': 'أحمد الشناوي', 'team_ar': 'الأهلي المصري', 'value': 7,
                         'read_at': '2026-12-10T20:58:59Z'}]}}}
        rec = dict(REC, competition_ar='الدوري المصري', home_ar='الأهلي المصري', away_ar='الزمالك')
        out, why = feed.scorers_from_competition(rec, doc)
        home = out['top_scorer']['home']
        self.assertEqual('محمد حمدي', home['player'])
        self.assertEqual(2, home['rank'])
        self.assertEqual('competition_top', home['kind'])
        self.assertEqual('competition_scorers', home['source'])
        self.assertTrue(home['derived'])
        self.assertEqual('2026-12-10T20:58:59Z', home['as_of'])
        self.assertNotIn('read_at_utc', home)
        self.assertIn('not the club scorer', home['list_scope'])
        self.assertEqual(2, len(home['top']))
        self.assertEqual('لاعب آخر', home['top'][0]['player_ar'])
        self.assertEqual('لاعب آخر', out['top_scorer']['away']['player'])
        self.assertEqual(1, out['top_scorer']['away']['rank'])
        self.assertEqual('أحمد الشناوي', out['assists_leader']['home']['player'])

    def test_a_club_with_no_player_in_the_list_publishes_no_block(self):
        doc = {'competitions': {'الدوري المصري': {
            'scorers': [{'rank': 1, 'player_ar': 'لاعب', 'team_ar': 'الزمالك', 'value': 12,
                         'read_at': '2026-12-10T20:58:59Z'}]}}}
        rec = dict(REC, competition_ar='الدوري المصري', home_ar='الأهلي المصري', away_ar='الزمالك')
        out, why = feed.scorers_from_competition(rec, doc)
        self.assertNotIn('home', out.get('top_scorer') or {})
        self.assertEqual('player_not_in_scorers', why['top_scorer_home'])

    def test_a_competition_with_no_list_says_so(self):
        out, why = feed.scorers_from_competition(dict(REC, competition_ar='دوري لا نعرفه'), {'competitions': {}})
        self.assertEqual({}, out)
        self.assertEqual('no_scorers_for_competition', why['top_scorer'])
        self.assertEqual('no_scorers_for_competition', why['assists_leader'])


class TestArabicOpponent(unittest.TestCase):
    def test_the_opponent_name_joins_on_the_kickoff_and_our_own_id(self):
        doc = doc_with_teams_and_form()
        feed.form_opponent_ar(doc, REC, stats_row())
        rows = doc['form']['home']['last5']
        self.assertEqual('الإتحاد السكندري', rows[0]['opponent_ar'])
        self.assertEqual('سموحة', rows[1]['opponent_ar'])
        self.assertIn('match_stats.json -> teamInfo.home.form.last5', rows[0]['opponent_ar_source'])
        self.assertEqual('2026-12-10T09:36:39Z', rows[0]['opponent_ar_read_at_utc'])

    def test_a_row_the_stats_file_does_not_carry_keeps_no_arabic_name(self):
        doc = doc_with_teams_and_form()
        feed.form_opponent_ar(doc, REC, stats_row())
        self.assertNotIn('opponent_ar', doc['form']['home']['last5'][2])
        self.assertEqual('Unknown FC', doc['form']['home']['last5'][2]['opponent'])

    def test_a_row_whose_ids_are_not_ours_keeps_no_arabic_name(self):
        doc = doc_with_teams_and_form()
        feed.form_opponent_ar(doc, {'home_team_id': 999, 'away_team_id': 998}, stats_row())
        for row in doc['form']['home']['last5']:
            self.assertNotIn('opponent_ar', row)

    def test_no_stats_row_leaves_the_form_untouched(self):
        doc = doc_with_teams_and_form()
        feed.form_opponent_ar(doc, REC, {})
        for row in doc['form']['home']['last5']:
            self.assertNotIn('opponent_ar', row)


if __name__ == '__main__':
    unittest.main()
