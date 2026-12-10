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

    def test_the_real_club_is_not_accepted_by_containment_any_more(self):
        """«الأهلي المصري» carries «مصري» and the source writes «الأهلي». The name is not the same name end to
        end, so the guard does not accept it; the map is what says the two are one club, and it does."""
        import json
        v = guard.judge('الأهلي المصري', AHLY)
        self.assertEqual(v['decision'], guard.NEEDS_MAP)
        with open(os.path.join(HERE, '..', 'data', 'ss_aliases.json'), encoding='utf-8') as fh:
            self.assertEqual(json.load(fh).get('الأهلي المصري'), [6910])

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
    """A qualifier is identity. The «المؤهل جزء من هوية المسابقة مش زينة»."""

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


def levelled(tid, en, ar, gender=None, sport='Football'):
    e = team(tid, en, ar)
    if gender:
        e['gender'] = gender
    if sport:
        e['sport'] = {'name': sport}
    return e


class LevelIsPartOfWhichTeamThisIs(unittest.TestCase):
    """Measured 2026-12-10 over the 82 clubs the resolver searched: the guard kept a youth, reserve or women's
    side of the right club for 61 of them, and the resolver then read the next fixtures of the first two ids.
    A sheet from one of those is another team's players on a senior men's card."""

    def test_a_youth_side_of_the_right_club_is_refused(self):
        v = guard.judge('ألكمار', levelled(490270, 'AZ Alkmaar U20 .', 'إيه زد ألكمار تحت 20'))
        self.assertEqual(v['decision'], guard.LEVEL_MISMATCH)

    def test_a_reserve_side_is_refused(self):
        v = guard.judge('ديسكالديز', levelled(299420, "Inter Club d'Escaldes B", 'إنتر ديسكالديز ب'))
        self.assertEqual(v['decision'], guard.LEVEL_MISMATCH)

    def test_a_womens_side_is_refused_by_the_gender_the_source_states(self):
        """VV Alkmaar's name carries no marker at all; the source's own gender field is the only thing that
        separates it from the men's club."""
        v = guard.judge('ألكمار', levelled(264288, 'VV Alkmaar', 'ألكمار', gender='F'))
        self.assertEqual(v['decision'], guard.LEVEL_MISMATCH)
        self.assertIn('female', v['why'])

    def test_another_sport_is_refused(self):
        v = guard.judge('اوروس', levelled(199220, 'Team Eurosped', 'تيم اوروسبيد', gender='F',
                                          sport='Volleyball'))
        self.assertEqual(v['decision'], guard.LEVEL_MISMATCH)

    def test_our_youth_team_does_not_take_the_senior_one(self):
        """The reverse direction: a fixture of إسبانيا تحت 17 must not take the senior Spain."""
        v = guard.judge('إسبانيا تحت 17', levelled(22479, 'Spain', 'إسبانيا'))
        self.assertEqual(v['decision'], guard.LEVEL_MISMATCH)

    def test_a_senior_club_called_shabab_is_not_a_youth_marker(self):
        """«شباب» and «ناشئين» are club names in Arabic, not level markers: الشباب and شباب الأردن are senior
        sides. A marker that fires on a healthy name is worse than no marker."""
        self.assertIsNone(guard.level_of('الشباب'))
        self.assertIsNone(guard.level_of('شباب الأردن'))
        self.assertEqual(guard.level_of('الأهلي تحت 19'), 'u19')

    def test_the_senior_side_still_passes(self):
        self.assertEqual(guard.judge('أتالانتا', levelled(2686, 'Atalanta', 'أتالانتا'))['decision'],
                         guard.ACCEPT)


class TheTwoClubsTheSearchCouldNotName(unittest.TestCase):
    """ألكمار and نيقوسيا came back with a women's side and two city rivals and never with the men's club the
    fixture is about. Both ids were read from the source on 2026-12-10 and the map carries them."""

    def test_the_map_carries_the_senior_ids(self):
        import json
        path = os.path.join(HERE, '..', 'data', 'ss_aliases.json')
        with open(path, encoding='utf-8') as fh:
            alias = json.load(fh)
        self.assertEqual(alias.get('ألكمار'), [2950])
        self.assertEqual(alias.get('نيقوسيا'), [3395])


