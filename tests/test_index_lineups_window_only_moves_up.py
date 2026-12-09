"""The index only moves up, and the file says so where the next reader will look.

Owner 2026-12-09 13:57 Cairo (parent): "قرار واعٍ ومكتوب — بس سجّله في مكان يبان، لأن اللي بعده هيفتكره عيب." A run
never downgrades a row: this file is rebuilt every fifteen minutes from a tree that can be missing a file for one run,
and a downgrade on absence turns a transient into a verdict on the screen. These pin the decision and its place, so a
later change that adds a downgrade has to delete a dated sentence and a failing test first.
"""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def doc():
    with open(os.path.join(ROOT, 'scripts', 'index_lineups_window.py'), encoding='utf-8') as f:
        return f.read()


class TheNoDowngradeDecisionIsWrittenDown(unittest.TestCase):

    def test_the_file_says_the_index_only_moves_up(self):
        self.assertIn('The index only moves up.', doc())

    def test_it_says_why_and_dates_the_decision(self):
        body = doc()
        self.assertIn('2026-12-09 13:57 Cairo', body)
        self.assertIn('turns a transient into a verdict on', body)

    def test_it_tells_the_next_reader_where_the_decision_lives(self):
        self.assertIn('it is deliberate, and this is where it is written down', doc())


if __name__ == '__main__':
    unittest.main()
