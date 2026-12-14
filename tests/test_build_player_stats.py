"""The player page reader: what it states, what it leaves out, and how long it trusts a cached read.

The lane writes one block per player from a page it does not control, so the two quiet failures are a block that
looks complete because every field is zero, and a cached miss trusted for as long as a cached hit. Nothing tested
either.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_player_stats as B


def page(props):
    return ('<html><script id="__NEXT_DATA__" type="application/json">%s</script></html>'
            % json.dumps({'props': {'pageProps': {'data': props}}}, ensure_ascii=False))


def stat(title_id, value, title='x'):
    return {'localizedTitleId': title_id, 'value': value, 'title': title}


class WhatThePageStates(unittest.TestCase):
    def test_a_page_with_no_data_block_is_a_state_not_an_exception(self):
        self.assertEqual(B.parse_player('<html>nothing here</html>', '1'), {'state': 'no_page_data'})

    def test_a_page_with_no_league_stats_has_no_season_block_at_all(self):
        """A season of zeros would read as a player who played and did nothing."""
        got = B.parse_player(page({'name': 'Luka', 'mainLeague': {}}), '7')
        self.assertEqual(got['state'], 'no_main_league_stats')
        self.assertNotIn('season', got)
        self.assertEqual(got['name_latin'], 'Luka')

    def test_the_fields_the_page_states_are_the_fields_in_the_block(self):
        got = B.parse_player(page({'name': 'Luka', 'mainLeague': {
            'leagueName': 'LaLiga', 'leagueId': 87, 'season': '2026/2027',
            'stats': [stat('goals', 5), stat('matches_uppercase', 12)]}}), '7')
        self.assertEqual(got['state'], 'ok')
        self.assertEqual(got['season']['goals'], 5)
        self.assertEqual(got['season']['appearances'], 12)
        self.assertEqual(got['season']['competition'], 'LaLiga')
        self.assertNotIn('assists', got['season'])

    def test_a_rating_is_rounded_and_a_row_with_no_value_is_dropped(self):
        got = B.parse_player(page({'name': 'Luka', 'mainLeague': {
            'stats': [stat('rating', '7.6666'), stat('goals', None)]}}), '7')
        self.assertEqual(got['season']['rating'], 7.67)
        self.assertNotIn('goals', got['season'])

    def test_a_field_the_map_does_not_know_is_kept_under_its_own_title(self):
        got = B.parse_player(page({'name': 'Luka', 'mainLeague': {
            'stats': [stat('goals', 3), stat('???', 9, title='Big chances missed')]}}), '7')
        self.assertEqual(got['extra'], {'Big chances missed': 9})


class HowLongACachedReadIsTrusted(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.saved = (B.CACHE, B.CACHE_MAX_AGE_DAYS, B.MISS_MAX_AGE_HOURS)
        B.CACHE = self.tmp

    def tearDown(self):
        B.CACHE, B.CACHE_MAX_AGE_DAYS, B.MISS_MAX_AGE_HOURS = self.saved

    def put(self, pid, block, age_seconds):
        B.cache_write(pid, block)
        p = B.cache_path(pid)
        t = time.time() - age_seconds
        os.utime(p, (t, t))

    def test_no_cache_file_is_a_miss(self):
        self.assertIsNone(B.cache_read('404'))

    def test_a_fresh_read_is_used(self):
        self.put('1', {'state': 'ok', 'name_latin': 'Luka'}, 3600)
        self.assertEqual(B.cache_read('1')['name_latin'], 'Luka')

    def test_a_read_older_than_the_window_is_read_again(self):
        self.put('1', {'state': 'ok', 'name_latin': 'Luka'}, (B.CACHE_MAX_AGE_DAYS + 1) * 86400)
        self.assertIsNone(B.cache_read('1'))

    def test_a_miss_is_not_trusted_as_long_as_a_hit(self):
        """A page that failed is worth retrying in hours; a page that answered is worth keeping for days."""
        self.put('2', {'state': 'no_page_data'}, (B.MISS_MAX_AGE_HOURS + 1) * 3600)
        self.assertIsNone(B.cache_read('2'))


if __name__ == '__main__':
    unittest.main()
