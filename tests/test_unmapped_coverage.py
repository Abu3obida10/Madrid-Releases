import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import unmapped_coverage as U  # noqa: E402


def game(h, a, start, comp):
    return {'homeCompetitor': {'name': h}, 'awayCompetitor': {'name': a},
            'startTime': start, 'competitionDisplayName': comp}


class TestClassify(unittest.TestCase):
    def test_a_verified_pair_at_the_same_kickoff_is_a_name_variant(self):
        # the real one: our ديسكالديز is the listing's إنتر إسكالديس, same minute. The name scores 0.55, which is why
        # the pair is verified and written down instead of being left to a threshold.
        aliases = {U.key('خيتافي', 'ديسكالديز'): {
            'home_ar': 'خيتافي', 'away_ar': 'ديسكالديز', 'source_home_ar': 'خيتافي',
            'source_away_ar': 'إنتر إسكالديس', 'source_kickoff_utc': '2026-12-10T19:45:00+02:00',
            'verified_at': '2026-12-09'}}
        row = {'home_ar': 'خيتافي', 'away_ar': 'ديسكالديز', 'kickoff_utc': '2026-12-10T17:45:00+00:00',
               'competition_ar': 'دوري المؤتمر الأوروبي'}
        got = U.classify(row, [], aliases=aliases)
        self.assertEqual(got['coverage'], 'name_variant')
        self.assertEqual(got['source_away_ar'], 'إنتر إسكالديس')
        self.assertEqual(got['kickoff_delta_minutes'], 0)

    def test_a_verified_pair_at_another_hour_is_a_kickoff_disagreement_with_the_difference(self):
        # the real one: كوبر الخرطوم is seven hours after the kickoff we carry, and that is the publisher's problem,
        # not the matcher's naming one
        aliases = {U.key('كوبر', 'حي الوادي نيالا'): {
            'home_ar': 'كوبر', 'away_ar': 'حي الوادي نيالا', 'source_home_ar': 'كوبر الخرطوم',
            'source_away_ar': 'حي الوادي نيالا', 'source_kickoff_utc': '2026-12-10T20:00:00+02:00',
            'verified_at': '2026-12-09'}}
        row = {'home_ar': 'كوبر', 'away_ar': 'حي الوادي نيالا', 'kickoff_utc': '2026-12-10T13:00:00+00:00',
               'competition_ar': 'الدوري السوداني الممتاز'}
        got = U.classify(row, [], aliases=aliases)
        self.assertEqual(got['coverage'], 'kickoff_disagrees')
        self.assertEqual(got['kickoff_delta_minutes'], 300)

    def test_a_competition_the_listing_does_not_carry_is_the_sources_gap(self):
        row = {'home_ar': 'الحدود', 'away_ar': 'مصافي الجنوب', 'kickoff_utc': '2026-12-09T11:00:00+00:00',
               'competition_ar': 'الدوري العراقي الدرجة الأولى'}
        games = [game('صن داونز', 'سيخوخون يونايتد', '2026-12-09T19:30:00+02:00', 'الدوري الجنوب أفريقي')]
        got = U.classify(row, games, aliases={})
        self.assertEqual(got['coverage'], 'source_does_not_cover')
        self.assertIn('الدوري العراقي الدرجة الأولى', got['coverage_evidence'])

    def test_a_covered_competition_with_no_name_close_enough_is_not_called_coverage_gap(self):
        # a wrong "the source does not cover it" closes a real defect, so the competition has to be checked
        row = {'home_ar': 'كيوتو سانجا', 'away_ar': 'تشيبا', 'kickoff_utc': '2026-12-13T05:00:00+00:00',
               'competition_ar': 'الدوري الياباني الممتاز'}
        games = [game('كيوتو سانغا', 'جيف يونايتد إيتشيهارا', '2026-12-13T07:00:00+02:00', 'الدوري الياباني الممتاز')]
        got = U.classify(row, games, aliases={})
        self.assertNotEqual(got['coverage'], 'source_does_not_cover')
        self.assertEqual(got['source_away_ar'], 'جيف يونايتد إيتشيهارا')

    def test_a_name_close_enough_at_the_same_kickoff_is_a_variant_without_an_alias_entry(self):
        row = {'home_ar': 'هيرينفين', 'away_ar': 'جو أهيد إيجلز', 'kickoff_utc': '2026-12-12T17:45:00+00:00',
               'competition_ar': 'الدوري الهولندي'}
        games = [game('هيرنفين', 'غو أهيد إيغيلز', '2026-12-12T19:45:00+02:00', 'الدوري الهولندي')]
        self.assertEqual(U.classify(row, games, aliases={})['coverage'], 'name_variant')

    def test_an_inverted_listing_row_still_matches(self):
        row = {'home_ar': 'ماينتس', 'away_ar': 'كولن', 'kickoff_utc': '2026-12-19T14:30:00+00:00',
               'competition_ar': 'الدوري الألماني'}
        got = U.classify(row, [game('كولن', 'ماينز 05', '2026-12-19T16:30:00+02:00', 'الدوري الألماني')],
                         aliases={})
        self.assertNotEqual(got['coverage'], 'source_does_not_cover')

    def test_an_empty_listing_is_not_a_name_problem(self):
        row = {'home_ar': 'الحدود', 'away_ar': 'مصافي الجنوب', 'kickoff_utc': '2026-12-09T11:00:00+00:00',
               'competition_ar': 'الدوري العراقي الدرجة الأولى'}
        self.assertEqual(U.classify(row, [], aliases={})['coverage'], 'source_does_not_cover')


    def test_a_coverage_gap_carries_no_game_from_another_competition(self):
        # Owner 2026-12-09 (parent 07:32): the row published the nearest game's names, score and hour even when that
        # game played in another competition, so a reader saw «الحدود × مصافي الجنوب» beside «أندورا × ريال مايوركا»
        # and was invited to call the difference a naming problem.
        row = {'home_ar': 'الحدود', 'away_ar': 'مصافي الجنوب', 'kickoff_utc': '2026-12-09T11:00:00+00:00',
               'competition_ar': 'الدوري العراقي الدرجة الأولى'}
        games = [game('أندورا', 'ريال مايوركا', '2026-12-09T22:00:00+02:00', 'الدوري الإسباني')]
        got = U.classify(row, games, aliases={})
        self.assertEqual(got['coverage'], 'source_does_not_cover')
        for f in ('source_home_ar', 'source_away_ar', 'name_score', 'kickoff_delta_minutes', 'source_kickoff_utc'):
            self.assertNotIn(f, got)

    def test_the_shipped_evidence_file_loads_and_keys_on_the_pair(self):
        aliases = U.load_aliases()
        self.assertIn(U.key('خيتافي', 'ديسكالديز'), aliases)
        self.assertIn(U.key('كوبر', 'حي الوادي نيالا'), aliases)
        self.assertNotIn(U.key('الحدود', 'مصافي الجنوب'), aliases)   # a coverage gap is never an alias


    def test_a_generic_first_division_tail_does_not_make_a_league_covered(self):
        # the real one: the Iraqi first division came out "covered" because a listing row said درجة أولى
        row = {'home_ar': 'الحدود', 'away_ar': 'مصافي الجنوب', 'kickoff_utc': '2026-12-09T11:00:00+00:00',
               'competition_ar': 'الدوري العراقي الدرجة الأولى'}
        games = [game('أ', 'ب', '2026-12-09T15:00:00+02:00', 'درجة أولى'), game('ج', 'د', '2026-12-09T17:00:00+02:00',
                                                                            'الدوري السوداني')]
        self.assertEqual(U.classify(row, games, aliases={})['coverage'], 'source_does_not_cover')

    def test_a_longer_name_for_the_same_league_still_counts_as_covered(self):
        self.assertTrue(U.same_competition('الدوري النمساوي', 'الدوري النمساوي الممتاز'))
        self.assertTrue(U.same_competition('كأس ملك إسبانيا', 'كأس ملك إسبانيا - الدور 3'))
        self.assertFalse(U.same_competition('الدوري العراقي الدرجة الأولى', 'درجة أولى'))


if __name__ == '__main__':
    unittest.main()
