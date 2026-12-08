"""Absence has to say which absence it is: a fixture nobody can read is not the same as a list we are short of.

Owner 2026-12-08 (parent): five finished rows carried a result, no goal list and no reason, so they counted as
`missing` - the debt word - when no FilGoal page exists for the fixture at all. The lane now writes the reason on
the row with the date it was established, and the centre turns a written reason into `not_recorded`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as C  # noqa: E402
import build_match_scorers as S  # noqa: E402


def finished(key='2026-12-08|11:00|ys:1|ys:2', score=(1, 0), scorers=None, **extra):
    row = {'match_key': key, 'status': 'finished', 'final_score': list(score), 'scorers': scorers}
    row.update(extra)
    return row


class NoPageIsAReason(unittest.TestCase):
    def test_a_finished_row_with_no_page_gets_the_reason_and_the_date(self):
        rows = [finished()]
        marked = S.mark_no_page(rows, page_keys=set(), at_utc='2026-12-08T14:16:14Z')
        self.assertEqual(marked, 1)
        self.assertEqual(rows[0]['scorers_state'], 'no_filgoal_page')
        self.assertEqual(rows[0]['no_filgoal_page']['read_at_utc'], '2026-12-08T14:16:14Z')
        self.assertIn('no FilGoal match page', rows[0]['no_filgoal_page']['reason'])

    def test_a_row_whose_fixture_has_a_page_is_left_for_the_reader(self):
        rows = [finished()]
        self.assertEqual(S.mark_no_page(rows, page_keys={rows[0]['match_key']}), 0)
        self.assertNotIn('scorers_state', rows[0])

    def test_a_row_that_names_its_goals_is_never_marked(self):
        rows = [finished(scorers=[{'player_name_ar': 'أحمد', 'side': 'home', 'minute': 20}])]
        self.assertEqual(S.mark_no_page(rows, page_keys=set()), 0)

    def test_a_row_with_no_score_to_explain_is_left_alone(self):
        rows = [finished(score=(0, 0))]
        self.assertEqual(S.mark_no_page(rows, page_keys=set()), 0)


class AReadPageIsWorkWeCanDo(unittest.TestCase):
    GOALS = [{'player': 'فيكتور هنريكي', 'side': 'home', 'minute': 22, 'type': 'goal'},
             {'player': 'كوامي كويدو', 'side': 'away', 'minute': 14, 'type': 'goal'}]

    def test_a_page_that_adds_up_seeds_the_list_as_one_source(self):
        out = S.seed_from_page(finished(score=(1, 1)), self.GOALS)
        self.assertIsNotNone(out)
        self.assertEqual(len(out['scorers']), 2)
        self.assertEqual({s['state'] for s in out['scorers']}, {'single_source_filgoal_only'})
        self.assertEqual(out['scorers_source'], 'filgoal_page')

    def test_a_page_that_does_not_add_up_seeds_nothing(self):
        self.assertIsNone(S.seed_from_page(finished(score=(2, 1)), self.GOALS))

    def test_a_page_with_no_goal_on_it_seeds_nothing(self):
        self.assertIsNone(S.seed_from_page(finished(score=(1, 1)), []))


class TheCentreReadsTheReason(unittest.TestCase):
    def test_a_written_reason_becomes_not_recorded_not_missing(self):
        rec = {'status': 'finished', 'score_home': 1, 'score_away': 0, 'scorers': None}
        marked = C.mark_absent_goals(rec, {'scorers_state': 'no_filgoal_page'})
        self.assertEqual(marked, 1)
        self.assertIn('goals', rec['absent'])
        self.assertIn('no FilGoal match page', rec['absent']['goals'])
        counts = C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'not_recorded')
        self.assertEqual(counts['missing'], 0)

    def test_a_fixture_with_no_page_is_not_recorded_by_the_centre_itself(self):
        rec = {'match_key': '2026-12-08|11:00|ys:1|ys:2', 'status': 'finished',
               'score_home': 1, 'score_away': 0, 'scorers': None}
        counts = C.annotate_goals_state([rec], page_keys=set())
        self.assertEqual(rec['goals_state'], 'not_recorded')
        self.assertIn('no FilGoal match page', rec['absent']['goals'])
        self.assertEqual(counts['missing'], 0)

    def test_a_fixture_that_has_a_page_stays_missing_until_it_is_read(self):
        rec = {'match_key': '2026-12-08|11:00|ys:1|ys:2', 'status': 'finished',
               'score_home': 1, 'score_away': 0, 'scorers': None}
        C.annotate_goals_state([rec], page_keys={rec['match_key']})
        self.assertEqual(rec['goals_state'], 'missing')

    def test_a_row_with_no_reason_at_all_is_still_missing(self):
        rec = {'status': 'finished', 'score_home': 1, 'score_away': 0, 'scorers': None}
        self.assertEqual(C.mark_absent_goals(rec, {}), 0)
        C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'missing')


if __name__ == '__main__':
    unittest.main()
