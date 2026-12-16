"""A `removed:` line names one file and its keys, and allows nothing else.

Owner 2026-12-16 11:47 Cairo: `removed:` used to allow EVERY removal in the commit. A line naming one file let a
commit drop content anywhere, which is the failure this guard exists for, reachable by typing one word. Measured that
day: a branch 54 files behind origin/main produced a 12,926-line deletion diff and the guard passed it on one
`removed:` line.

The rule these tests pin: the allowance is read per file and per key, a line with no key allows nothing, a path the
commit does not touch allows nothing, and a key that was not named is still refused.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import guard_content_not_lost as g  # noqa: E402


class TheAllowanceIsScoped(unittest.TestCase):
    def test_a_line_names_its_file_and_its_keys(self):
        got = g.removal_allowance("removed: match_center.json round_ar, stadium")
        self.assertEqual(got, {"match_center.json": ["round_ar", "stadium"]})

    def test_a_bare_word_allows_nothing(self):
        self.assertEqual(g.removal_allowance("removed: match_center.json"), {})
        self.assertEqual(g.removal_allowance("removed:"), {})
        self.assertEqual(g.removal_allowance("removed: nothing at all declared"), {})

    def test_no_line_allows_nothing(self):
        self.assertEqual(g.removal_allowance("a commit message with no declaration"), {})

    def test_a_declared_key_in_another_file_does_not_cover_this_one(self):
        allowed = g.removal_allowance("removed: data/referee_source.json round_ar")
        self.assertFalse(g.allowance_covers("scripts/build_match_center.py", "round_ar",
                                           allowed.get("scripts/build_match_center.py") or []),
                         "a declaration in one file covered a removal in another")

    def test_a_declared_key_covers_only_itself(self):
        allowed = g.removal_allowance("removed: match_center.json round_ar")
        declared = allowed["match_center.json"]
        self.assertTrue(g.allowance_covers("match_center.json", "round_ar", declared))
        self.assertFalse(g.allowance_covers("match_center.json", "stadium", declared),
                         "an undeclared key was covered by a declaration for another key")

    def test_a_long_text_line_is_named_by_its_prefix(self):
        line = "rec['round_ar_provenance'] = prov or {'source': 'unrecorded', 'source_label': 'match_center.json',"
        allowed = g.removal_allowance("removed: scripts/build_match_center.py rec['round_ar_provenance'] = prov")
        self.assertTrue(g.allowance_covers("scripts/build_match_center.py", line,
                                           allowed["scripts/build_match_center.py"]))


if __name__ == "__main__":
    unittest.main()
