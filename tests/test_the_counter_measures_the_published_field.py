"""A counter must measure the field that is published, or it measures nothing.

Owner 2026-12-12: `rows_scored_without_a_read` reported 329 of 362 published rows as scored without a read. Every
one of them had `read_at_utc` after kickoff and named a real source. The counter read `score_source_state`, a field
the published file does not carry on a single row, so `'' != 'sourced'` was true for every scored row. The function
shipped with no test, which is how a field name that is never written survived.
"""
import unittest

from scripts import score_source


def row(**kw):
    base = {'match_key': 'k', 'score': {'home': 1, 'away': 0}, 'score_source': 'ysscores'}
    base.update(kw)
    return base


class TheCounterMeasuresWhatIsPublished(unittest.TestCase):
    def test_a_scored_row_naming_its_source_is_not_counted(self):
        self.assertEqual([], score_source.scores_without_a_read({'rows': [row()]}))

    def test_a_scored_row_naming_no_source_is_counted(self):
        for src in ('', None, 'none', 'NONE', '  '):
            self.assertEqual(['k'], score_source.scores_without_a_read({'rows': [row(score_source=src)]}), repr(src))

    def test_a_row_with_no_score_is_not_counted(self):
        self.assertEqual([], score_source.scores_without_a_read(
            {'rows': [row(score={'home': None, 'away': None}, score_source=None)]}))

    def test_the_absent_state_field_no_longer_decides_the_number(self):
        """The old measure counted every scored row because the field was missing; the new one does not look at it."""
        rows = [row(), row(match_key='k2', score_source='live-lane/365scores')]
        self.assertEqual([], score_source.scores_without_a_read({'rows': rows}))
        self.assertEqual(['k', 'k2'], score_source.scored_rows_whose_state_is_not_sourced({'rows': rows}))

    def test_the_old_measure_is_still_named_so_the_old_number_can_be_explained(self):
        self.assertTrue(callable(score_source.scored_rows_whose_state_is_not_sourced))


if __name__ == '__main__':
    unittest.main()
