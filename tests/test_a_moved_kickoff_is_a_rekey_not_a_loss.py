"""A fixture whose kickoff moved is a re-key, not a lost row.

Owner 2026-12-18 (parent 13:08 EET): `2026-12-18|17:30|ys:205686|ys:205687` was refused in three files at once while
the centre carried the same two teams at `2026-12-18|14:45|...`. The row did not leave; its kickoff moved, and every
lane that walks the centre re-keyed it. Putting the old key back would publish the match at a time it no longer has,
which is worse than a missing row: a missing row looks missing.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import guard_content_not_lost as guard  # noqa: E402


class AMovedKickoff(unittest.TestCase):
    def local(self, *keys):
        return {"match_key=" + k: {"match_key": k} for k in keys}

    def test_a_moved_kickoff_is_found(self):
        local = self.local("2026-12-18|14:45|ys:205686|ys:205687")
        self.assertEqual(guard.rekey_target("match_key=2026-12-18|17:30|ys:205686|ys:205687", {}, local),
                         "match_key=2026-12-18|14:45|ys:205686|ys:205687")

    def test_a_moved_kickoff_with_swapped_sides_is_found(self):
        local = self.local("2026-12-18|14:45|ys:205687|ys:205686")
        self.assertIsNotNone(guard.rekey_target("match_key=2026-12-18|17:30|ys:205686|ys:205687", {}, local))

    def test_a_row_that_really_left_is_still_a_loss(self):
        local = self.local("2026-12-18|14:45|ys:999|ys:888")
        self.assertIsNone(guard.rekey_target("match_key=2026-12-18|17:30|ys:205686|ys:205687", {}, local))

    def test_a_fixture_on_another_day_is_not_the_same_fixture(self):
        local = self.local("2026-12-19|17:30|ys:205686|ys:205687")
        self.assertIsNone(guard.rekey_target("match_key=2026-12-18|17:30|ys:205686|ys:205687", {}, local))

    def test_two_candidates_are_not_guessed_between(self):
        local = self.local("2026-12-18|14:45|ys:205686|ys:205687", "2026-12-18|20:00|ys:205686|ys:205687")
        self.assertIsNone(guard.rekey_target("match_key=2026-12-18|17:30|ys:205686|ys:205687", {}, local))


if __name__ == "__main__":
    unittest.main()
