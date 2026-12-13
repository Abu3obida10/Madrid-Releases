"""A blocked row carries its reason and the thing it is waiting for, never a bare count.

Owner 2026-12-13 (parent): `rows_remaining` mixed a queue with obstacles - 6 rows that could not be read at all sat
inside a number that read as "still to do", and a reader takes a different action for each. The split names both, and
a blocked row says what it needs, because "cannot be read" is not a reason.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_events as b  # noqa: E402


class ABlockedRowSaysWhatItNeeds(unittest.TestCase):
    def test_a_row_with_no_centre_score_needs_a_score(self):
        needs = b.why_it_could_not_be_read('no final score in the centre: nothing to pin the game on')
        self.assertEqual(needs, 'a score on the centre row for this fixture')

    def test_a_row_whose_score_moved_needs_the_two_sources_to_agree(self):
        self.assertEqual(b.why_it_could_not_be_read('score moved: 365 (1, 0) vs centre (2, 1)'),
                         'the centre score and the 365 result to agree')

    def test_a_row_with_no_game_needs_a_game_id(self):
        self.assertEqual(b.why_it_could_not_be_read('no game found for this fixture'),
                         'a 365 game id for this fixture')

    def test_an_unknown_reason_is_carried_rather_than_invented(self):
        self.assertEqual(b.why_it_could_not_be_read('something new happened'), 'something new happened')

    def test_no_reason_at_all_says_so(self):
        self.assertEqual(b.why_it_could_not_be_read(''), 'no reason recorded by this run')


if __name__ == '__main__':
    unittest.main()
