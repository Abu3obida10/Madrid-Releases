"""A competition name on an h2h row comes from the clubs on it, never from the Latin label.

"Premier League" is England and Egypt both, and "Premiership" is Scotland, so the label cannot name the
competition. These assertions pin the rule the pass runs: the row's Latin name only says which league is
being talked about, and the name is written only when both clubs sit in that competition's own standings
table. A row whose clubs sit in no table, in two tables, or on a cup stays as it was, and every row the
pass names says which clubs and which table named it.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_h2h_ar as ar  # noqa: E402


def _detail(root, key, league_id, league_latin, home, away, season='2026/2027'):
    """One match_details file: the club's league id is the source's, the Arabic names are the clubs'."""
    doc = {'schema': 'match-details/2', 'match_key': key, 'home_ar': home, 'away_ar': away,
           'teams': {'home': {'season': season, 'league': {'id': league_id, 'name_latin': league_latin}},
                     'away': {'season': season, 'league': {'id': league_id, 'name_latin': league_latin}}}}
    name = key.replace('|', '_').replace(':', '_').replace(' ', '_') + '.json'
    with open(os.path.join(root, 'match_details', name), 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)


def _standings(root, competitions):
    with open(os.path.join(root, 'competition_standings.json'), 'w', encoding='utf-8') as f:
        json.dump({'competitions': competitions}, f, ensure_ascii=False)


def _table(*names):
    return {'tables': [{'rows': [{'rank': i + 1, 'name_ar': n} for i, n in enumerate(names)]}]}


ENGLISH = ['أرسنال', 'تشيلسي', 'ليفربول', 'إيفرتون']
EGYPTIAN = ['الأهلي', 'الزمالك', 'سموحة', 'البنك الأهلي']


class LeagueIdentity(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, 'match_details'))
        # two leagues carry the same Latin name; one more carries a name no table holds
        for i, (h, a) in enumerate([(ENGLISH[0], ENGLISH[1]), (ENGLISH[2], ENGLISH[3])]):
            _detail(self.root, '2026-11-29|01:%02d|ys:1|ys:2' % i, 47, 'Premier League', h, a)
        for i, (h, a) in enumerate([(EGYPTIAN[0], EGYPTIAN[1]), (EGYPTIAN[2], EGYPTIAN[3])]):
            _detail(self.root, '2026-11-29|02:%02d|ys:3|ys:4' % i, 519, 'Premier League', h, a)
        _detail(self.root, '2026-11-29|03:00|ys:5|ys:6', 999, 'Ligue Imaginaire', 'فريق أ', 'فريق ب')
        _standings(self.root, {
            'الدوري الإنجليزي': _table(*ENGLISH),
            'الدوري المصري': _table(*EGYPTIAN),
            'كأس الرابطة المصرية': _table(*EGYPTIAN),  # a cup table holds the same clubs as the league
        })
        self.leagues, self.tables = ar.load_league_identity(self.root)

    def tearDown(self):
        shutil.rmtree(self.root)

    def _row(self, latin, home, away, league_ar=None):
        return {'league_latin': latin, 'home_ar': home, 'away_ar': away, 'league_ar': league_ar}

    def test_a_null_row_is_named_when_both_clubs_sit_in_one_competitions_table(self):
        row = self._row('Premier League', 'أرسنال', 'تشيلسي')
        filled, corrected, _, _ = ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual(filled, 1)
        self.assertEqual(corrected, 0)
        self.assertEqual(row['league_ar'], 'الدوري الإنجليزي')
        self.assertEqual(row['league_ar_source'], 'clubs_in_league')
        self.assertIn('أرسنال', row['league_ar_evidence'])
        self.assertIn('الدوري الإنجليزي', row['league_ar_evidence'])

    def test_the_clubs_decide_which_league_a_shared_latin_name_means(self):
        row = self._row('Premier League', 'سموحة', 'البنك الأهلي')
        ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual(row['league_ar'], 'الدوري المصري')

    def test_a_row_whose_clubs_sit_in_no_table_stays_null(self):
        row = self._row('Premier League', 'فريق مجهول', 'فريق آخر')
        filled, corrected, _, _ = ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((filled, corrected), (0, 0))
        self.assertIsNone(row['league_ar'])

    def test_a_latin_name_no_table_holds_stays_null(self):
        row = self._row('Ligue Imaginaire', 'فريق أ', 'فريق ب')
        ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        self.assertIsNone(row['league_ar'])

    def test_a_cup_row_is_never_named_as_the_league_its_clubs_play_in(self):
        row = self._row('Cup Grp. A', 'الأهلي', 'الزمالك')
        ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        self.assertIsNone(row['league_ar'])

    def test_a_published_name_that_shares_its_identity_is_left_alone(self):
        row = self._row('Premier League', 'أرسنال', 'تشيلسي', league_ar='الدوري الإنجليزي الممتاز')
        filled, corrected, kept, _ = ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((filled, corrected), (0, 0))
        self.assertEqual(kept, 1)
        self.assertEqual(row['league_ar'], 'الدوري الإنجليزي الممتاز')

    def test_a_published_name_that_shares_no_identity_is_corrected_and_says_what_it_was(self):
        row = self._row('Premier League', 'سموحة', 'البنك الأهلي', league_ar='الدوري الإنجليزي الممتاز')
        _, corrected, _, _ = ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual(corrected, 1)
        self.assertEqual(row['league_ar'], 'الدوري المصري')
        self.assertEqual(row['league_ar_source'], 'clubs_in_league_corrected')
        self.assertIn('was الدوري الإنجليزي الممتاز', row['league_ar_evidence'])

    def test_a_league_and_its_league_cup_are_not_the_same_table(self):
        # the Egyptian league and the Egyptian League Cup hold the same clubs: the cup cannot name a row,
        # and the league is still reachable, so the row is named rather than dropped as ambiguous
        self.assertIn('الدوري المصري', self.tables)
        self.assertIn('كأس الرابطة المصرية', self.tables)
        self.assertTrue(ar._is_cup('كأس الرابطة المصرية'))
        self.assertFalse(ar._is_cup('الدوري المصري'))

    def test_two_names_for_one_competition_are_one_table(self):
        # the pipe label and the readable label are the same competition: one key, not two
        self.assertNotIn('الدوري الإنجليزي | الدرجة الأولى', self.tables)


class NoTree(unittest.TestCase):
    def test_a_tree_without_details_or_standings_yields_no_leagues(self):
        root = tempfile.mkdtemp()
        try:
            self.assertEqual(ar.load_league_identity(root), ({}, {}))
        finally:
            shutil.rmtree(root)


if __name__ == '__main__':
    unittest.main()
