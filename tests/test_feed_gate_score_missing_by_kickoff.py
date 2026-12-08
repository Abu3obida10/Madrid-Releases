"""final_score_missing counts fixtures whose kickoff has passed, not fixtures that have not started yet.

Owner 2026-12-09 (parent): the counter moved with the fixture list, because a row for a match that has not kicked off
carries no final score by design. A missing score before kickoff is what the file should say; a missing score after
kickoff is the defect. The two are counted apart so the number cannot move just because the list turned over.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


def metrics(rows):
    res = {'errors': [], 'warnings': [], 'metrics': {}}
    V.check_match_scorers(res, [(str(i), r) for i, r in enumerate(rows)], {})
    return res['metrics']


class ScoreMissingByKickoff(unittest.TestCase):

    def test_a_finished_fixture_without_a_score_is_the_defect(self):
        m = metrics([{'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed',
                      'kickoff_utc': '2020-01-01T00:00:00Z'}])
        self.assertEqual(m['final_score_missing']['count'], 1)
        self.assertEqual(m['final_score_missing_before_kickoff']['count'], 0)

    def test_a_fixture_that_has_not_started_is_not_counted_as_missing(self):
        m = metrics([{'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed',
                      'kickoff_utc': '2030-01-01T00:00:00Z'}])
        self.assertEqual(m['final_score_missing']['count'], 0)
        self.assertEqual(m['final_score_missing_before_kickoff']['count'], 1)

    def test_the_two_are_counted_apart_in_one_file(self):
        m = metrics([
            {'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed',
             'kickoff_utc': '2020-01-01T00:00:00Z'},
            {'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed',
             'kickoff_utc': '2030-01-01T00:00:00Z'},
            {'final_score': [1, 0], 'scorers': [], 'scorers_state': 'parsed',
             'kickoff_utc': '2020-01-02T00:00:00Z'},
        ])
        self.assertEqual(m['final_score_missing']['count'], 1)
        self.assertEqual(m['final_score_missing_before_kickoff']['count'], 1)

    def test_a_date_without_a_time_counts_as_past_only_after_that_day(self):
        m = metrics([{'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed', 'date': '2020-01-01'}])
        self.assertEqual(m['final_score_missing']['count'], 1)

    def test_a_row_with_no_kickoff_at_all_is_not_counted_as_past(self):
        m = metrics([{'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed'}])
        self.assertEqual(m['final_score_missing']['count'], 0)
        self.assertEqual(m['final_score_missing_before_kickoff']['count'], 1)


if __name__ == '__main__':
    unittest.main()
