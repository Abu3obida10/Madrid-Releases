#!/usr/bin/env python3
"""A coach is time-specific: a page about this match knows who was in charge that day, a team overview page
knows who is in charge now. These are the rules that keep the two apart on a fixture already played.

Owner 2026-12-08 (parent): the coach comes from the match's own lineup block for a played fixture, from the team
overview page for an upcoming one, and every row says which of the two routes filled it.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402

URL = 'https://www.fotmob.com/match/6019546'
READ = '2026-12-08T02:00:00Z'
TEAM_URL = 'https://www.fotmob.com/teams/164919/overview'


def page(**kw):
    p = {'source_url': URL, 'read_at_utc': READ, 'stadium': None, 'referee': None,
         'coach_home': None, 'coach_away': None}
    p.update(kw)
    return p


def html(content):
    return ('<html><body><script id="__NEXT_DATA__" type="application/json" crossorigin="anonymous">'
            + json.dumps({'props': {'pageProps': {'content': content}}}) + '</script></body></html>')


class ParseMatchPage(unittest.TestCase):
    def test_reads_the_three_facts_the_page_states(self):
        got = b.parse_match_page(html({
            'matchFacts': {'infoBox': {'Stadium': {'name': 'Zabeel Stadium'},
                                       'Referee': {'text': 'Yusuke Araki'}}},
            'lineup': {'homeTeam': {'coach': {'name': 'Rui Vitória'}},
                       'awayTeam': {'coach': {'name': 'Jens Wissing'}}}}))
        self.assertEqual(got['stadium'], 'Zabeel Stadium')
        self.assertEqual(got['referee'], 'Yusuke Araki')
        self.assertEqual(got['coach_home'], 'Rui Vitória')
        self.assertEqual(got['coach_away'], 'Jens Wissing')

    def test_an_empty_info_block_stays_empty(self):
        got = b.parse_match_page(html({'matchFacts': {'infoBox': {'Stadium': None,
                                                                 'Referee': {'text': ''}}}, 'lineup': {}}))
        self.assertIsNone(got['stadium'])
        self.assertIsNone(got['referee'])
        self.assertIsNone(got['coach_home'])

    def test_a_page_without_the_json_is_an_error_and_not_an_empty_page(self):
        self.assertIn('error', b.parse_match_page('<html>nope</html>'))


class LineupPage(unittest.TestCase):
    def test_the_lineup_file_on_disk_answers_the_same_questions(self):
        got = b.lineup_page({'source_url': URL, 'read_at_utc': READ,
                             'venue': {'name': 'BMO Stadium'},
                             'referee': {'name_latin': 'Víctor Manuel Rivas'},
                             'home': {'coach': {'name_latin': 'Xavi Tamarit'}},
                             'away': {'coach': {'name_latin': 'Yoann Damet'}}})
        self.assertEqual(got['stadium'], 'BMO Stadium')
        self.assertEqual(got['referee'], 'Víctor Manuel Rivas')
        self.assertEqual(got['coach_home'], 'Xavi Tamarit')
        self.assertEqual(got['coach_away'], 'Yoann Damet')


class FillFromMatchPage(unittest.TestCase):
    def test_a_played_fixture_takes_the_match_coach_and_says_which_route(self):
        doc = {'absent': {'coaches': 'no_source'}}
        b.fill_from_match_page(doc, page(coach_home='Rui Vitória', coach_away='Jens Wissing'))
        self.assertEqual(doc['coaches']['home']['name_latin'], 'Rui Vitória')
        self.assertEqual(doc['coaches']['home']['source_kind'], 'match_page: FotMob')
        self.assertEqual(doc['coaches']['home']['provenance']['name_latin']['source_url'], URL)
        self.assertEqual(doc['coaches']['home']['provenance']['name_latin']['read_at_utc'], READ)
        self.assertNotIn('coaches', doc['absent'])

    def test_no_arabic_name_is_invented_for_a_latin_coach(self):
        doc = {'absent': {}}
        b.fill_from_match_page(doc, page(coach_home='Rui Vitória'))
        self.assertIsNone(doc['coaches']['home']['name_ar'])
        self.assertIn('coaches.home.name_ar', doc['absent'])

    def test_a_team_page_coach_is_replaced_on_a_played_match_and_the_old_name_is_kept(self):
        doc = {'absent': {}, 'coaches': {'home': {
            'name_latin': 'Somebody Else', 'source_kind': 'team_overview',
            'provenance': {'name_latin': {'source': b.S_FOTMOB_TEAM, 'source_url': TEAM_URL,
                                          'read_at_utc': '2026-12-07T00:00:00Z'}}}}}
        b.fill_from_match_page(doc, page(coach_home='Rui Vitória'))
        self.assertEqual(doc['coaches']['home']['name_latin'], 'Rui Vitória')
        self.assertEqual(doc['coaches']['home']['source_kind'], 'match_page: FotMob')
        self.assertEqual(doc['coaches']['home']['superseded']['name_latin'], 'Somebody Else')
        self.assertEqual(doc['coaches']['home']['superseded']['source_kind'], 'team_overview')
        self.assertEqual(doc['coaches']['home']['superseded']['provenance']['source_url'], TEAM_URL)

    def test_the_same_name_from_both_routes_is_not_a_superseded_name(self):
        doc = {'absent': {}, 'coaches': {'home': {'name_latin': 'Rui Vitória',
                                                 'source_kind': 'team_overview'}}}
        b.fill_from_match_page(doc, page(coach_home='Rui Vitória'))
        self.assertNotIn('superseded', doc['coaches']['home'])
        self.assertEqual(doc['coaches']['home']['source_kind'], 'match_page: FotMob')

    def test_an_empty_page_leaves_the_field_absent_and_says_the_page_was_read(self):
        doc = {'absent': {'coaches': 'no_source', 'referee': 'no_source'}}
        b.fill_from_match_page(doc, page())
        self.assertNotIn('coaches', doc)
        self.assertEqual(doc['absent']['coaches'], 'probed_empty')
        self.assertEqual(doc['absent']['referee'], 'probed_empty')

    def test_a_failed_read_changes_nothing(self):
        doc = {'absent': {'venue': 'no_source'}}
        b.fill_from_match_page(doc, {'error': 'HTTPError: 404', 'source_url': URL})
        self.assertNotIn('venue', doc)
        self.assertEqual(doc['absent']['venue'], 'no_source')

    def test_a_read_with_no_time_recorded_changes_nothing(self):
        doc = {'absent': {'venue': 'no_source'}}
        b.fill_from_match_page(doc, {'source_url': URL, 'stadium': 'Zabeel Stadium'})
        self.assertNotIn('venue', doc)

    def test_the_venue_and_referee_come_with_their_own_source(self):
        doc = {'absent': {'venue': 'probed_empty', 'referee': 'probed_empty'}}
        b.fill_from_match_page(doc, page(stadium='Zabeel Stadium', referee='Yusuke Araki'))
        self.assertEqual(doc['venue']['name_latin'], 'Zabeel Stadium')
        self.assertEqual(doc['referee']['name_latin'], 'Yusuke Araki')
        self.assertEqual(doc['venue']['provenance']['name_latin']['source'], b.S_FOTMOB_MATCH)
        self.assertEqual(doc['referee']['provenance']['name_latin']['read_at_utc'], READ)

    def test_a_field_the_row_already_states_is_not_overwritten(self):
        doc = {'absent': {}, 'venue': {'name_ar': 'استاد القاهرة الدولي',
                                       'provenance': {'name_ar': {'source': b.S_FILGOAL}}}}
        b.fill_from_match_page(doc, page(stadium='Cairo International Stadium'))
        self.assertEqual(doc['venue']['name_ar'], 'استاد القاهرة الدولي')
        self.assertNotIn('name_latin', doc['venue'])


class CoachRoute(unittest.TestCase):
    def test_a_coach_named_by_this_matchs_page_carries_the_publisher(self):
        c = b.build_coach('سامي قمصان', {'source_url': 'https://www.filgoal.com/matches/1',
                                        'read_at_utc': '2026-12-07T00:00:00Z'}, None, {})
        self.assertEqual(c['source_kind'], 'match_page: FilGoal')

    def test_two_publishers_are_two_routes_and_not_one(self):
        self.assertTrue(b.coach_route_is_match_page('match_page: FotMob'))
        self.assertTrue(b.coach_route_is_match_page('match_page: FilGoal'))
        self.assertFalse(b.coach_route_is_match_page('team_overview'))
        self.assertFalse(b.coach_route_is_match_page(None))
        self.assertNotEqual(b.coach_route('FotMob'), b.coach_route('FilGoal'))

    def test_a_coach_named_only_by_the_team_overview_is_marked_team_overview(self):
        c = b.build_coach(None, {}, {'name_latin': 'Rui Vitória', 'name_ar': 'روي فيتوريا',
                                     'name_ar_source': 'source'},
                          {'source_url': TEAM_URL, 'read_at_utc': '2026-12-07T00:00:00Z'})
        self.assertEqual(c['source_kind'], 'team_overview')

    def test_a_block_with_no_name_carries_no_route(self):
        c = b.build_coach(None, {}, None, {})
        self.assertIsNone(c)


if __name__ == '__main__':
    unittest.main()
