"""A live key lands on the map row it names, and never on the row at a position.

2026-12-10: `kickmap.py` attached the live key with `out[x['i']]` - a position in an untracked artifact,
`out/schedule_merge_dec4_7.json`. Regenerating that file after `reconcile_live.py` ran shifts every index,
so the key of one fixture lands on another's names. Published on 2026-12-10: `kickoff_map.json` carried
Atalanta - Mjallby in the Conference League under the key of Real Avila - Real Madrid, 1 row of 282. The
names and the competition were right and the key was another fixture's.

The join is now the fixture a row names (date + home + away), and the club registry is the second layer:
a key whose clubs do not answer to the row's names drops the row instead of publishing it.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

ATALANTA = {'date_cairo': '2026-12-17', 'home': 'أتالانتا', 'away': 'ميالبي',
            'kickoff_utc': '2026-12-17T20:00:00Z'}
REAL = {'date_cairo': '2026-12-17', 'home': 'ريال أفيلا', 'away': 'ريال مدريد',
        'kickoff_utc': '2026-12-17T20:00:00Z'}
WRONG_KEY = '2026-12-17|20:00|ys:189689|ys:8633'      # Real Avila - Real Madrid
RIGHT_KEY = '2026-12-17|20:00|ys:8524|ys:8127'        # Atalanta - Mjallby


def recon(row, key, rid='5795558'):
    return {'map_row_key': '|'.join((row['date_cairo'], row['home'], row['away'])),
            'match_key': key, 'ys_match_id': rid, 'live_home_ar': row['home'],
            'live_away_ar': row['away'], 'live_kickoff_utc': row['kickoff_utc'],
            'live_comp': None, 'live_state': 'not_started', 'kickoff_agrees': True, 'i': 0, 'j': 0, 'score': 1.0}


class TheKeyLandsOnTheRowItNames(unittest.TestCase):

    def setUp(self):
        import team_key_check as T
        self.T = T
        self.reg = T.load_registry(ROOT)

    def test_a_key_that_is_not_the_rows_clubs_drops_the_row(self):
        rows = [dict(ATALANTA)]
        stats = self.T.attach(rows, [recon(ATALANTA, WRONG_KEY)], self.reg)
        self.assertEqual(stats['refused'], 1)
        self.assertIn('_drop_key', rows[0])
        self.assertNotIn('match_key', rows[0])
        self.assertEqual(stats['dropped'][0]['match_key'], WRONG_KEY)

    def test_the_right_key_joins(self):
        rows = [dict(ATALANTA)]
        stats = self.T.attach(rows, [recon(ATALANTA, RIGHT_KEY)], self.reg)
        self.assertEqual(stats['joined'], 1)
        self.assertEqual(rows[0]['match_key'], RIGHT_KEY)
        self.assertNotIn('_drop_key', rows[0])

    def test_position_is_not_the_join(self):
        # the reconciliation lists the rows in the other order than the map does
        rows = [dict(ATALANTA), dict(REAL)]
        stats = self.T.attach(rows, [recon(REAL, WRONG_KEY), recon(ATALANTA, RIGHT_KEY)], self.reg)
        self.assertEqual((stats['joined'], stats['refused']), (2, 0))
        self.assertEqual(rows[0]['match_key'], RIGHT_KEY)
        self.assertEqual(rows[1]['match_key'], WRONG_KEY)

    def test_a_recon_row_no_map_row_names_attaches_nothing(self):
        rows = [dict(ATALANTA)]
        ghost = recon(ATALANTA, RIGHT_KEY)
        ghost['map_row_key'] = '2026-12-18|أتالانتا|ميالبي'
        stats = self.T.attach(rows, [ghost], self.reg)
        self.assertEqual(stats['unjoined'], 1)
        self.assertNotIn('match_key', rows[0])

    def test_a_recon_row_with_no_field_is_counted_and_attaches_nothing(self):
        rows = [dict(ATALANTA)]
        stats = self.T.attach(rows, [{'match_key': RIGHT_KEY}], self.reg)
        self.assertEqual(stats['recon_rows_without_field'], 1)
        self.assertEqual(stats['joined'], 0)
        self.assertNotIn('match_key', rows[0])

    def test_an_unknown_club_joins_and_is_marked_unverified_not_dropped(self):
        rows = [{'date_cairo': '2026-12-01', 'home': 'فريق ما', 'away': 'فريق تاني',
                 'kickoff_utc': '2026-12-01T10:00:00Z'}]
        stats = self.T.attach(rows, [recon(rows[0], '2026-12-01|10:00|ys:99999991|ys:99999992')], self.reg)
        self.assertEqual((stats['joined'], stats['refused'], stats['unverified']), (1, 0, 1))
        self.assertEqual(rows[0]['names_unverified'], 'id_not_in_registry_home_and_away')

    def test_a_name_the_registry_does_not_carry_is_unverified_not_refused(self):
        # «ميجا سبورت» against ys:2097026, which the registry carries as «دلتا يونايتد»: the row's own
        # alias key agrees with its name and nothing in the repo says which side is wrong, so it publishes
        # marked, not dropped
        verdict = self.T.check('مسار', 'ميجا سبورت', '2026-12-04|12:30|ys:1786755|ys:2097026', self.reg)
        self.assertIsNone(verdict['ok'])
        self.assertEqual(verdict['reason'], 'name_not_in_registry')
        self.assertIn('ميجا سبورت', verdict['detail'])

    def test_a_name_that_belongs_to_a_registered_club_is_a_contradiction(self):
        # «أتالانتا» is ys:8524's own name, and the key names Real Avila
        verdict = self.T.check('أتالانتا', 'ميالبي', WRONG_KEY, self.reg)
        self.assertIs(verdict['ok'], False)
        self.assertEqual(verdict['reason'], 'name_belongs_to_another_club')
        self.assertIn('ys:8524', verdict['detail'])

    def test_a_spelling_the_registry_lacks_does_not_refuse_a_row(self):
        verdict = self.T.check('برمنجام سيتي', 'بريستول سيتي', '2026-12-12|15:00|ys:8462|ys:8658', self.reg)
        self.assertIsNone(verdict['ok'])

    def test_a_long_form_and_a_short_form_are_one_club(self):
        verdict = self.T.check('الأهلي المصري', 'بريميرو دي أجوستو', '2026-11-29|16:00|ys:101745|ys:101667', self.reg)
        self.assertIs(verdict['ok'], True)

    def test_a_key_in_another_id_space_is_not_checked(self):
        verdict = self.T.check('تشيلي', 'المغرب', '2026-11-30|15:30|h3aa82c0e|h94b11d17', self.reg)
        self.assertIsNone(verdict['ok'])
        self.assertEqual(verdict['reason'], 'id_space_h')


if __name__ == '__main__':
    unittest.main()
