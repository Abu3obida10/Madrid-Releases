"""The spelling rule reads before the count.

Owner 2026-12-09 (parent): the table was clean by luck. `decide()` counted first, so the three rows that took the
orthography rule did it because they happened to tie - the first source that wrote a hamza wrong often enough would
have taken the name and nothing would have stopped it. One word spelled two ways is decided by which spelling is
written correctly, whatever the counts say; the count is left to decide between genuinely different names.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import team_names as T  # noqa: E402


class TheSpellingDecidesBeforeTheCount(unittest.TestCase):

    def test_a_misspelling_that_outnumbers_the_right_one_does_not_win(self):
        name, method, _ = T.decide({'الاهلي': 10, 'الأهلي': 1}, '999001')
        self.assertEqual(name, 'الأهلي')
        self.assertEqual(method, 'orthography')

    def test_a_short_name_against_a_full_name_is_still_the_count(self):
        name, method, _ = T.decide({'نيوكاسل': 5, 'نيوكاسل يونايتد': 1}, '999002')
        self.assertEqual(name, 'نيوكاسل')
        self.assertEqual(method, 'majority')

    def test_a_tie_between_the_same_word_still_takes_the_marked_form(self):
        name, method, _ = T.decide({'الاهلي': 4, 'الأهلي': 4}, '999003')
        self.assertEqual((name, method), ('الأهلي', 'orthography'))

    def test_two_spellings_of_one_word_are_not_decided_by_how_often_they_were_typed(self):
        # the same rule at a smaller ratio, so a reader can see it is the rule and not the tie
        for counts in ({'الاهلي': 2, 'الأهلي': 1}, {'الاهلي': 1, 'الأهلي': 2}):
            name, method, _ = T.decide(counts, '999004')
            self.assertEqual((name, method), ('الأهلي', 'orthography'), counts)


if __name__ == '__main__':
    unittest.main()
