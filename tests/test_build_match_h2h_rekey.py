"""The h2h file was keyed two ways: 169 of its 212 fixtures by team name, the centre and match_stats by team ids.

The app builds date|HH:MM|ys:<home>|ys:<away> and finds nothing under a name key, so 1,546 meetings (1,221 unique -
the rest were the same meeting stored under both keys) sat behind keys nothing else references. The rekey joins on
ids only, never on names: the fixture's own ys match id, then the FotMob id in its source_url, then the pair of team
ids it played against at that kickoff. What no rule can name keeps its own key and is counted, never dropped.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_h2h as b  # noqa: E402

CENTRE = [
    {'match_key': '2026-12-01|10:00|ys:109373|ys:198616', 'kickoff_utc': '2026-12-01T10:00:00Z',
     'home_team_id': 109373, 'away_team_id': 198616,
     'source_url': 'https://www.ysscores.com/ar/match/6050017/x', 'score': {}},
    {'match_key': '2026-12-01|18:30|ys:96925|ys:7732', 'kickoff_utc': '2026-12-01T18:30:00Z',
     'home_team_id': 96925, 'away_team_id': 7732, 'source_url': '', 'score': {}},
    {'match_key': '2026-12-02|20:00|ys:11|ys:22', 'kickoff_utc': '2026-12-02T20:00:00Z',
     'home_team_id': 11, 'away_team_id': 22, 'source_url': 'https://www.ysscores.com/ar/match/777/x', 'score': {}},
]
STATS = [{'match_key': '2026-12-02|20:00|ys:11|ys:22', 'fotmob_match_id': '5550001'}]


def meeting(utc, home, away, hs=1, as_=0):
    return {'utc': utc, 'home_id': str(home), 'away_id': str(away), 'home_ar': 'أ', 'away_ar': 'ب',
            'score_home': hs, 'score_away': as_}


class RekeyTest(unittest.TestCase):
    def idx(self):
        return b.centre_indexes(CENTRE, STATS)

    def test_a_fixture_rekeys_on_its_own_ys_match_id(self):
        kept = {'2026-12-01|10:00|pohang-steelers|shanghai-port':
                {'match_key': '2026-12-01|10:00|pohang-steelers|shanghai-port', 'ys_match_id': '6050017',
                 'matches': [meeting('2024-10-01T10:00:00Z', 109373, 198616)]}}
        out, km, cnt = b.rekey_fixtures(kept, self.idx())
        self.assertIn('2026-12-01|10:00|ys:109373|ys:198616', out)
        self.assertNotIn('2026-12-01|10:00|pohang-steelers|shanghai-port', out)
        self.assertEqual(cnt['by_ys_match_id'], 1)
        self.assertEqual(km['2026-12-01|10:00|pohang-steelers|shanghai-port'],
                         '2026-12-01|10:00|ys:109373|ys:198616')
        self.assertEqual(out['2026-12-01|10:00|ys:109373|ys:198616']['rekeyed_from'],
                         ['2026-12-01|10:00|pohang-steelers|shanghai-port'])

    def test_a_fixture_rekeys_on_the_fotmob_id_in_its_source_url(self):
        kept = {'2026-12-02|20:00|a|b': {'match_key': '2026-12-02|20:00|a|b', 'ys_match_id': 'nope',
                                          'source_url': 'https://www.fotmob.com/match/5550001',
                                          'matches': [meeting('2025-01-01T20:00:00Z', 11, 22)]}}
        out, _km, cnt = b.rekey_fixtures(kept, self.idx())
        self.assertIn('2026-12-02|20:00|ys:11|ys:22', out)
        self.assertEqual(cnt['by_fotmob_id'], 1)

    def test_a_fixture_rekeys_on_the_team_pair_it_played_at_that_kickoff(self):
        kept = {'2026-12-01|18:30|sd-huesca|girona-fc':
                {'match_key': '2026-12-01|18:30|sd-huesca|girona-fc', 'ys_match_id': '1000024657',
                 'matches': [meeting('2024-02-03T18:30:00Z', 7732, 96925)]}}
        out, _km, cnt = b.rekey_fixtures(kept, self.idx())
        self.assertIn('2026-12-01|18:30|ys:96925|ys:7732', out)
        self.assertEqual(cnt['by_team_pair'], 1)

    def test_the_canonical_keys_it_already_had_stay_put(self):
        key = '2026-12-01|10:00|ys:109373|ys:198616'
        kept = {key: {'match_key': key, 'matches': [meeting('2024-10-01T10:00:00Z', 109373, 198616)]}}
        out, km, cnt = b.rekey_fixtures(kept, self.idx())
        self.assertEqual(list(out), [key])
        self.assertEqual(cnt['kept_canonical'], 1)
        self.assertEqual(km, {})

    def test_a_stale_kickoff_rekeys_on_the_pair_its_own_key_names(self):
        # The live shape on the served file: the centre moved the fixture from 18:00 to 15:00, the entry carries no
        # ys match id and no FotMob page the id map knows, so every rule that reads the clock misses it - and the
        # clock is the only thing that changed. The entry's own key still names the two teams and the day.
        centre = [{'match_key': '2026-12-14|15:00|ys:585662|ys:103017', 'kickoff_utc': '2026-12-14T15:00:00Z',
                   'home_team_id': 585662, 'away_team_id': 103017, 'source_url': '', 'score': {}}]
        old = '2026-12-14|18:00|ys:585662|ys:103017'
        kept = {old: {'match_key': old, 'matches': [meeting('2026-04-09T18:00:00Z', 585662, 103017)]}}
        out, key_map, counters = b.rekey_fixtures(kept, b.centre_indexes(centre, []))
        new = '2026-12-14|15:00|ys:585662|ys:103017'
        self.assertIn(new, out)
        self.assertNotIn(old, out)
        self.assertEqual(out[new]['rekeyed_from'], [old])
        self.assertEqual(counters['by_team_ids_on_the_date'], 1)
        self.assertEqual(len(out[new]['matches']), 1)

    def test_a_pair_the_centre_keys_twice_on_one_day_is_not_settled(self):
        centre = [{'match_key': '2026-12-14|15:00|ys:1|ys:2', 'kickoff_utc': '2026-12-14T15:00:00Z',
                   'home_team_id': 1, 'away_team_id': 2, 'source_url': '', 'score': {}},
                  {'match_key': '2026-12-14|18:00|ys:1|ys:2', 'kickoff_utc': '2026-12-14T18:00:00Z',
                   'home_team_id': 1, 'away_team_id': 2, 'source_url': '', 'score': {}}]
        old = '2026-12-14|20:00|ys:1|ys:2'
        kept = {old: {'match_key': old, 'matches': [meeting('2026-01-01T20:00:00Z', 1, 2)]}}
        out, key_map, counters = b.rekey_fixtures(kept, b.centre_indexes(centre, []))
        self.assertIn(old, out)
        self.assertEqual(counters['unmapped'], 1)
        self.assertEqual(counters['by_team_ids_on_the_date'], 0)

    def test_a_fixture_no_rule_can_name_keeps_its_own_key(self):
        key = '2027-01-10|14:00|real-madrid|levante-ud'
        kept = {key: {'match_key': key, 'ys_match_id': '5868198',
                      'matches': [meeting('2025-05-04T14:00:00Z', 5000, 5001)]}}
        out, km, cnt = b.rekey_fixtures(kept, self.idx())
        self.assertIn(key, out, 'a key nobody can join is still a record: never dropped, never nulled')
        self.assertEqual(cnt['unmapped'], 1)
        self.assertEqual(km, {})

    def test_a_name_keyed_entry_with_no_meetings_that_no_rule_can_name_is_dropped_and_counted(self):
        """Owner 2026-12-09 (parent 12:22): a dead row in a published file carries nothing and nothing will claim it."""
        key = '2026-12-05|19:00|mas-fes|al-hilal-club'
        kept = {key: {'match_key': key, 'ys_match_id': '6530928', 'state': 'no_rows', 'matches': []}}
        out, km, cnt = b.rekey_fixtures(kept, self.idx())
        self.assertNotIn(key, out)
        self.assertEqual(cnt['dropped_empty_unmapped'], 1)
        self.assertEqual(cnt['unmapped'], 0)

    def test_a_name_keyed_entry_that_carries_meetings_stays_even_with_no_centre_row(self):
        key = '2027-01-17|14:00|malaga-cf|real-madrid'
        kept = {key: {'match_key': key, 'ys_match_id': '5868199', 'state': 'ok',
                      'matches': [meeting('2025-05-04T14:00:00Z', 5000, 5001)]}}
        out, _km, cnt = b.rekey_fixtures(kept, self.idx())
        self.assertIn(key, out)
        self.assertEqual(cnt['unmapped'], 1)
        self.assertEqual(cnt.get('dropped_empty_unmapped', 0), 0)

    def test_two_entries_on_one_fixture_merge_and_keep_every_meeting(self):
        key = '2026-12-01|10:00|ys:109373|ys:198616'
        m1 = meeting('2024-10-01T10:00:00Z', 109373, 198616)
        m2 = meeting('2023-09-01T10:00:00Z', 109373, 198616)
        kept = {
            key: {'match_key': key, 'matches': [m1], 'matches_total': 1},
            '2026-12-01|10:00|pohang-steelers|shanghai-port':
                {'match_key': '2026-12-01|10:00|pohang-steelers|shanghai-port', 'ys_match_id': '6050017',
                 'matches': [m1, m2], 'matches_total': 2},
        }
        out, _km, cnt = b.rekey_fixtures(kept, self.idx())
        self.assertEqual(len(out), 1)
        self.assertEqual(cnt['merged'], 1)
        got = [m['utc'] for m in out[key]['matches']]
        self.assertEqual(got, ['2024-10-01T10:00:00Z', '2023-09-01T10:00:00Z'],
                         'the union, newest first: taking one list silently loses the other')
        self.assertEqual(out[key]['matches_total'], 2)

    def test_a_real_zero_survives_the_rekey(self):
        key = '2026-12-02|20:00|a|b'
        kept = {key: {'match_key': key, 'ys_match_id': 'nope',
                      'source_url': 'https://www.fotmob.com/match/5550001', 'matches': [], 'matches_total': 0}}
        out, _km, _cnt = b.rekey_fixtures(kept, self.idx())
        self.assertIn('2026-12-02|20:00|ys:11|ys:22', out)
        self.assertEqual(out['2026-12-02|20:00|ys:11|ys:22']['matches'], [],
                         'no meetings is an answer; it is not the same as no entry')


if __name__ == '__main__':
    unittest.main()
