"""The screenshot report says which provenance check ran, and which one did not.

Owner 2026-12-11: the guard can now end in `unchecked-tip` - the record was
verified and the tip comparison did not run. The report has to tell that apart
from "the commit is not on record at all", or every run carries a warning that
is not true, and an alarm that is always on is the noise that hides the real one.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "scripts"))
import screens_matrix  # noqa: E402


class TheReportNamesWhichCheckWasSkipped(unittest.TestCase):
    def test_a_verified_record_with_no_tip_comparison_is_not_a_warning(self):
        text = "\n".join(screens_matrix.apk_provenance_lines(
            {"provenance": "unchecked-tip", "note": "the tip was not compared: no route to the repository"}))
        self.assertNotIn("WARNING", text)
        self.assertIn("tip comparison did not run", text)
        self.assertIn("no route to the repository", text)

    def test_a_record_that_is_not_on_record_is_a_warning(self):
        text = "\n".join(screens_matrix.apk_provenance_lines(
            {"provenance": "blocked", "note": "no provenance.json on the apk branch"}))
        self.assertIn("WARNING", text)
        self.assertIn("no provenance.json on the apk branch", text)

    def test_a_verified_record_says_nothing(self):
        self.assertEqual(screens_matrix.apk_provenance_lines({"provenance": "ok"}), [])


if __name__ == "__main__":
    unittest.main()
