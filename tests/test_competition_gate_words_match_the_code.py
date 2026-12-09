"""The competition gate annotates; it never refuses. The words have to say so.

Owner 2026-12-09: the veto was removed on purpose (commit c91869636, "the competition is evidence, not a veto") and
the docstring went on promising a refusal. A name that promises a guard the code does not perform is the defect this
file pins, so it reads the source rather than calling it: the behaviour already has its own tests, and what was wrong
here was the sentence.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), 'scripts')
sys.path.insert(0, SCRIPTS)

import fixture_match  # noqa: E402

SRC = open(os.path.join(SCRIPTS, 'fixture_match.py'), encoding='utf-8').read()


class TheGateIsDescribedAsAnAnnotation(unittest.TestCase):

    def test_nothing_promises_a_refusal_the_code_does_not_perform(self):
        self.assertNotIn('refused rather than resolved', SRC)

    def test_pick_says_the_game_is_still_returned(self):
        doc = fixture_match.pick.__doc__
        self.assertIn('competition_differs', doc)
        self.assertIn('never a veto', doc)

    def test_the_disagreement_branch_records_and_returns(self):
        start = SRC.index("GATE_STATS['differs'] += 1")
        branch = SRC[start:SRC.index('return game, decision', start) + len('return game, decision')]
        self.assertIn("decision['competition_differs']", branch)
        self.assertNotIn('return None', branch)

    def test_the_counter_comment_names_the_lanes_that_publish_it(self):
        self.assertIn('resolve_365_fixtures.py', SRC)
        self.assertIn('gate_stats()', SRC)
        self.assertIn('somebody has to read it', SRC)

    def test_the_duplicate_competition_lookup_is_gone(self):
        # competitions_agree was called twice inside the one_side_at_kickoff branch and the first result thrown away.
        # Two calls remain, one in gate() and one in that branch, and no branch looks a label up twice.
        self.assertEqual(SRC.count("agree, reason, note = competitions_agree("), 2)
        start = SRC.index('one = one_side_at_kickoff(row, games)')
        branch = SRC[start:SRC.index('if len(one) > 1:', start)]
        self.assertEqual(branch.count("agree, reason, note = competitions_agree("), 1)


if __name__ == '__main__':
    unittest.main()
