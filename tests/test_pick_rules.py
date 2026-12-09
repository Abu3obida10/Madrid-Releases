"""The four rules, each one exercised on its own.

On the 2026-12-08 sample every resolution came through `exact_window`, so the wider rules have no real sample:
these are the only evidence they work, and each test pins the fence that keeps the rule from matching anything.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import fixture_match as F  # noqa: E402

INDEX = F.competition_index()


def row(**kw):
    r = {'match_key': '2026-12-08|18:00|ys:1|ys:2', 'home_ar': 'ريال مدريد', 'away_ar': 'برشلونة',
         'competition_ar': 'الدوري الإسباني'}
    r.update(kw)
    return r


def game(gid, home, away, start, comp='الدوري الإسباني'):
    return {'id': gid, 'startTime': start, 'competitionDisplayName': comp,
            'homeCompetitor': {'name': home}, 'awayCompetitor': {'name': away}}


class TheWideWindowIsOneStepInsideTheWidenedDay(unittest.TestCase):
    def test_one_game_inside_forty_five_minutes_is_the_same_game_and_carries_the_difference(self):
        g, d = F.pick(row(), [game(7, 'ريال مدريد', 'برشلونة', '2026-12-08T18:30:00Z')], INDEX)
        self.assertEqual(g['id'], 7)
        self.assertEqual(d['matched_by'], 'widened_day')
        self.assertEqual(d['resolved_by'], 'window_45')
        self.assertEqual(d['kickoff_delta_minutes'], 30.0)

    def test_two_games_inside_the_wide_window_are_a_refusal_not_a_pick(self):
        games = [game(7, 'ريال مدريد', 'برشلونة', '2026-12-08T18:30:00Z'),
                 game(8, 'ريال مدريد', 'برشلونة', '2026-12-08T18:20:00Z')]
        g, d = F.pick(row(), games, INDEX)
        self.assertIsNone(g)
        self.assertEqual(d['state'], F.TIE_UNRESOLVED)


class TheCairoDayIsTheOtherStep(unittest.TestCase):
    def test_one_strong_game_two_hours_later_on_the_same_day_is_the_same_fixture(self):
        """A kickoff moves by hours when a source reads a local time as UTC; the day does not move with it."""
        g, d = F.pick(row(), [game(9, 'ريال مدريد', 'برشلونة', '2026-12-08T20:00:00Z')], INDEX)
        self.assertEqual(g['id'], 9)
        self.assertEqual(d['resolved_by'], 'same_cairo_day')
        self.assertEqual(d['kickoff_delta_minutes'], 120.0)

    def test_a_game_past_cairo_midnight_is_another_day_even_if_utc_says_same_day(self):
        """22:00Z on the 8th is 00:00 on the 9th in Cairo, and the owner's day is the one that decides."""
        g, d = F.pick(row(), [game(19, 'ريال مدريد', 'برشلونة', '2026-12-08T22:00:00Z')], INDEX)
        self.assertIsNone(g)

    def test_a_game_on_another_day_is_not_this_fixture(self):
        g, d = F.pick(row(), [game(10, 'ريال مدريد', 'برشلونة', '2026-12-09T18:00:00Z')], INDEX)
        self.assertIsNone(g)
        self.assertEqual(d['state'], F.NOT_FOUND)


class OneSideAtTheKickoffIsFenced(unittest.TestCase):
    def test_one_recognised_side_at_the_same_minute_resolves_and_says_which_side(self):
        """The other side has to stay recognisable as that club, spelled another way: «سيلتا بيجو» for «سيلتا فيغو»
        is 0.78 and is the same club, while a different club's name is a refusal."""
        g, d = F.pick(row(away_ar='سيلتا فيغو'),
                      [game(11, 'ريال مدريد', 'سيلتا بيجو', '2026-12-08T18:00:00Z')], INDEX)
        self.assertEqual(g['id'], 11)
        self.assertEqual(d['matched_by'], 'one_side_at_kickoff')
        self.assertEqual(d['matched_side'], 'home')

    def test_a_different_club_on_the_other_side_is_not_this_fixture(self):
        g, d = F.pick(row(away_ar='سيلتا فيغو'),
                      [game(18, 'ريال مدريد', 'يوفنتوس', '2026-12-08T18:00:00Z')], INDEX)
        self.assertIsNone(g)

    def test_the_away_side_carries_it_too(self):
        """A fixture is as often recognised by its away club: «سيلتا بيجو» for «سيلتا فيغو» on the home side misses
        while the away name matches exactly, and a rule that only credits the home side never fires. (This test
        used «الحسين الأردني» / «الحسين إربد»; that pair is documented in data/club_aliases_365.json now, so it
        resolves at the exact window instead - see tests/test_club_alias_365.py.)"""
        g, d = F.pick(row(home_ar='سيلتا فيغو', away_ar='ريال مدريد'),
                      [game(17, 'سيلتا بيجو', 'ريال مدريد', '2026-12-08T18:00:00Z')], INDEX)
        self.assertEqual(g['id'], 17)
        self.assertEqual(d['matched_side'], 'away')
        self.assertLess(d['other_side_score'], F.NAME_MIN)

    def test_the_same_one_sided_game_is_accepted_when_the_competition_disagrees(self):
        """Case (a) again, through the one-side rule: one club at the minute, the other recognisable, and another
        competition on the label - accepted, with the difference written on the decision."""
        g, d = F.pick(row(away_ar='سيلتا فيغو'),
                      [game(12, 'ريال مدريد', 'سيلتا بيجو', '2026-12-08T18:00:00Z',
                            comp='الدوري الإيطالي')], INDEX)
        self.assertEqual(g['id'], 12)
        self.assertEqual(d['matched_by'], 'one_side_at_kickoff')
        self.assertIn('competition_differs', d)

    def test_a_minute_later_one_side_alone_is_not_enough(self):
        g, d = F.pick(row(), [game(13, 'ريال مدريد', 'فريق مجهول تماما', '2026-12-08T18:01:00Z')], INDEX)
        self.assertIsNone(g)


