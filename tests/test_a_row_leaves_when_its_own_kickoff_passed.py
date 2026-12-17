"""A row may leave a window-scoped file when its own kickoff has passed - and only then.

2026-12-16 (parent 23:05 EET). Run 3610 refused the centre on eight keys: six in `data/quarantine.json`, which had no
window rule at all (three of them eleven days old), and two in `data/score_backfill.json` whose `skipped_rows` lines
carry no `kickoff_utc`. The match_key carries the time (`2026-12-16|17:30`), it is UTC, and it is already the row's
identity, so the guard reads it instead of guessing: a missing stamp is neither a pass nor a refusal.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import live_window as LW  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = load('guard_cnl', 'guard_content_not_lost.py')

NOW = '2026-12-16T20:42:27Z'


class TheWindowRulesCoverTheFilesThatCarryMatches(unittest.TestCase):

    def test_quarantine_is_a_record_and_not_a_screen(self):
        """2026-12-17 (parent 19:32 EET): this asserted the opposite - that `quarantine.json` is window-scoped - and
        the file never fitted the rule. `cleared` lists rows that left quarantine when their missing field was
        filled, the field can be filled before kickoff, and no field in the file carries a kickoff, so nothing in it
        can prove the age of what it holds. It is a record of a run: LOG_FILES.

        The reversal is written beside the list in the guard: the moment anything serves this file to a reader, it is
        content and it goes back to WINDOW_SCOPED."""
        self.assertIn('quarantine.json', G.LOG_FILES)
        self.assertNotIn('quarantine.json', G.WINDOW_SCOPED)

    def test_score_backfill_is_window_scoped(self):
        self.assertIn('score_backfill.json', G.WINDOW_SCOPED)


class TheKeySaysWhenItKickedOff(unittest.TestCase):

    def test_a_key_gives_its_kickoff(self):
        self.assertEqual(LW.kickoff_from_key('2026-12-16|20:00|ys:4032|ys:9783').strftime('%Y-%m-%dT%H:%M:%SZ'),
                         '2026-12-16T20:00:00Z')

    def test_a_key_without_a_time_gives_nothing(self):
        self.assertIsNone(LW.kickoff_from_key('nonsense'))

    def test_the_age_falls_back_to_the_key_when_the_stamp_is_missing(self):
        row = {'match_key': '2026-12-16|17:30|ys:582749|ys:101918'}
        self.assertAlmostEqual(LW.kickoff_age_min(row, NOW), 192.45, places=1)

    def test_a_stamp_wins_over_the_key(self):
        row = {'match_key': '2026-12-16|17:30|ys:1|ys:2', 'kickoff_utc': '2026-12-16T20:00:00Z'}
        self.assertAlmostEqual(LW.kickoff_age_min(row, NOW), 42.45, places=1)


class TheGuardJudgesTheLineNotItsStamp(unittest.TestCase):

    def test_a_line_with_no_stamp_whose_key_says_a_past_time_is_gone(self):
        base = {'2026-12-16|20:00|ys:4032|ys:9783': {'match_key': '2026-12-16|20:00|ys:4032|ys:9783',
                                                      'reason': 'kickoff is in the future'}}
        # 2026-12-17 (parent 19:24 EET): the rule is named per file now. This is the queue shape - a row waiting for
        # its match to start leaves when it starts - so the call says so instead of relying on a default.
        gone, still = G.window_scoped_left(list(base), base, NOW, leaves_at_kickoff=True)
        self.assertEqual(gone, list(base))
        self.assertEqual(still, [])

    def test_a_line_with_no_stamp_whose_key_says_a_future_time_still_refuses(self):
        base = {'2026-12-16|22:00|ys:1|ys:2': {'match_key': '2026-12-16|22:00|ys:1|ys:2'}}
        # 2026-12-17 (parent 19:24 EET): the rule is named per file now. This is the queue shape - a row waiting for
        # its match to start leaves when it starts - so the call says so instead of relying on a default.
        gone, still = G.window_scoped_left(list(base), base, NOW, leaves_at_kickoff=True)
        self.assertEqual(gone, [])
        self.assertEqual(still, list(base))

    def test_a_row_inside_the_window_is_inside(self):
        row = {'match_key': '2026-12-16|20:00|ys:4032|ys:9783'}
        self.assertTrue(LW.in_window(row, NOW, 210))

    def test_a_row_outside_the_window_is_not(self):
        row = {'match_key': '2026-12-16|14:30|ys:177356|ys:1523706'}
        self.assertFalse(LW.in_window(row, NOW, 210))


if __name__ == '__main__':
    unittest.main()
