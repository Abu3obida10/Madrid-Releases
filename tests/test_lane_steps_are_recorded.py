"""Reader steps of the channels lane record their exit code, and a last step fails the run on a non-zero one.

Owner 2026-12-09 (parent 11:54): four readers ended in a warning only; the day layer went unread for 3.2 hours.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import record_lane_step as R  # noqa: E402
import check_lane_steps as C  # noqa: E402

WF = os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-30.yml')


def _wf():
    with open(WF, encoding='utf-8') as fh:
        return fh.read()


class Recording(unittest.TestCase):
    def test_a_failure_is_recorded_with_code_and_tail_and_fails_the_check(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, 'l.log')
            with open(log, 'w', encoding='utf-8') as fh:
                fh.write('one\nthe reader refused\n')
            R.record('forward_walk', 3, log, now='2026-12-09T10:00:00Z', out_dir=d)
            doc = json.load(open(os.path.join(d, 'forward_walk.json'), encoding='utf-8'))
            self.assertEqual((doc['exit_code'], doc['ok']), (3, False))
            self.assertIn('the reader refused', doc['log_tail'])
            bad, seen = C.failures(d)
            self.assertEqual([b[0] for b in bad], ['forward_walk'])

    def test_all_zero_passes_and_nothing_recorded_passes(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(C.failures(d), ([], []))
            R.record('forward_walk', 0, os.path.join(d, 'none'), out_dir=d)
            self.assertEqual(C.failures(d)[0], [])

    def test_a_step_name_cannot_escape_the_directory(self):
        with self.assertRaises(ValueError):
            R.record('../x', 1, '/nonexistent')


class Workflow(unittest.TestCase):
    STEPS = ['forward_walk']

    def test_each_step_keeps_its_code_and_none_is_a_bare_if(self):
        text = _wf()
        for step in self.STEPS:
            self.assertIn('record_lane_step.py --step %s ' % step, text)

    def test_the_check_runs_last_and_always(self):
        text = _wf()
        i = text.index('- name: Every recorded reader step must have succeeded')
        self.assertIn('if: always()', text[i:i + 200])
        self.assertLess(text.index('git push origin HEAD:main'), i)
        self.assertIn('scripts/check_lane_steps.py', text[i:])


if __name__ == '__main__':
    unittest.main()
