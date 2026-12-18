"""A generated diff is not content the source carried.

Owner 2026-12-18 (parent 14:17 EET): `competition_standings.json` refused every cycle for 2.7 hours. Three of the
four undeclared leaves were `published_table/diff/#0..#2` - numbers the builder derives from the table it just wrote,
counted as content it lost.

The fourth was a team the source renamed (ZED came back as «أ»), and that one is NOT fixed here: the standings
rename machinery has its own tests, `tests.test_standings_declarations_are_generated.RenamedRows`, and four of them
are red on main before this change.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import declared_drops as drops  # noqa: E402


class AGeneratedDiffIsNotContent(unittest.TestCase):
    def test_a_generated_diff_is_not_a_leaf(self):
        paths = drops.leaves({"c": {"published_table": {"diff": [1, 2, 3], "rows": [{"name_ar": "x"}]}}})
        self.assertFalse([p for p in paths if "/published_table/diff/" in p])

    def test_the_table_itself_is_still_counted(self):
        paths = drops.leaves({"c": {"published_table": {"diff": [1], "rows": [{"name_ar": "x", "crest": "u"}]}}})
        self.assertTrue([p for p in paths if p.endswith("/crest")])

    def test_a_real_field_beside_the_diff_is_still_counted(self):
        paths = drops.leaves({"c": {"published_table": {"diff": [1], "source": "365"}}})
        self.assertIn("c/published_table/source", paths)


if __name__ == "__main__":
    unittest.main()
