"""match_live.json is judged on its rows, and only inside a live window.

Owner 2026-12-14 (parent 12:29 Cairo). match_live.json is the file every live screen reads and no gate judged it at
all: scripts/feed_gate/limits.json carried four layers and not this one, so `check_layer_freshness.py --all` passed it
without looking.

The rule the parent set is not "the root must be young". A quiet night has no live window at all, and `data_as_of` on a
quiet night is correctly hours old - a gate that stays red every quiet night is a gate people learn to skip. So:
  - zero live rows -> pass, and print the root's age without judging it;
  - a row in a live window read past 60 minutes -> fail, which is the only thing the number is for;
  - a live window with no read clock at all -> fail, because absent is not fresh.

A gate that never fails on its own case is not a gate, so one of these tests builds the failing state on purpose.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import check_layer_freshness as CLF  # noqa: E402

NOW = __import__('datetime').datetime(2026, 12, 14, 10, 30, tzinfo=__import__('datetime').timezone.utc)


class MatchLiveIsJudgedOnlyInsideALiveWindow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.layer = os.path.join(self.tmp, 'match_live.json')
        self.limits = os.path.join(self.tmp, 'limits.json')
        key = os.path.relpath(self.layer, ROOT).replace(os.sep, '/')
        with open(self.limits, 'w', encoding='utf-8') as fh:
            json.dump({'source_read_stale_after_hours': {key: 1}}, fh)

    def write(self, doc):
        with open(self.layer, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)

    def test_the_real_limits_file_judges_match_live_at_one_hour(self):
        with open(os.path.join(ROOT, 'scripts', 'feed_gate', 'limits.json'), encoding='utf-8') as fh:
            table = json.load(fh)['source_read_stale_after_hours']
        self.assertEqual(1, table.get('match_live.json'), 'the file every live screen reads is judged at one hour')
        self.assertIn('match_live.json', CLF.MANDATORY_LAYERS,
                      'a layer on no call site list is how it went unjudged in the first place')

    def test_a_quiet_night_passes_and_the_root_is_printed_not_judged(self):
        self.write({'rows_live': 0, 'data_as_of': '2026-12-14T02:29:42Z', 'rows': []})
        ok, msg = CLF.check(self.layer, self.limits, now=NOW)
        self.assertTrue(ok, msg)
        self.assertIn('no live window', msg)
        self.assertIn('2026-12-14T02:29:42Z', msg, 'the root age is printed so a quiet night is visible, not hidden')

    def test_a_live_row_read_ninety_minutes_ago_is_red(self):
        self.write({'rows_live': 3, 'data_as_of': '2026-12-14T09:00:00Z', 'rows': []})
        ok, msg = CLF.check(self.layer, self.limits, now=NOW)
        self.assertFalse(ok, 'this is the state the gate exists for: %s' % msg)
        self.assertIn('over the 1.0 hour limit', msg)

    def test_a_live_row_read_thirty_minutes_ago_is_green(self):
        self.write({'rows_live': 3, 'data_as_of': '2026-12-14T10:00:00Z', 'rows': []})
        ok, msg = CLF.check(self.layer, self.limits, now=NOW)
        self.assertTrue(ok, msg)

    def test_a_live_window_with_no_read_clock_is_red(self):
        self.write({'rows_live': 2, 'rows': []})
        ok, msg = CLF.check(self.layer, self.limits, now=NOW)
        self.assertFalse(ok, 'absent is not fresh')
        self.assertIn('no data_as_of', msg)


if __name__ == '__main__':
    unittest.main(verbosity=2)
