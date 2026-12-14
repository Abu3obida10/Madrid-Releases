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
ITALIAN = ['إنتر', 'ميلان', 'يوفنتوس', 'روما']


class LeagueIdentity(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        os.makedirs(os.path.join(self.root, 'match_details'))
        # two leagues carry the same Latin name; one more carries a name no table holds
        for i, (h, a) in enumerate([(ENGLISH[0], ENGLISH[1]), (ENGLISH[2], ENGLISH[3])]):
            _detail(self.root, '2026-11-29|01:%02d|ys:1|ys:2' % i, 47, 'Premier League', h, a)
        for i, (h, a) in enumerate([(EGYPTIAN[0], EGYPTIAN[1]), (EGYPTIAN[2], EGYPTIAN[3])]):
            _detail(self.root, '2026-11-29|02:%02d|ys:3|ys:4' % i, 519, 'Premier League', h, a)
        _detail(self.root, '2026-11-29|03:00|ys:5|ys:6', 999, 'Ligue Imaginaire', 'فريق أ', 'فريق ب')
        _detail(self.root, '2026-11-29|04:00|ys:7|ys:8', 9001, 'Club Friendlies', ENGLISH[0], ENGLISH[2])
        _detail(self.root, '2026-11-29|05:00|ys:9|ys:10', 9002, 'FA Cup', ENGLISH[0], ENGLISH[1])
        for i, (h, a) in enumerate([(ITALIAN[0], ITALIAN[1]), (ITALIAN[2], ITALIAN[3])]):
            _detail(self.root, '2026-11-29|06:%02d|ys:11|ys:12' % i, 55, 'Serie A', h, a)
        _detail(self.root, '2026-11-29|07:00|ys:13|ys:14', 268, 'Serie A', 'غريميو', 'بالميراس')
        _standings(self.root, {
            'الدوري الإنجليزي': _table(*ENGLISH),
            'الدوري المصري': _table(*EGYPTIAN),
            'كأس الرابطة المصرية': _table(*EGYPTIAN),  # a cup table holds the same clubs as the league
            'الدوري الإيطالي': _table(*ITALIAN),
        })
        self.leagues, self.tables = ar.load_league_identity(self.root)

    def tearDown(self):
        shutil.rmtree(self.root)

    def _row(self, latin, home, away, league_ar=None):
        return {'league_latin': latin, 'home_ar': home, 'away_ar': away, 'league_ar': league_ar}

    def test_a_null_row_is_named_when_both_clubs_sit_in_one_competitions_table(self):
        row = self._row('Premier League', 'أرسنال', 'تشيلسي')
        filled, corrected, _, _, _ = ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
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
        filled, corrected, _, _, _ = ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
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
        filled, corrected, kept, _, _ = ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((filled, corrected), (0, 0))
        self.assertEqual(kept, 1)
        self.assertEqual(row['league_ar'], 'الدوري الإنجليزي الممتاز')

    def test_a_wrong_sibling_name_is_corrected_when_the_clubs_prove_one_of_the_family(self):
        # "Premier League" is England and Egypt: the published English name on an Egyptian row is corrected to
        # the Egyptian competition the clubs sit in, because that competition is one of the name's own family
        row = self._row('Premier League', 'سموحة', 'البنك الأهلي', league_ar='الدوري الإنجليزي الممتاز')
        _, corrected, _, _, dropped = ar.apply_league_identity(
            [{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((corrected, dropped), (1, 0))
        self.assertEqual(row['league_ar'], 'الدوري المصري')
        self.assertEqual(row['league_ar_source'], 'clubs_in_league_corrected')
        self.assertIn('was الدوري الإنجليزي الممتاز', row['league_ar_evidence'])

    def test_a_wrong_sibling_name_is_dropped_when_the_clubs_prove_a_competition_outside_the_family(self):
        # a Brazilian Serie A row published as the Italian one: "Serie A" is two leagues, and neither the
        # published name nor the row's own family holds the competition the clubs prove. No name, not a lie.
        row = self._row('Serie A', 'سموحة', 'البنك الأهلي', league_ar='الدوري الإيطالي')
        _, corrected, _, _, dropped = ar.apply_league_identity(
            [{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((corrected, dropped), (0, 1))
        self.assertIsNone(row['league_ar'])
        self.assertEqual(row['league_ar_source'], 'dropped_shared_latin_name')
        lost = row['league_ar_dropped']
        self.assertEqual(lost['was'], 'الدوري الإيطالي')
        self.assertEqual(lost['competition'], 'الدوري المصري')
        self.assertEqual(lost['clubs'], ['سموحة', 'البنك الأهلي'])
        self.assertIn('carried by 2 leagues', lost['reason'])

    def test_a_dropped_row_is_not_named_on_a_later_run(self):
        row = self._row('Serie A', 'سموحة', 'البنك الأهلي', league_ar='الدوري الإيطالي')
        ar.apply_league_identity([{'matches': [row]}], self.leagues, self.tables)
        filled, _, _, _, dropped = ar.apply_league_identity(
            [{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((filled, dropped), (0, 0))
        self.assertIsNone(row['league_ar'])

    def test_a_name_that_names_the_competition_the_clubs_prove_is_kept(self):
        row = self._row('Premier League', 'سموحة', 'البنك الأهلي', league_ar='الدوري المصري')
        _, _, kept, _, dropped = ar.apply_league_identity(
            [{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((kept, dropped), (1, 0))
        self.assertEqual(row['league_ar'], 'الدوري المصري')

    def test_a_friendly_keeps_its_name_even_though_its_clubs_sit_in_a_league_table(self):
        # "Club Friendlies" belongs to one league only: the clubs sit in a league table because that is
        # where their league is, not because the match is a league match. That is not evidence about the name.
        row = self._row('Club Friendlies', 'أرسنال', 'تشيلسي', league_ar='ودية الأندية')
        _, _, kept, _, dropped = ar.apply_league_identity(
            [{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((kept, dropped), (1, 0))
        self.assertEqual(row['league_ar'], 'ودية الأندية')

    def test_a_cup_keeps_its_name_even_though_its_clubs_sit_in_a_league_table(self):
        row = self._row('FA Cup', 'أرسنال', 'تشيلسي', league_ar='كأس الاتحاد الإنجليزي')
        _, _, kept, _, dropped = ar.apply_league_identity(
            [{'matches': [row]}], self.leagues, self.tables)
        self.assertEqual((kept, dropped), (1, 0))
        self.assertEqual(row['league_ar'], 'كأس الاتحاد الإنجليزي')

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
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        try:
            self.assertEqual(ar.load_league_identity(root), ({}, {}))
        finally:
            shutil.rmtree(root)


if __name__ == '__main__':
    unittest.main()
