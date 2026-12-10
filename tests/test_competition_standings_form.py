"""`form` on a standings row: the source's own last results, in the source's own order, and named as such.

365 answers every standings row with `recentForm` (one code per match, newest first) and `detailedRecentForm` (the
same matches with their score and outcome). The screen draws five boxes, so the row carries the last five codes as
letters and says which source they came from. A code the source has never been measured to use is not translated:
the row publishes no form at all rather than a guess, because a wrong letter on a table is a claim about a result.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_competition_tables as B  # noqa: E402


def row(**kw):
    base = {'competitor': {'id': 1, 'name': 'فريق'}, 'position': 1, 'gamePlayed': 10, 'gamesWon': 6,
            'gamesEven': 2, 'gamesLost': 2, 'for': 20, 'against': 10, 'points': 20.0}
    base.update(kw)
    return base


class TheFormIsTheSourcesOwn(unittest.TestCase):
    def test_five_codes_become_five_letters_newest_first(self):
        self.assertEqual(B.form_of({'recentForm': [1, 1, 1, 0, 1]}), (['W', 'W', 'W', 'L', 'W'], '365scores'))

    def test_a_draw_is_its_own_letter(self):
        self.assertEqual(B.form_of({'recentForm': [2, 0, 1]})[0], ['D', 'L', 'W'])

    def test_only_the_last_five_are_published(self):
        # newest first, so the five kept are the first five codes and the two oldest fall off
        self.assertEqual(B.form_of({'recentForm': [0, 0, 1, 1, 1, 2, 1]})[0], ['L', 'L', 'W', 'W', 'W'])

    def test_a_code_the_source_has_never_used_publishes_nothing(self):
        self.assertEqual(B.form_of({'recentForm': [1, 7, 1]}), (None, None))

    def test_the_detailed_rows_answer_when_the_code_list_is_empty(self):
        self.assertEqual(B.form_of({'recentForm': [], 'detailedRecentForm': [{'outcome': 2}, {'outcome': 1}]}),
                         (['D', 'W'], '365scores'))

    def test_no_results_at_all_is_no_field(self):
        self.assertEqual(B.form_of({}), (None, None))


class TheRowCarriesItOnlyWhenThereIsData(unittest.TestCase):
    def test_a_row_with_form_names_its_source(self):
        r = B.row_of(row(recentForm=[1, 0, 2]), {})
        self.assertEqual(r['form'], ['W', 'L', 'D'])
        self.assertEqual(r['form_source'], '365scores')

    def test_a_row_without_form_is_unchanged(self):
        r = B.row_of(row(), {})
        self.assertNotIn('form', r)
        self.assertNotIn('form_source', r)

    def test_an_unknown_code_leaves_the_row_without_form(self):
        r = B.row_of(row(recentForm=[9]), {})
        self.assertNotIn('form', r)


if __name__ == '__main__':
    unittest.main()
