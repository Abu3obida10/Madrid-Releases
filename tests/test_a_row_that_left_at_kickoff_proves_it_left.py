"""A skipped row that leaves when its match starts proves it left; one that cannot say when it starts does not.

Owner 2026-12-16 20:25 (parent). refresh-centre was refused for an hour because
`data/score_backfill.json` skipped_rows lost `2026-12-16|17:30|ys:582749|ys:101918` - the row said
`reason: kickoff is in the future`, its kickoff passed, and it left the list. The guard could not see that the row
had proved anything: `live_window.kickoff_age_min()` reads `kickoff_utc`, and the skipped row did not carry it.
Now the writer stamps it, the file is window-scoped, and this is the rule under test.

The second test is the one that matters for safety: a row with no readable kickoff still refuses, so this is not a
hole that lets any lost row through.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = load('guard_content_not_lost', 'scripts/guard_content_not_lost.py')
backfill = load('backfill_scores', 'scripts/backfill_scores.py')

NOW = '2026-12-16T18:25:00Z'


class ARowThatLeftAtKickoffProvesItLeft(unittest.TestCase):
    def test_a_started_fixture_leaves_without_a_declaration(self):
        base = {'match_key=2026-12-16|17:30|ys:582749|ys:101918':
                {'match_key': '2026-12-16|17:30|ys:582749|ys:101918', 'reason': 'kickoff is in the future',
                 'reason_code': 'not_yet_played', 'kickoff_utc': '2026-12-16T17:30:00Z'}}
        # 2026-12-17 (parent 19:24 EET): this queue leaves at kickoff by design - the row was waiting for the match
        # to start, and it started. That is what `leaves_at_kickoff` says, and it is named per file now rather than
        # assumed for every window-scoped file, because for a list of matches on a screen "it started" proves nothing.
        gone, still = guard.window_scoped_left(list(base), base, NOW, leaves_at_kickoff=True)
        self.assertEqual(gone, list(base))
        self.assertEqual(still, [])

    def test_a_row_with_no_kickoff_cannot_prove_anything_and_still_refuses(self):
        # the key carries no date either, so the row has no clock at all - that is the case this test is about
        base = {'match_key=no-date-here':
                {'match_key': 'no-date-here', 'reason': 'kickoff is in the future',
                 'reason_code': 'not_yet_played'}}
        gone, still = guard.window_scoped_left(list(base), base, NOW, leaves_at_kickoff=True)
        self.assertEqual(gone, [])
        self.assertEqual(still, list(base))

    def test_a_future_fixture_is_not_allowed_to_leave(self):
        base = {'k': {'match_key': 'k', 'kickoff_utc': '2026-12-16T21:00:00Z'}}
        gone, still = guard.window_scoped_left(['k'], base, NOW, leaves_at_kickoff=True)
        self.assertEqual(gone, [])
        self.assertEqual(still, ['k'])

    def test_the_file_is_window_scoped(self):
        self.assertIn('score_backfill.json', guard.WINDOW_SCOPED)

    def test_the_writer_stamps_the_kickoff_it_skipped_on(self):
        import datetime as dt
        now = dt.datetime(2026, 12, 16, 18, 25, tzinfo=dt.timezone.utc)
        cands, skipped = backfill.select(
            [{'match_key': 'k1', 'kickoff_utc': '2026-12-16T21:00:00Z'}], now)
        self.assertEqual(cands, [])
        self.assertEqual(skipped[0]['reason_code'], 'not_yet_played')
        self.assertEqual(skipped[0]['kickoff_utc'], '2026-12-16T21:00:00Z')


if __name__ == '__main__':
    unittest.main()
