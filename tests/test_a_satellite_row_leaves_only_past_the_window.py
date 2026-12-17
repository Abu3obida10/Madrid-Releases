"""A row is filtered out of match_satellite_verified.json only when its own fixture is past the window.

Owner 2026-12-17 (parent 23:00 Cairo). refresh-match-details run 674 was refused five times by the content guard:

    content guard: window 210 min from debug (a row inside it may not leave)
    content guard: REFUSED - 3 removal(s) that no `removed:` line declares, in 2 file(s).
      match_satellite_verified.json (rows:matches): base_rows 819, local_rows 817, missing_rows 2
        undeclared match_key=2026-12-17|20:00|ys:10202|ys:1693
        undeclared match_key=2026-12-17|20:00|ys:7758|ys:480291

Both fixtures kicked off at 20:00Z and were still being played when the commit was made, so the guard was right and
this file was wrong: derive_match_satellite.py drops a row whose key the centre's followed list does not name, and
the centre in that checkout did not name two matches that were on a screen at the time. A list that has not caught
up is not proof that the match is not real. The row now leaves only when the guard's own rule says it may - past the
window - and a row kept because it is inside the window is named in the block instead of disappearing.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location('dms', os.path.join(ROOT, 'scripts', 'derive_match_satellite.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


D = load()

NOW = '2026-12-17T21:00:00Z'
WINDOW = 210
LIVE_A = '2026-12-17|20:00|ys:10202|ys:1693'      # 60 minutes past kickoff, still on a screen
LIVE_B = '2026-12-17|20:00|ys:7758|ys:480291'     # 60 minutes past kickoff
OLD = '2026-12-12|17:00|ys:9888|ys:7943'          # days old, may leave
FUTURE = '2026-12-20|19:00|ys:101628|ys:102106'   # not started
NO_KEY = 'no-kickoff'


def row(key):
    return {'match_key': key, 'date': '2026-12-17', 'competition_ar': 'الدوري', 'home': 'أ', 'away': 'ب',
            'broadcasts': [{'channel_id': 'c1'}]}


class ARowLeavesOnlyPastTheWindow(unittest.TestCase):
    def test_the_two_live_rows_the_guard_named_stay(self):
        kept, dropped, inside = D.split_by_the_followed_list(
            [row(LIVE_A), row(LIVE_B), row(OLD)], set(), NOW, WINDOW)
        self.assertEqual([r['match_key'] for r in kept], [LIVE_A, LIVE_B])
        self.assertEqual([r['match_key'] for r in dropped], [OLD])
        self.assertEqual([r['match_key'] for r in inside], [LIVE_A, LIVE_B])
        self.assertIn('inside the 210 min window', inside[0]['reason'])
        self.assertEqual(inside[0]['kickoff_age_min'], 60)

    def test_a_future_row_stays_because_the_guard_would_refuse_its_removal(self):
        kept, dropped, inside = D.split_by_the_followed_list([row(FUTURE)], set(), NOW, WINDOW)
        self.assertEqual([r['match_key'] for r in kept], [FUTURE])
        self.assertEqual(dropped, [])
        self.assertLess(inside[0]['kickoff_age_min'], 0)

    def test_a_row_with_no_readable_kickoff_stays(self):
        kept, dropped, _inside = D.split_by_the_followed_list([{'match_key': NO_KEY}], set(), NOW, WINDOW)
        self.assertEqual([r['match_key'] for r in kept], [NO_KEY])
        self.assertEqual(dropped, [])

    def test_a_row_the_centre_names_is_kept_and_not_listed_as_an_exception(self):
        kept, dropped, inside = D.split_by_the_followed_list([row(OLD)], {OLD}, NOW, WINDOW)
        self.assertEqual([r['match_key'] for r in kept], [OLD])
        self.assertEqual((dropped, inside), ([], []))

    def test_without_a_window_nothing_is_filtered(self):
        kept, dropped, inside = D.split_by_the_followed_list([row(OLD)], set(), NOW, None)
        self.assertEqual([r['match_key'] for r in kept], [OLD])
        self.assertEqual((dropped, inside), ([], []))

    def test_the_dropped_row_carries_what_a_reader_needs(self):
        _kept, dropped, _inside = D.split_by_the_followed_list([row(OLD)], set(), NOW, WINDOW)
        self.assertEqual(dropped[0]['match_key'], OLD)
        self.assertEqual(dropped[0]['broadcast_rows'], 1)


if __name__ == '__main__':
    unittest.main()
