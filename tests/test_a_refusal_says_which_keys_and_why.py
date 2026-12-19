"""A refusal names the keys it refused and the field that made each one refused.

Owner 2026-12-19 (parent 17:40 EET): match-channels-file runs #509-#511 failed on `guard_content_not_lost` with
`refused_values: absent: the guard printed no line under its refusal` for a refusal that named four keys. Two defects
in one place: the guard prints its keys ABOVE the verdict sentence, and the trace reader only looked below it; and the
guard printed the keys without saying what was missing on each row.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_content_not_lost as G  # noqa: E402
import write_the_content_refusal as W  # noqa: E402

REFUSAL = """content guard: window 210 min from debug (a row inside it may not leave)
content guard: this commit removes 4 key(s) that origin/main carries, in 1 file(s)
  match_channels.json (match_keyed): {'total': 4}
    missing 2026-12-19|15:00|ys:1|ys:2  <- INSIDE the 210 min window, may not leave: status says 'live'
    missing 2026-12-19|15:30|ys:3|ys:4  <- INSIDE the 210 min window, may not leave: no final score on the row
content guard: REFUSED - 4 key(s) may not leave: nothing on the row proves it is over, and the commit does not declare it.
"""


class TheTraceKeepsTheKeys(unittest.TestCase):
    def test_the_keys_printed_above_the_verdict_are_kept(self):
        guard, sentence, values, _raw = W.refusal(REFUSAL)
        self.assertEqual(guard, 'guard_content_not_lost')
        self.assertIn('REFUSED', sentence)
        self.assertEqual(len(values), 3, values)
        self.assertTrue(any('ys:1|ys:2' in v for v in values), values)
        self.assertTrue(any('ys:3|ys:4' in v for v in values), values)

    def test_a_refusal_with_no_values_still_says_so(self):
        # Owner 2026-12-19 (parent 22:31 EET): the contract changed on purpose. A refusal with no values is no longer
        # written as `absent` and passed; the file says `refusal_without_values` and the run fails on it, so a silent
        # refusal cannot look like a quiet one. The test moves with the contract, the reader does not weaken.
        guard, _sentence, values, raw = W.refusal('content guard: REFUSED - 1 key(s) may not leave: x\n')
        self.assertEqual(values, [])
        self.assertEqual(guard, 'guard_content_not_lost')
        self.assertEqual(W.status_of(guard, values), 'refusal_without_values')
        self.assertTrue(raw, 'the raw output around the refusal is kept even when the guard printed no values')


class TheReasonForEachKey(unittest.TestCase):
    def test_a_live_status_is_named(self):
        said = G.why_the_row_is_not_over({'status': 'live'})
        self.assertIn("status says 'live'", said)

    def test_a_missing_score_is_named(self):
        said = G.why_the_row_is_not_over({'status': 'FT'})
        self.assertIn('no final score', said)

    def test_no_status_is_named(self):
        said = G.why_the_row_is_not_over({'score': {'home': 1, 'away': 1}})
        self.assertIn('states no status', said)

    def test_a_key_origin_main_does_not_carry_is_named(self):
        self.assertIn('no row in origin/main', G.why_the_row_is_not_over(None))
