import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import backfill_scores as B  # noqa: E402


def row(comp, home='العين', away='حتا'):
    return {'match_key': '2026-12-12|12:45|ys:1|ys:2', 'kickoff_utc': '2026-12-12T12:45:00Z',
            'date': '2026-12-12', 'home_ar': home, 'away_ar': away, 'competition_ar': comp}


def game(comp, home='العين', away='حتا'):
    return {'id': 99, 'startTime': '2026-12-12T14:45:00+02:00', 'statusText': 'لم تبدأ',
            'homeCompetitor': {'name': home, 'id': 11}, 'awayCompetitor': {'name': away, 'id': 12},
            'competitionDisplayName': comp}


class TestCompetitionIsNotAVeto(unittest.TestCase):
    def test_two_clubs_at_one_minute_are_the_match_even_when_the_competition_label_differs(self):
        # owner 2026-12-09 02:18 Cairo (parent): no two clubs play each other twice in the same minute in two
        # competitions, so a label that disagrees is a naming difference, not a contradiction
        g, why, ev = B.pick_game(row('الدوري الإماراتي'), [game('دوري تجريبي تماما')], {})
        self.assertIsNotNone(g, why)
        self.assertTrue(ev['competition_differs'])

    def test_a_label_pair_read_in_the_listing_is_one_competition(self):
        # the real one: the centre writes الدوري الإماراتي, 365 writes دوري أدنوك للمحترفين
        ok, note = B.competition_agrees('الدوري الإماراتي', 'دوري أدنوك للمحترفين')
        self.assertTrue(ok, note)
        self.assertIn('alias', note)
        ok, _ = B.competition_agrees('دوري الدرجة الأولى الإنجليزي', 'تشامبيونشيب')
        self.assertTrue(ok)

    def test_a_fixture_whose_label_is_only_an_alias_is_mapped_and_marked_agreed(self):
        g, why, ev = B.pick_game(row('الدوري الإماراتي'), [game('دوري أدنوك للمحترفين')], {})
        self.assertIsNotNone(g, why)
        self.assertFalse(ev['competition_differs'])

    def test_an_unrelated_label_is_still_recorded_as_a_disagreement(self):
        ok, note = B.competition_agrees('الدوري الإماراتي', 'كأس الرابطة الإنجليزية')
        self.assertFalse(ok, note)


if __name__ == '__main__':
    unittest.main()
