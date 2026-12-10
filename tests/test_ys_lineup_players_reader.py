"""The lineup reader records the ids, slugs and Arabic names a page prints, and nothing it did not verify.

The markup below is the shape of the real page https://www.ysscores.com/ar/lineup/5970218/x read at 2026-12-10T22:08Z:
two containers, each a list of `inline-player-item` links with the Arabic name in an <h5>.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import read_ys_lineup_players as L  # noqa: E402

KEY = '2026-12-10|14:45|ys:205687|ys:550433'


def item(pid, slug, ar, cls='inline-player-item absent'):
    return ('<div class="%s"><a target="_blank" href="https://www.ysscores.com/ar/player/%s/%s" class="player">'
            '<div class="img"><img src="https://imgs.ysscores.com/player/64/999.png" alt="x"/></div>'
            '<div class="text"><h5>%s</h5></div></a></div>' % (cls, pid, slug, ar))


EVENT = ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"SportsEvent",'
         '"url":"https://www.ysscores.com/ar/lineup/5970218/Al-Faisaly-FC-vs-Al-Khaleej-FC",'
         '"startDate":"2026-12-10T14:45:00+00:00","endDate":"2026-12-10T16:45:00Z",'
         '"homeTeam":{"@type":"SportsTeam","name":"الفيصلي",'
         '"url":"https://www.ysscores.com/ar/team/205687/Al-Faisaly-FC"},'
         '"awayTeam":{"@type":"SportsTeam","name":"الخليج",'
         '"url":"https://www.ysscores.com/ar/team/550433/Al-Khaleej-FC"}}</script>')

PAGE = ('<link rel="canonical" href="https://www.ysscores.com/ar/lineup/5970218/Al-Faisaly-FC-vs-Al-Khaleej-FC">'
        + EVENT +
        '<a href="https://www.ysscores.com/ar/player/777/Outside-Container">stray</a>'
        '<div id="formation_list_players-A">' + item('4663420871', 'Mohammed-Al-Hasawi', 'الحساوي')
        + item('1054044', 'Mohammed-Al-Shanqiti', 'الشنقيطي', 'inline-player-item')
        + item('1054044', 'Mohammed-Al-Shanqiti', 'الشنقيطي') + '</div>'
        '<div id="formation_list_players-B">' + item('1612227', 'Thamer-Al-Khaibri', 'الخيبري') + '</div>')

ROW = {'match_key': KEY, 'kickoff_utc': '2026-12-10T14:45:00Z', 'followed': True,
       'kickoff_sources': [{'kind': 'listing_read', 'match_id': '5970218', 'value_utc': '2026-12-10T14:45:00Z'}]}


class WhatItRecords(unittest.TestCase):
    def test_id_slug_and_arabic_name_come_from_the_link_and_the_h5(self):
        got = L.parse_players(PAGE)
        self.assertEqual(got['A'][0], {'ys_player_id': '4663420871', 'slug': 'Mohammed-Al-Hasawi', 'name_ar': 'الحساوي'})
        self.assertEqual(got['B'][0]['ys_player_id'], '1612227')

    def test_a_player_listed_twice_in_a_container_is_listed_once(self):
        self.assertEqual([p['ys_player_id'] for p in L.parse_players(PAGE)['A']], ['4663420871', '1054044'])

    def test_a_link_outside_both_containers_is_not_read(self):
        ids = [p['ys_player_id'] for side in L.parse_players(PAGE).values() for p in side]
        self.assertNotIn('777', ids)

    def test_nothing_says_who_starts_or_which_side_is_home(self):
        entry, why = L.entry_for(ROW, '5970218', PAGE, '2026-12-10T22:08:00Z')
        self.assertIsNone(why)
        for p in entry['containers']['A']:
            self.assertEqual(set(p), {'ys_player_id', 'slug', 'name_ar'})
        self.assertEqual(set(entry['containers']), {'A', 'B'})
        self.assertEqual(entry['counts'], {'A': 2, 'B': 1, 'players': 3})
        self.assertEqual(entry['read_at_utc'], '2026-12-10T22:08:00Z')
        self.assertEqual(entry['source_url'], 'https://www.ysscores.com/ar/lineup/5970218/x')


class WhatItRefuses(unittest.TestCase):
    def test_a_page_whose_teams_are_not_the_rows_teams_is_not_stored(self):
        other = PAGE.replace('/team/550433/', '/team/999999/')
        entry, why = L.entry_for(ROW, '5970218', other, 'T')
        self.assertIsNone(entry)
        self.assertIn('identity', why)

    def test_a_page_whose_event_names_no_teams_is_not_stored(self):
        bare = PAGE.replace('"homeTeam":{"@type":"SportsTeam","name":"\u0627\u0644\u0641\u064a\u0635\u0644\u064a",'
                            '"url":"https://www.ysscores.com/ar/team/205687/Al-Faisaly-FC"},', '')
        entry, why = L.entry_for(ROW, '5970218', bare, 'T')
        self.assertIsNone(entry)
        self.assertIn('identity', why)

    def test_a_page_for_another_match_id_is_not_stored(self):
        entry, why = L.entry_for(ROW, '1', PAGE, 'T')
        self.assertIsNone(entry)
        self.assertIn('5970218', why)

    def test_a_page_stating_another_kickoff_is_not_stored(self):
        entry, why = L.entry_for(dict(ROW, kickoff_utc='2026-12-10T05:45:00Z'), '5970218', PAGE, 'T')
        self.assertIsNone(entry)
        self.assertIn('kickoff', why)

    def test_a_page_with_no_players_is_not_stored(self):
        bare = PAGE.split('<a href=')[0]
        self.assertIsNone(L.entry_for(ROW, '5970218', bare, 'T')[0])

    def test_a_team_id_in_the_key_is_not_a_match_id(self):
        self.assertEqual(L.proven_match_id(dict(ROW, kickoff_sources=[])), '')
        self.assertEqual(L.proven_match_id(ROW), '5970218')

    def test_a_listing_with_another_kickoff_proves_nothing(self):
        bad = dict(ROW['kickoff_sources'][0], value_utc='2026-12-10T05:45:00Z')
        self.assertEqual(L.proven_match_id(dict(ROW, kickoff_sources=[bad])), '')


class WhichFixturesAreRead(unittest.TestCase):
    TODAY = dt.date(2026, 12, 10)

    def test_a_followed_fixture_within_a_day_with_a_proven_id_is_read(self):
        self.assertEqual([m for _r, m in L.targets({}, [ROW], self.TODAY)], ['5970218'])

    def test_a_stored_unfollowed_or_distant_fixture_is_not(self):
        self.assertEqual(L.targets({KEY: {}}, [ROW], self.TODAY), [])
        self.assertEqual(L.targets({}, [dict(ROW, followed=False)], self.TODAY), [])
        self.assertEqual(L.targets({}, [ROW], dt.date(2026, 12, 20)), [])

    def test_the_page_is_never_read_for_a_row_with_no_proven_id(self):
        self.assertEqual(L.targets({}, [dict(ROW, kickoff_sources=[])], self.TODAY), [])


if __name__ == '__main__':
    unittest.main()
