"""The fast path is allowed only for paths the centre provably does not touch.

Owner 2026-12-16 21:21 (parent). Prepared isolated, not wired into the workflow yet: the parent asked for the rule
and its tests before the next run's result, with the conservative default - if the build's dependencies are not
bounded, rebuild.

The three cases the parent named:
  * an unrelated change lets the commit go up as it is, with the same bytes;
  * a change to an input or an output forces a build;
  * a second refused push re-runs the same question on the new tip (that is what this function is for - it is asked
    again for every tip, and it has no memory of the last answer).
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('fp', os.path.join(ROOT, 'scripts', 'centre_push_fastpath.py'))
fp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fp)


class TheCentreFastPath(unittest.TestCase):
    def test_an_unrelated_change_lets_the_commit_go_up_as_it_is(self):
        allowed, why = fp.can_fast_forward(['live_history/2026-12-16.jsonl'])
        self.assertTrue(allowed, why)
        self.assertIn('fast-forward', why)

    def test_an_input_change_forces_a_build(self):
        for path in ('match_channels.json', 'live_ticks.json', 'match_live.json',
                     'channel_alias_ar.json', 'channels_frequencies.json'):
            allowed, why = fp.can_fast_forward([path])
            self.assertFalse(allowed, path)
            self.assertIn('rebuild', why)

    def test_an_output_change_forces_a_build(self):
        for path in ('match_center.json', 'match_center.slim.json', 'state.json', 'data/score_backfill.json'):
            allowed, _why = fp.can_fast_forward([path])
            self.assertFalse(allowed, path)

    def test_a_change_to_the_build_or_the_verifier_forces_a_build(self):
        for path in ('scripts/build_match_center.py', 'scripts/push_verify.py', 'scripts/restore_built_centre.py',
                     '.github/workflows/refresh-centre.yml'):
            allowed, _why = fp.can_fast_forward([path])
            self.assertFalse(allowed, path)

    def test_a_path_the_rule_has_never_heard_of_forces_a_build(self):
        allowed, why = fp.can_fast_forward(['some_new_lane/output.json'])
        self.assertFalse(allowed)
        self.assertIn('unknown to this rule', why)

    def test_one_unrelated_path_does_not_cover_a_dangerous_one(self):
        allowed, _why = fp.can_fast_forward(['live_history/2026-12-16.jsonl', 'match_center.json'])
        self.assertFalse(allowed)

    def test_an_empty_change_set_allows_it_and_says_why(self):
        allowed, why = fp.can_fast_forward([])
        self.assertTrue(allowed)
        self.assertIn('nothing for a rebuild', why)

    def test_the_same_question_asked_again_on_a_new_tip_gets_the_same_answer(self):
        # A second refused push asks again with the next tip's paths; the rule keeps no state.
        first, _ = fp.can_fast_forward(['news/ticker.json'])
        second, _ = fp.can_fast_forward(['news/ticker.json'])
        self.assertEqual(first, second)
        self.assertTrue(first)


if __name__ == '__main__':
    unittest.main()
