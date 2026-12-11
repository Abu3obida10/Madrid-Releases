"""The expected tip is read from the repository, and a comparison that did not happen never says ok.

Owner 2026-12-11 (parent): the tip check used to read `EXPECT_TIP` from a repository variable, and
guards.yml passed nothing at all, so the check was dead in the lane that runs on every push. Wiring
the variable in would have made the guard depend on someone remembering to configure it - the same
shape as every other silent step closed tonight. The tip is derived instead: this checkout's ref when
it is here, otherwise the branch the provenance record names, asked for its tip over git.

The second half is the one that matters more. A comparison that could not run has to say so in its
own words: "could not check" and "checked and passed" must not look the same in the log.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "scripts"))
import check_provenance as cp  # noqa: E402


class TheTipIsDerivedFromTheRepository(unittest.TestCase):
    def setUp(self):
        self._expected = cp.EXPECT_TIP
        cp.EXPECT_TIP = ""

    def tearDown(self):
        cp.EXPECT_TIP = self._expected

    def test_the_branch_the_record_names_is_asked_for_its_tip(self):
        def not_in_this_checkout(argv):
            raise RuntimeError("not a ref in this checkout")

        asked = []

        def ls_remote(argv):
            asked.append(argv)
            return 0, "b" * 40 + "\trefs/heads/build-232\n", ""

        saved = cp._rc
        cp._rc = ls_remote
        try:
            tip, how = cp.derive_expected_tip(
                {"source_repo": "owner/name", "source_ref": "build-232"}, run=not_in_this_checkout)
        finally:
            cp._rc = saved
        self.assertEqual(tip, "b" * 40)
        self.assertIn("build-232", how)
        self.assertTrue(any("ls-remote" in a and "owner/name" in " ".join(a) for a in asked), asked)

    def test_another_repository_is_never_answered_by_this_checkout(self):
        """A record naming a different repository must be asked about that repository."""
        asked = []

        def ls_remote(argv):
            asked.append(argv)
            return 0, "d" * 40 + "\trefs/heads/main\n", ""

        saved_rc, saved_repo = cp._rc, cp.this_checkout_repo
        cp._rc = ls_remote
        cp.this_checkout_repo = lambda: "someone/else"
        try:
            tip, how = cp.derive_expected_tip({"source_repo": "owner/name", "source_ref": "main"},
                                              run=lambda argv: ("e" * 40 + "\n").encode())
        finally:
            cp._rc, cp.this_checkout_repo = saved_rc, saved_repo
        self.assertEqual(tip, "d" * 40, how)
        self.assertIn("owner/name", how)

    def test_a_record_that_names_no_repository_derives_nothing_and_says_why(self):
        tip, why = cp.derive_expected_tip({}, run=lambda argv: (_ for _ in ()).throw(RuntimeError("no ref")))
        self.assertIsNone(tip)
        self.assertTrue(why.strip())

    def test_a_comparison_that_could_not_run_is_never_ok(self):
        saved = cp._rc
        cp._rc = lambda argv: (128, "", "could not read Username for 'https://github.com'")
        try:
            state, message = cp.compare_to_tip("a" * 40, "c" * 40, "https://example/x build-232",
                                               {"source_repo": "owner/name", "source_ref": "build-232"})
        finally:
            cp._rc = saved
        self.assertEqual(state, "unchecked", message)
        self.assertNotEqual(state, "ok")

    def test_a_record_with_no_branch_to_look_in_is_never_ok(self):
        state, message = cp.compare_to_tip("a" * 40, "c" * 40, "EXPECT_TIP, passed by the workflow", {})
        self.assertEqual(state, "unchecked", message)

    def test_the_commit_that_is_the_tip_passes(self):
        state, message = cp.compare_to_tip("a" * 40, "a" * 40, "this checkout's origin/main", {})
        self.assertEqual(state, "ok", message)

    def test_the_report_is_not_written_inside_the_tree_by_default(self):
        if os.environ.get("PROVENANCE_REPORT"):
            self.skipTest("this run names its own report path")
        self.assertFalse(os.path.abspath(cp.REPORT).startswith(os.getcwd() + os.sep), cp.REPORT)
        self.assertTrue(os.path.abspath(cp.REPORT).startswith(tempfile.gettempdir()), cp.REPORT)


if __name__ == "__main__":
    unittest.main()
