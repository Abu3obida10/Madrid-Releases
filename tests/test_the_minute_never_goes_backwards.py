#!/usr/bin/env python3
"""Two rules the live-history file was missing, both measured on 2026-12-19.

Owner 2026-12-19 20:16 Cairo:
  «الدقيقة عمرها ما تنزل. لو المصدر رجّع رقم أقل من آخر دقيقة معروفة لنفس الماتش → الرقم الأقل بيتجاهل، والصف يحمل
   minute_rejected + minute_kept.»
  «قايمة الحالات مقفولة. القيمة اللي مش في القايمة بتتحوّل أو بتتسجّل كـUNKNOWN مع الأصل.»

Measured in live_history/2026-12-19.jsonl, window after 16:00Z:
  * `2026-12-19|16:00|ys:101667|ys:165110` HT at minute 45, then LIVE at minute 1.
  * `2026-12-19|16:00|ys:316657|ys:320835` and `|ys:8637|ys:4678` back at 45, status_text Live.
  * one line carried `scheduled` (lowercase, status_text null) beside `NS` - a second spelling of one state.
"""
import importlib.util
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'record_live_history.py')
spec = importlib.util.spec_from_file_location('rlh', SCRIPT)
rlh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rlh)


class TheStatusIsOneOfFiveWords(unittest.TestCase):
    def test_scheduled_is_ns(self):
        self.assertEqual(rlh.status_word('scheduled'), ('NS', 'scheduled'))

    def test_the_canonical_spellings_pass_through_unchanged(self):
        for w in ('LIVE', 'HT', 'FT', 'NS', 'DELAYED'):
            self.assertEqual(rlh.status_word(w), (w, None))

    def test_a_word_outside_the_list_is_unknown_and_keeps_what_it_was(self):
        self.assertEqual(rlh.status_word('abandoned'), ('UNKNOWN', 'abandoned'))

    def test_no_status_is_no_status(self):
        self.assertEqual(rlh.status_word(None), (None, None))
        self.assertEqual(rlh.status_word('  '), (None, None))

    def test_the_line_carries_the_raw_word_only_when_it_changed(self):
        rec = rlh.line_for({'match_key': 'k', 'status': 'scheduled', 'minute': 3}, 'ts')
        self.assertEqual(rec['status'], 'NS')
        self.assertEqual(rec['status_text_raw'], 'scheduled')
        rec2 = rlh.line_for({'match_key': 'k', 'status': 'LIVE', 'minute': 3}, 'ts')
        self.assertNotIn('status_text_raw', rec2)


class TheMinuteNeverGoesBackwards(unittest.TestCase):
    def test_a_lower_minute_is_refused_and_the_line_says_both_numbers(self):
        rec = rlh.line_for({'match_key': 'k', 'status': 'LIVE', 'minute': 1}, 'ts', prev_minute=45)
        self.assertEqual(rec['minute'], 45, 'the kept minute is the higher one')
        self.assertEqual(rec['minute_rejected'], 1)
        self.assertEqual(rec['minute_kept'], 45)

    def test_a_standing_minute_is_marked_stale(self):
        rec = rlh.line_for({'match_key': 'k', 'status': 'LIVE', 'minute': 45}, 'ts', prev_minute=45)
        self.assertEqual(rec['minute'], 45)
        self.assertTrue(rec['minute_stale'])
        self.assertNotIn('minute_rejected', rec)

    def test_a_forward_minute_is_recorded_plainly(self):
        rec = rlh.line_for({'match_key': 'k', 'status': 'LIVE', 'minute': 52}, 'ts', prev_minute=45)
        self.assertEqual(rec['minute'], 52)
        self.assertNotIn('minute_stale', rec)
        self.assertNotIn('minute_rejected', rec)

    def test_the_previous_minute_comes_from_the_history_itself(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.jsonl')
            with open(p, 'w', encoding='utf8') as fh:
                fh.write(json.dumps({'match_key': 'a', 'minute': 45}) + '\n')
                fh.write(json.dumps({'match_key': 'a', 'minute': 52}) + '\n')
                fh.write(json.dumps({'match_key': 'b', 'minute': 10}) + '\n')
                fh.write('not json\n')
            prev = rlh.last_minutes(p)
            self.assertEqual(prev, {'a': 52, 'b': 10})

    def test_an_empty_window_is_not_measured_rather_than_zero(self):
        src = open(SCRIPT, encoding='utf8').read()
        self.assertIn('not_measured', src)
        self.assertIn('0 row(s) in play, so nothing was recorded and nothing was measured', src)


if __name__ == '__main__':
    unittest.main()
