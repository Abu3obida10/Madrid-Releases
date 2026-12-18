"""A record step that fails to write is not allowed to fail silently.

Owner 2026-12-18 (parent 08:23 Cairo): «لو الكتابة فشلت، الخطوة تطبع السطر في اللوج وتعيد محاولة واحدة، وبعدها تفشل
الرن (الفشل الحقيقي مش بيتوه).» Both lanes that write the record of a failed run carried `continue-on-error: true`, so
the one case that matters - the record could not be written, which is the case that leaves a red run with no reason -
was the one case with no trace.

Two things are pinned here:
  * the step: no `continue-on-error`, one retry, the reason in the log either way;
  * the guard's exit codes, because "recorded a failure" (1, the report signal guards.yml reads) must not be what
    fails the run - only "could not measure" (3) is.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_a_failed_run_is_recorded as g  # noqa: E402

STEP = 'Write the record of a failed run, if there is one'
LANES = ('.github/workflows/refresh-centre.yml', '.github/workflows/refresh-match-details.yml')


def step_lines(relative):
    """The lines of the step named STEP, from its `- name:` line to the next `- ` step at the same depth."""
    with open(os.path.join(ROOT, relative), encoding='utf-8') as handle:
        lines = handle.read().splitlines()
    start = [i for i, ln in enumerate(lines) if ln.strip() == '- name: ' + STEP][0]
    end = start + 1
    while end < len(lines) and not lines[end].startswith('      - '):
        end += 1
    return lines[start:end]


class TheRecordStepIsNotSwallowed(unittest.TestCase):
    def test_the_step_does_not_pass_when_it_fails(self):
        for lane in LANES:
            code = [ln for ln in step_lines(lane) if not ln.strip().startswith('#')]
            self.assertFalse([ln for ln in code if 'continue-on-error' in ln],
                             '%s: the record step still passes when the record cannot be written' % lane)

    def test_the_step_tries_twice_and_says_why(self):
        for lane in LANES:
            # the comments in the step discuss the flag; only the commands run
            body = '\n'.join(ln for ln in step_lines(lane) if not ln.strip().startswith('#'))
            self.assertEqual(2, body.count('--report-recorded-as-success'),
                             '%s: one attempt and one retry, both in the mode that fails the run' % lane)
            self.assertIn('retrying once', body, '%s: the retry is not announced in the log' % lane)


class TheGuardSaysWhichFailureItIs(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, 'health', 'failures'), exist_ok=True)

    def run_guard(self, argv, runs=None, boom=None):
        with mock.patch.object(g, 'recorded_run', lambda root: None), \
                mock.patch.object(g, 'failed_runs', boom or (lambda wf, n: runs or [])), \
                mock.patch.object(g, 'failed_steps', lambda rid: ['Rebuild, state, commit, push']), \
                mock.patch.object(g, 'error_lines', lambda rid: []):
            return g.main(['--root', self.root] + argv)

    def a_failed_run(self):
        return [{'id': 424242, 'created_at': '2026-12-18T00:00:00Z', 'head_sha': 'abcdef12'}]

    def test_a_recorded_failure_is_the_report_signal_by_default(self):
        self.assertEqual(1, self.run_guard([], runs=self.a_failed_run()),
                         'guards.yml reads this exit code as "a failure had no record"')

    def test_a_recorded_failure_does_not_fail_a_step_that_asked_for_the_report_mode(self):
        self.assertEqual(0, self.run_guard(['--report-recorded-as-success'], runs=self.a_failed_run()))

    def test_a_run_list_that_cannot_be_read_anywhere_is_not_a_pass(self):
        def boom(wf, n):
            raise RuntimeError('HTTP 403')

        self.assertEqual(3, self.run_guard(['--report-recorded-as-success'], boom=boom),
                         'a guard that measured nothing must not report success')

    def test_nothing_to_record_is_success_in_both_modes(self):
        self.assertEqual(0, self.run_guard([], runs=[]))
        self.assertEqual(0, self.run_guard(['--report-recorded-as-success'], runs=[]))


if __name__ == '__main__':
    unittest.main()