class ANameInsideANameIsNotTheSameName(unittest.TestCase):
    """Containment accepted a different club three times on the 2026-12-10 run, and the fixtures' own 365 pages
    name the clubs those fixtures are about: Celtic-FC, FK-Jablonec, Red-Bull-Salzburg."""

    def test_a_shared_word_is_not_a_match(self):
        for our, cand in (('سيلتك', team(1272670, 'Lajee Celtic', 'لاجئ سيلتك')),
                          ('يابلونك', team(260852, 'Sfk Prenaks Jablonec', 'إس إف كيه بريناكس يابلونك')),
                          ('سالزبورج', team(43074, 'Austria Salzburg', 'إس في النّمسا سالزبورج'))):
            self.assertEqual(guard.judge(our, cand)['decision'], guard.NEEDS_MAP, our)

    def test_a_name_that_carries_a_word_the_source_does_not_write_is_a_map_entry(self):
        """دينامو زغرب against «دينامو»: one club, two lengths. The guard does not guess, the map says so."""
        import json
        with open(os.path.join(HERE, '..', 'data', 'ss_aliases.json'), encoding='utf-8') as fh:
            alias = json.load(fh)
        self.assertEqual(alias.get('دينامو زغرب'), [2032])
        self.assertEqual(alias.get('باير ليفركوزن'), [2681])
        self.assertEqual(alias.get('سيلتك'), [2352])
        self.assertEqual(alias.get('ليفسكي'), [3273])


class TwoClubsAnsweringToOneName(unittest.TestCase):
    """Measured 2026-12-10: 11 of the 82 names keep more than one club, and the right one is among them for 10.
    The resolver used to take the first two ids it kept; now the ambiguity is recorded and the map decides."""

    LYON = team(1649, 'Olympique Lyonnais', 'ليون')
    LEON = team(36534, 'Club León', 'ليون')
    BOURNEMOUTH_A = team(60, 'Bournemouth', 'بورنموث')
    BOURNEMOUTH_B = team(57911, 'Bournemouth', 'بورنموث')

    def test_two_clubs_are_recorded_not_chosen(self):
        ids, clubs = guard.pick_accepted('ليون', [self.LYON, self.LEON])
        self.assertEqual(ids, [])
        self.assertEqual(len(clubs), 2)

    def test_one_club_listed_twice_is_one_answer(self):
        ids, clubs = guard.pick_accepted('بورنموث', [self.BOURNEMOUTH_A, self.BOURNEMOUTH_B])
        self.assertEqual(sorted(ids), [60, 57911])
        self.assertEqual(clubs, [])

    def test_the_map_carries_the_eight_the_fixture_pages_name(self):
        import json
        with open(os.path.join(HERE, '..', 'data', 'ss_aliases.json'), encoding='utf-8') as fh:
            alias = json.load(fh)
        for name, tid in (('إيبيريا', 116312), ('باناثينايكوس', 3248), ('بوراك', 5235), ('بورنموث', 60),
                          ('ليون', 1649), ('موناكو', 1653), ('ميلان', 2692), ('يوفنتوس', 2687)):
            self.assertEqual(alias.get(name), [tid], name)

    def test_the_two_with_no_page_are_left_empty(self):
        """بئر السبع and بافوس have no 365 page in our own data, so nothing names which of the two clubs it is.
        Empty and recorded beats a pick by order."""
        import json
        with open(os.path.join(HERE, '..', 'data', 'ss_aliases.json'), encoding='utf-8') as fh:
            alias = json.load(fh)
        self.assertNotIn('بئر السبع', alias)
        self.assertNotIn('بافوس', alias)


class Normalisation(unittest.TestCase):
    def test_articles_and_diacritics_go(self):
        self.assertEqual(guard.normalise('الأَهْلِي'), guard.normalise('الاهلي'))

    def test_the_bank_does_not_contain_our_name(self):
        self.assertFalse(guard._contains(guard.normalise('البنك الأهلي'), guard.normalise('الأهلي المصري')))


if __name__ == '__main__':
    unittest.main()
