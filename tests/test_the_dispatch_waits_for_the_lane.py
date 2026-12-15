"""A dispatch asks the lane whether it is already working, and every cadence carries the run it was measured from.

Owner 2026-12-15 (parent 19:19 Cairo), after the count: in the last 500 runs the repo sent 160 dispatches by hand and
34 were cancelled before they started - `refresh-match-details` 23 sent, 17 cancelled, against a 300 s cadence and a
longest successful run of 1820 s. GitHub keeps one running run plus one queued run, so the third dispatch cancels the
queued one and the lane spends its day starting and dying.

This pins the four things the owner asked for:
  1. the check comes BEFORE the POST in `dispatchDue`, so a lane with a run in flight is never sent a second one;
  2. the cadence of every lane is at least its own measured run, and the measurement is written beside the plan;
  3. the decision is recorded for both outcomes, so "how many found the lane busy" is a number on /debug;
  4. a patch script that is run twice changes nothing the second time.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import apply_dispatch_guard_patch as GUARD  # noqa: E402
import apply_goal_marker_patch as MARKERS  # noqa: E402
import set_a_lane_cadence as CADENCE  # noqa: E402

PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')

# measured from the Actions API on 2026-12-15 17:27Z over each lane's last 40 successful runs
MEASURED = {
    'refresh-match-details': 1820,
    'refresh-centre': 872,
    'refresh-stats': 126,
    'live-goals': 148,
    'live-lane-mirror': 244,
    'refresh-match-scorers': 1344,
}


def payload_text():
    with open(PAYLOAD, encoding='utf-8') as f:
        return f.read()


def dispatch_due_body(src):
    """The `dispatchDue` method, from its declaration to the closing brace of the method."""
    i = src.index('async dispatchDue(now){')
    depth, j = 0, i
    while j < len(src):
        if src[j] == '{':
            depth += 1
        elif src[j] == '}':
            depth -= 1
            if depth == 0:
                return src[i:j + 1]
        j += 1
    raise AssertionError('dispatchDue has no closing brace')


class TheDispatchWaitsForTheLane(unittest.TestCase):
    def test_the_payload_carries_the_check(self):
        self.assertIn('async function __laneBusy(wf)', payload_text())

    def test_the_check_comes_before_the_post(self):
        body = dispatch_due_body(payload_text())
        ask = body.index('__laneBusy(p.wf)')
        post = body.index('/dispatches')
        self.assertLess(ask, post, 'the lane is asked only after the dispatch was already sent')

    def test_a_busy_lane_is_skipped_rather_than_sent(self):
        body = dispatch_due_body(payload_text())
        held = body[body.index('__laneBusy(p.wf)'):body.index('/dispatches')]
        self.assertIn('continue', held, 'a lane with a run in flight must skip the POST, not fall through to it')
        self.assertIn("rec.decision='held'", held)

    def test_a_queued_run_that_never_started_is_recorded_as_superseded(self):
        src = payload_text()
        self.assertIn("x.conclusion === 'cancelled' && !x.run_started_at", src)
        self.assertIn('superseded', src)

    def test_both_decisions_are_counted_on_debug(self):
        src = payload_text()
        self.assertIn('counts:(this.st.dspCounts||', src)
        self.assertIn('log:(this.st.dspLog||[]).slice(-20)', src)
        self.assertIn("st.dspCounts.held += 1", src)
        self.assertIn("st.dspCounts.sent += 1", src)


class TheCadenceIsTheMeasuredRun(unittest.TestCase):
    def test_no_lane_is_dispatched_faster_than_its_own_longest_successful_run(self):
        plan = dict(CADENCE.lanes(payload_text()))
        for lane, floor_s in MEASURED.items():
            if lane not in plan:
                continue
            self.assertGreaterEqual(
                plan[lane], floor_s,
                '%s is dispatched every %d s and its longest successful run measured %d s' % (lane, plan[lane], floor_s),
            )

    def test_the_plan_carries_the_measurement_it_was_computed_from(self):
        src = payload_text()
        i = src.index('const DSP_PLAN=[')
        comment = src[max(0, i - 1200):i]
        self.assertIn('Measured 2026-12-15', comment)
        self.assertIn('1820 s', comment, 'the number refresh-match-details was set from is not written down')


class ThePatchScriptsAreIdempotent(unittest.TestCase):
    def test_the_marker_patch_run_twice_changes_nothing(self):
        once = MARKERS.apply(MARKERS.apply(payload_text()))
        self.assertEqual(once, payload_text())

    def test_the_dispatch_patch_run_twice_changes_nothing(self):
        once = GUARD.apply(GUARD.apply(payload_text()))
        self.assertEqual(once, payload_text())

    def test_the_marker_patch_refuses_a_payload_it_does_not_understand(self):
        with self.assertRaises(SystemExit):
            MARKERS.apply('const BUILD="x";\n')

    def test_the_dispatch_patch_refuses_a_payload_it_does_not_understand(self):
        with self.assertRaises(SystemExit):
            GUARD.apply('const BUILD="x";\n')


if __name__ == '__main__':
    unittest.main()
