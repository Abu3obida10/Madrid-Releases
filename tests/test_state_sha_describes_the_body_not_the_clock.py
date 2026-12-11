"""state.json records what a file says, not the clock it says it at.

Owner 2026-12-11: `make_state.py` recorded the raw bytes' sha256, and `match_satellite_verified.json` carries its own
`generated_at` and `write_attempt.at`. Three derivations on one tree, 2.2s apart, gave three different raw shas
(f966768b / 689207c9 / 995c39af) and one identical body sha (d159b9a2), so `--check` could never pass for that file
and every lane that runs it went red. The fix is only a fix if it still catches a real change, which is the second test.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import make_state  # noqa: E402


def doc(**over):
    d = {"generated_at": "2026-12-11T04:00:00+02:00",
         "write_attempt": {"at": "2026-12-11T02:00:00Z", "non_null": 17011, "refused": False},
         "matches": [{"key": "a", "score": "1-0"}, {"key": "b", "score": "2-1"}]}
    d.update(over)
    return d


def sha(d):
    return make_state.content_sha(json.dumps(d).encode(), d)


class TheShaDescribesTheBodyNotTheClock(unittest.TestCase):
    def test_a_moved_clock_does_not_move_the_sha(self):
        later = doc(generated_at="2026-12-11T09:00:00+02:00",
                    write_attempt={"at": "2026-12-11T23:00:00Z", "non_null": 17011, "refused": False})
        self.assertEqual(sha(doc()), sha(later))

    def test_a_real_change_does_move_the_sha(self):
        changed = doc(matches=[{"key": "a", "score": "1-0"}, {"key": "b", "score": "3-1"}])
        self.assertNotEqual(sha(doc()), sha(changed))

    def test_a_file_with_no_stamp_fields_keeps_its_raw_sha(self):
        plain = {"matches": [{"key": "a"}]}
        import hashlib
        raw = json.dumps(plain).encode()
        self.assertEqual(make_state.content_sha(raw, plain), hashlib.sha256(raw).hexdigest())