class TheCompetitionGateIsARefusal(unittest.TestCase):
    def test_a_game_in_another_competition_is_accepted_and_says_so(self):
        """Case (a) of the owner's four (2026-12-09): one candidate, both names, the same minute, another
        competition - the row is the fixture and the difference is written on it. A club cannot play twice in one
        minute, so the label is supporting evidence, not a veto."""
        g, d = F.pick(row(), [game(14, 'ريال مدريد', 'برشلونة', '2026-12-08T18:00:00Z',
                                   comp='الدوري الإيطالي')], INDEX)
        self.assertEqual(g['id'], 14)
        self.assertEqual(d['state'], F.RESOLVED)
        self.assertEqual(d['competition_differs']['theirs'], 'الدوري الإيطالي')

    def test_two_labels_of_one_competition_resolve_and_record_it(self):
        g, d = F.pick(row(competition_ar='دوري الدرجة الأولى الإنجليزي',
                          home_ar='ليستر سيتي', away_ar='بلاكبيرن'),
                      [game(15, 'ليستر سيتي', 'بلاكبيرن', '2026-12-08T18:00:00Z', comp='تشامبيونشيب')], INDEX)
        self.assertEqual(g['id'], 15)
        self.assertEqual(d['competition_label_resolved'],
                         {'ours': 'دوري الدرجة الأولى الإنجليزي', 'theirs': 'تشامبيونشيب'})

    def test_without_the_registry_no_gate_is_applied(self):
        g, d = F.pick(row(), [game(16, 'ريال مدريد', 'برشلونة', '2026-12-08T18:00:00Z',
                                   comp='الدوري الإيطالي')], None)
        self.assertEqual(g['id'], 16)

class AClubParticleIsNotAnotherClub(unittest.TestCase):
    """Owner 2026-12-09: «كوفنتري» and «كوفنتري سيتي» are one club; «الأهلي» and «الأهلي بنغازي» are two. The
    extra word decides which, and only a written list of club particles may be the extra word."""

    def test_a_particle_extra_word_is_the_same_club(self):
        self.assertEqual(F.token_subset('كوفنتري', 'كوفنتري سيتي'), (True, ['سيتي']))

    def test_a_place_extra_word_is_a_different_club(self):
        ok, extra = F.token_subset('الأهلي', 'الأهلي بنغازي')
        self.assertFalse(ok)
        self.assertEqual(extra, ['بنغازي'])

    def test_the_away_side_is_decided_too(self):
        """The bug this pins: only the home pair was checked, so a home name that matched exactly hid the away
        name that needed the particle rule."""
        g, d = F.pick(row(home_ar='مانشستر يونايتد', away_ar='كوفنتري',
                          competition_ar='الدوري الإنجليزي'),
                      [game(21, 'مانشستر يونايتد', 'كوفنتري سيتي', '2026-12-08T21:00:00Z',
                            comp='الدوري الإنجليزي')], INDEX)
        self.assertEqual(g['id'], 21)
        self.assertEqual(d['matched_by'], 'name_token_subset')
        self.assertEqual(d['extra_words'], ['سيتي'])

    def test_a_place_word_never_enters_by_the_particle_rule(self):
        g, d = F.pick(row(home_ar='الأهلي', away_ar='الاتحاد', competition_ar='الدوري الليبي'),
                      [game(22, 'الأهلي بنغازي', 'الاتحاد', '2026-12-08T21:00:00Z', comp='الدوري الليبي')], INDEX)
        self.assertIsNone(g)


if __name__ == '__main__':
    unittest.main()
