"""Three states, three exit codes, and two of them never share words.

Owner 2026-12-08 (parent): the three guards that ask "does what is served match what we committed" each said
"could not read" in its own words, and one of them said it in the words of a failure. One function now prints the
state, so the reader never has to work out whether they are looking at a problem or at a guard that never looked.
"""
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_verdict as V  # noqa: E402


def _run(fn, *a, **kw):
    out = io.StringIO()
    stdout, sys.stdout = sys.stdout, out
    try:
        rc = fn(*a, **kw)
    finally:
        sys.stdout = stdout
    return rc, out.getvalue()


class TheThreeStates(unittest.TestCase):
    def test_a_clean_run_is_zero_and_says_every_one_matches(self):
        rc, text = _run(V.counted, 'g', 3, 3)
        self.assertEqual(rc, V.OK)
        self.assertIn('every one matches', text)

    def test_a_failure_is_one_and_outranks_an_unread_path(self):
        rc, text = _run(V.counted, 'g', 2, 3, ['a.json'], why='429')
        self.assertEqual(rc, V.FAILED)
        self.assertIn('1 failed', text)
        self.assertIn('1 could not be read', text)

    def test_not_being_able_to_look_is_two_and_says_it_has_no_opinion(self):
        rc, text = _run(V.counted, 'g', 0, 3, why='the worker did not answer')
        self.assertEqual(rc, V.UNMEASURED)
        self.assertIn('could not be read', text)
        self.assertIn('not a pass', text)
        self.assertNotIn('failed', text)

    def test_could_not_read_never_uses_the_words_of_a_failure(self):
        rc, text = _run(V.could_not_read, 'g', 'the worker', '429')
        self.assertEqual(rc, V.UNMEASURED)
        self.assertIn('could not read the worker', text)
        self.assertIn('NOT A PASS', text)
        self.assertNotIn('failed', text)


if __name__ == '__main__':
    unittest.main()
