#!/usr/bin/env python3
"""`make_state.py --check` asks a question; it must not write the file it is asking about.

Owner 2026-12-18 (parent 07:37 EET). Run 50232344867 ran `make_state.py` (derive, then state.json), then
`make_state.py --check`, which ran the derive a second time - and `derive_match_satellite.py` stamps `generated_at`
on every pass. So `match_satellite_verified.json`'s sha256 moved between the two calls and the check failed:

    state.json does not match the files: match_satellite_verified.json
    ##[error]line 202 exited 1

The centre built, and did not publish. The derive and the canon guard belong to the writing pass only.
"""
import hashlib
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAT = os.path.join(ROOT, 'match_satellite_verified.json')


def _sha(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class ACheckWritesNothing(unittest.TestCase):
    def test_the_check_leaves_the_file_it_checks_alone(self):
        if not os.path.exists(SAT):
            self.skipTest('no match_satellite_verified.json in this tree')
        before = _sha(SAT)
        subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'make_state.py'), '--check'],
                       cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(before, _sha(SAT),
                         'the check re-ran the derive and changed the file it was comparing against')

    def test_the_derive_is_guarded_by_the_check(self):
        with open(os.path.join(ROOT, 'scripts', 'make_state.py'), encoding='utf-8') as fh:
            src = fh.read()
        guard = src.find('if "--check" not in sys.argv:')
        derive = src.find('derive_match_satellite.py')
        self.assertGreater(guard, 0, 'the derive is not behind a --check guard any more')
        self.assertGreater(derive, guard, 'the derive runs before the guard, so a check still writes')


if __name__ == '__main__':
    unittest.main()
