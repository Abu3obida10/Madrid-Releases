"""Two identity sets that share nothing is a contradiction, not a missing check.

Owner 2026-12-12 (parent): the state was called `unverified`, which reads as "nobody has checked" - the opposite of what
it means, since a page naming a different match is the loudest disagreement the check can produce. 0 of 396 served rows
carried it at 12:37:07Z, so the rename moves no wire value today.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_stats as S  # noqa: E402


class ADisjointPageIsAContradiction(unittest.TestCase):
    def test_no_shared_id_is_contradicted(self):
        self.assertEqual('contradicted', S.id_verdict({1, 2}, {3, 4}))

    def test_the_same_ids_are_verified(self):
        self.assertEqual('verified', S.id_verdict({1, 2}, {1, 2}))

    def test_one_shared_id_is_partial(self):
        self.assertEqual('partial', S.id_verdict({1, 2}, {2, 3}))

    def test_nothing_to_compare_is_unknown_not_contradicted(self):
        self.assertEqual('unknown', S.id_verdict(set(), {1}))
        self.assertEqual('unknown', S.id_verdict({1}, set()))

    def test_the_old_word_is_gone_from_the_writer(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                'scripts', 'build_match_stats.py'), encoding='utf-8').read()
        self.assertNotIn("return 'unverified'", src)
        self.assertNotIn("'id_check', 'unverified'", src)


if __name__ == '__main__':
    unittest.main()
