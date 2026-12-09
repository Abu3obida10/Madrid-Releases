"""The SofaScore name guard, on the clubs that actually went wrong.

Every candidate below is a real search result recorded 2026-12-10: the id, the English name and the source's own
Arabic are copied from /search/teams, not written by hand.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts', 'lineups_lane'))
import ss_name_guard as guard  # noqa: E402


def team(tid, en, ar):
    e = {'id': tid, 'name': en}
    if ar is not None:
        e['fieldTranslations'] = {'nameTranslation': {'ar': ar}}
    return e


BANK = team(266626, 'National Bank of Egypt', 'البنك الأهلي')
AHLY = team(6910, 'Al Ahly FC', 'الأهلي')
MAHALLA = team(58319, 'Ghazl El Mahalla FC', 'غزل المحلة')
GENT = team(2903, 'KAA Gent', 'كيه أي أي جنت')
INTER_U19 = team(1120242, 'Inter Milano U19', 'إ. 19')
AZ = team(2950, 'AZ Alkmaar', 'أ.ز')
BILBAO_3X3 = team(1092678, 'Athletic Bilbao 3x3 U13', 'أ. 13')
ATHLETIC = team(2825, 'Athletic Club', 'أتلتيك بيلباو')
NICOSIA = team(3395, 'Omonia Nicosia', 'أومونيا')


class TheClubThatStartedThis(unittest.TestCase):
    def test_the_search_hit_is_not_our_club(self):
        v = guard.judge('الأهلي المصري', BANK)
        self.assertNotEqual(v['decision'], guard.ACCEPT)
        self.assertEqual(v['id'], 266626)

    def test_the_real_club_is_accepted(self):
        self.assertEqual(guard.judge('الأهلي المصري', AHLY)['decision'], guard.ACCEPT)

    def test_a_club_that_is_its_own_name_is_accepted(self):
        self.assertEqual(guard.judge('غزل المحلة', MAHALLA)['decision'], guard.ACCEPT)

    def test_a_spelling_variant_is_not_accepted_and_not_thrown_away(self):
        """جينت / «كيه أي أي جنت» is the right club. The guard may not accept it and may not call it absent."""
        v = guard.judge('جينت', GENT)
        self.assertEqual(v['decision'], guard.NEEDS_MAP)
        self.assertEqual(v['id'], 2903)

    def test_a_youth_side_and_a_reserve_side_are_not_accepted(self):
        for our, cand in (('إنتر ميلان', INTER_U19), ('زد', AZ), ('أتلتيك بلباو', BILBAO_3X3)):
            self.assertNotEqual(guard.judge(our, cand)['decision'], guard.ACCEPT, our)

    def test_the_right_club_still_passes_when_the_name_is_longer(self):
        self.assertEqual(guard.judge('أتلتيك بلباو', ATHLETIC)['decision'], guard.ACCEPT)

    def test_a_city_name_gets_nothing(self):
        self.assertNotEqual(guard.judge('نيقوسيا', NICOSIA)['decision'], guard.ACCEPT)

    def test_no_candidate_is_not_a_wrong_club(self):
        v = guard.judge('فيسوا بووتسك', None)
        self.assertEqual(v['decision'], guard.NO_CANDIDATE)
        self.assertIsNone(v['id'])

    def test_a_candidate_without_arabic_is_not_accepted(self):
        v = guard.judge('زد', team(373168, 'ZED FC', None))
        self.assertEqual(v['decision'], guard.NO_CANDIDATE)
        self.assertIn('no Arabic', v['why'])


class TheTwoEmptyResults(unittest.TestCase):
    def test_refused_clubs_are_not_the_source_saying_it_has_none(self):
        self.assertEqual(guard.classify_miss(True, [BANK]), guard.NO_MATCH_OTHER_CLUB)
        self.assertNotEqual(guard.classify_miss(True, [BANK]), guard.NO_MATCH_SEARCHED)

    def test_a_search_that_came_back_empty(self):
        self.assertEqual(guard.classify_miss(True, []), guard.NO_MATCH_SEARCHED)

    def test_a_search_that_never_ran_is_not_an_answer(self):
        self.assertIsNone(guard.classify_miss(False, []))


class TheDivisionQualifier(unittest.TestCase):
    """A qualifier is identity. The owner 2026-12-10: «المؤهل جزء من هوية المسابقة مش زينة»."""

    def test_an_unqualified_name_is_the_top_division(self):
        self.assertTrue(guard.same_division('الدوري المصري', 'الدوري المصري الممتاز'))

    def test_the_second_division_is_not_the_premier_league(self):
        self.assertFalse(guard.same_division('الدوري المصري', 'الدوري المصري الدرجة الثانية (أ)'))

    def test_a_qualifier_against_nothing_is_not_a_match(self):
        self.assertFalse(guard.same_division('دوري الدرجة الأولى الإنجليزي', 'دوري البطولة الإنجليزية'))

    def test_judge_accepts_the_premier_league(self):
        t = team(808, 'Egyptian Premier League', 'الدوري المصري الممتاز')
        self.assertEqual(guard.judge('الدوري المصري', t)['decision'], guard.ACCEPT)

    def test_a_word_moved_is_still_the_same_competition(self):
        t = team(25360, 'Iraqi Premier League', 'الدوري الممتاز العراقي')
        self.assertEqual(guard.judge('الدوري العراقي', t)['decision'], guard.ACCEPT)

    def test_a_basketball_league_is_not_a_football_one(self):
        t = team(32628, 'Egyptian Basketball PL', 'الدوري الممتاز لكرة السلة المصري')
        v = guard.judge('الدوري المصري', t)
        self.assertEqual(v['decision'], guard.NEEDS_MAP)
        self.assertIn('sport', v['why'])

    def test_judge_refuses_the_second_division(self):
        t = team(10536, 'Egyptian Second Division A', 'الدوري المصري الدرجة الثانية (أ)')
        v = guard.judge('الدوري المصري', t)
        self.assertEqual(v['decision'], guard.NEEDS_MAP)
        self.assertIn('division', v['why'])


class Normalisation(unittest.TestCase):
    def test_articles_and_diacritics_go(self):
        self.assertEqual(guard.normalise('الأَهْلِي'), guard.normalise('الاهلي'))

    def test_the_bank_does_not_contain_our_name(self):
        self.assertFalse(guard._contains(guard.normalise('البنك الأهلي'), guard.normalise('الأهلي المصري')))


if __name__ == '__main__':
    unittest.main()
