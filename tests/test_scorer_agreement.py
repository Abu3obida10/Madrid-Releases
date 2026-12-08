"""Owner 2026-12-08 (parent): two sources naming the same goal is the agreement the label two_source_agree exists
for, and merge_row only ever wrote it when the file could not name the goal at all. The published lane carried 1108
goals, 753 single_source_filgoal_only and 355 single_source_ysscores, and not one two_source_agree - the label was
unreachable in the ordinary case where both sources print the name. These tests pin the rule: same side, same name,
a minute either way is agreement; a same-minute match under another spelling is not.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_scorers as B


def row(scorers, final=(1, 0)):
    return {'match_key': '2026-12-08|15:00|ys:1|ys:2', 'scorers': scorers, 'final_score': list(final),
            'home_name_ar': 'الأول', 'away_name_ar': 'التاني', 'competition': 'دوري',
            'date': '2026-12-08', 'kickoff_utc': '2026-12-08T15:00:00Z'}


def goal(player, side='home', minute=20, type_='normal'):
    return {'player': player, 'side': side, 'minute': minute, 'type': type_, 'photo': None, 'assist': None}


class Agreement(unittest.TestCase):
    def test_both_sources_naming_the_same_goal_is_two_source_agree(self):
        out, _ = B.merge_row(
            row([{'player_name_ar': 'أحمد', 'side': 'home', 'minute': 20, 'type': 'normal',
                  'state': 'single_source_filgoal_only'}]),
            [goal('أحمد', minute=21)])
        self.assertEqual(len(out['scorers']), 1)
        self.assertEqual(out['scorers'][0]['state'], 'two_source_agree')

    def test_the_minute_the_sources_disagree_on_does_not_add_a_second_row(self):
        out, _ = B.merge_row(
            row([{'player_name_ar': 'أحمد', 'side': 'home', 'minute': 20, 'type': 'normal',
                  'state': 'single_source_filgoal_only'}]),
            [goal('أحمد', minute=19)])
        self.assertEqual(len(out['scorers']), 1)

    def test_a_same_minute_match_under_another_spelling_is_not_an_agreement(self):
        out, _ = B.merge_row(
            row([{'player_name_ar': 'أحمد', 'side': 'home', 'minute': 20, 'type': 'normal',
                  'state': 'single_source_filgoal_only'}]),
            [goal('Ahmed Mohamed', minute=20)])
        self.assertEqual(len(out['scorers']), 1)
        self.assertEqual(out['scorers'][0]['state'], 'single_source_filgoal_only')

    def test_a_goal_only_one_source_names_keeps_that_source(self):
        out, _ = B.merge_row(
            row([{'player_name_ar': 'أحمد', 'side': 'home', 'minute': 20, 'type': 'normal',
                  'state': 'single_source_filgoal_only'}]),
            [goal('سامي', minute=70)])
        states = sorted(e.get('state') for e in out['scorers'])
        self.assertEqual(states, ['single_source_filgoal_only', 'single_source_ysscores'])

    def test_a_nameless_file_entry_named_by_the_page_is_an_agreement(self):
        out, _ = B.merge_row(
            row([{'player_name_ar': None, 'side': 'home', 'minute': 20, 'type': 'normal',
                  'state': 'single_source_filgoal_only'}]),
            [goal('أحمد', minute=20)])
        self.assertEqual(len(out['scorers']), 1)
        self.assertEqual(out['scorers'][0]['player_name_ar'], 'أحمد')
        self.assertEqual(out['scorers'][0]['state'], 'two_source_agree')


class NeedsWork(unittest.TestCase):
    """Owner 2026-12-08 (parent): the lane runs with --skip-done, and needs_work said a parsed, fully named row that
    agrees with its score needs nothing - so its goals never met the other source and kept a single_source state for
    ever. 1087 of 1108 published goals sat single_source."""

    def _r(self, state, final=(1, 0)):
        r = row([{'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal', 'state': state}], final)
        r['scorers_state'] = 'parsed'
        return r

    def test_a_filgoal_only_goal_is_still_work(self):
        self.assertTrue(B.needs_work(self._r('single_source_filgoal_only')))

    def test_a_confirmed_goal_is_not_work(self):
        self.assertFalse(B.needs_work(self._r('two_source_agree')))

    def test_an_ys_only_goal_is_not_work_because_the_merge_only_reads_the_ys_page(self):
        self.assertFalse(B.needs_work(self._r('single_source_ysscores')))

    def test_a_count_that_disagrees_is_still_work(self):
        self.assertTrue(B.needs_work(self._r('two_source_agree', final=(2, 0))))


if __name__ == '__main__':
    unittest.main()
