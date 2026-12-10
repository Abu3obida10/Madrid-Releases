"""No module name exists in both `scripts/` and `scripts/lineups_lane/`.

2026-12-10: three names lived in both directories - `lineup_carry`, `listing_ttl` and `lineup_names`. Two of them were
byte-identical and resolved by sys.path order, so a patch could be written, tested and merged against the copy that
does not ship; the third was a stale copy of the lane's own module that nothing imported. Nothing looked wrong,
because identical files cannot disagree - until the first person edits one of them.

This test does not compare contents. A content check passes today and drifts tomorrow; the defect is the second file
existing at all, so that is what fails.
"""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, 'scripts')
LANE = os.path.join(SCRIPTS, 'lineups_lane')


def py_names(directory):
    return {n for n in os.listdir(directory) if n.endswith('.py')}


class NoNameLivesInBothDirectories(unittest.TestCase):

    def test_the_two_directories_share_no_module_name(self):
        both = sorted(py_names(SCRIPTS) & py_names(LANE))
        self.assertEqual(both, [],
                         '%d module name(s) exist in both scripts/ and scripts/lineups_lane/: %s. Keep one file: a '
                         'name the repo owns belongs in scripts/, a name only this lane owns belongs in '
                         'scripts/lineups_lane/.' % (len(both), both))

    def test_both_directories_were_actually_read(self):
        # a guard that compares two empty lists passes for the wrong reason
        self.assertGreater(len(py_names(SCRIPTS)), 20)
        self.assertGreater(len(py_names(LANE)), 5)


if __name__ == '__main__':
    unittest.main()
