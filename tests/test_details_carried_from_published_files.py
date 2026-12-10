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


class TestTableRatingScorers(unittest.TestCase):
    def test_the_full_table_carries_the_six_columns_the_team_page_omits(self):
        block = feed.stats_carried(REC, stats_row(), {})['home']['table_full']
        for k, v in (('wins', 2), ('draws', 3), ('losses', 4), ('goal_difference', -5),
                     ('goals_for', 8), ('goals_against', 13)):
            self.assertEqual(v, block[k], k)
        self.assertEqual(14, block['position'])
        self.assertEqual(9, block['played'])

    def test_every_carried_block_names_its_file_and_is_marked_stated(self):
        block = feed.stats_carried(REC, stats_row(), {})
        for side in ('home', 'away'):
            for key, value in block[side].items():
                self.assertIn('match_stats.json -> teamInfo.%s' % side, value['source'], key)
                self.assertFalse(value['computed'], key)
                self.assertEqual('FotMob', value['stated_by'], key)
                self.assertEqual('2026-12-10T09:36:39Z', value['read_at_utc'], key)

    def test_rating_and_scorers_are_named_fields(self):
        home = feed.stats_carried(REC, stats_row(), {})['home']
        self.assertEqual(6.72, home['team_rating']['value'])
        self.assertEqual(12, home['team_rating']['rank'])
        self.assertEqual('محمد حمدي', home['top_scorer']['name'])
        self.assertEqual('أحمد الشناوي', home['assists_leader']['name'])

    def test_a_field_the_source_does_not_state_leaves_no_key_and_a_reason(self):
        absent = {}
        absent = {}
        block = feed.stats_carried(REC, stats_row(), absent)
        self.assertNotIn('team_rating', block['away'])
        self.assertTrue(absent['team_rating_away'].startswith('not_stated'))
        self.assertTrue(absent['top_scorer_away'].startswith('not_stated'))

    def test_a_fixture_with_no_stats_row_says_so_for_each_block(self):
        absent = {}
        self.assertEqual({}, feed.stats_carried(REC, {}, absent))
        for key in ('table_full', 'team_rating', 'top_scorer', 'assists_leader'):
            self.assertTrue(absent[key].startswith('not_in_match_stats'), key)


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
