"""A row never carries an accepted shootout and a refusal at the same time.

Owner 2026-12-09 (parent): the accept branch cleared the refusal and the refusal branch left the shootout, so a row
could hold a shootout accepted on an older cycle next to a fresh `shootout_refused`. Two opposite statements in one
row is worse than neither: the card reads whichever it finds first.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def source():
    with open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8') as fh:
        return fh.read()


class TheTwoFieldsClearEachOther(unittest.TestCase):

    def _branch(self, marker):
        src = source()
        at = src.index(marker)
        return src[at:at + 900]

    def test_the_accept_branch_clears_the_refusal(self):
        branch = self._branch("rec['shootout'] = {'home'")
        self.assertIn("rec.pop('shootout_refused', None)", branch)

    def test_the_refusal_branch_clears_the_shootout(self):
        branch = self._branch("elif lv.get('shootout_refused'):")
        self.assertIn("rec.pop('shootout', None)", branch)


if __name__ == '__main__':
    unittest.main()
