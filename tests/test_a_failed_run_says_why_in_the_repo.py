#!/usr/bin/env python3
"""A failed centre run must say why in a file in the repo, not only in a log that needs a token to read.

Owner 2026-12-17 (parent 22:05 Cairo): the run log needs actions:read and this lane's token has neither that nor
actions:write (measured: 403 on /actions/jobs/<id>/logs and 403 on cancelling a stuck run), so a failed run could only
be guessed at from step durations. The closing number is "first failing run, read the reason from a file in the repo".
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml')


class EveryStepIsCaptured(unittest.TestCase):
    def setUp(self):
        with open(WORKFLOW, encoding='utf-8') as fh:
            self.text = fh.read()

    def test_every_step_tees_its_output_into_one_file(self):
        self.assertIn('$BASH_ENV', self.text)
        self.assertIn('exec > >(tee -a "$RUNNER_TEMP/job.log") 2>&1', self.text)

    def test_a_failed_run_writes_the_tail_into_the_repo(self):
        self.assertIn('health/last_build_failure.txt', self.text)
        self.assertIn('tail -n 200 "$RUNNER_TEMP/job.log"', self.text)
        # and pushes it, or the file never reaches a reader
        self.assertIn('git push --quiet origin HEAD:main', self.text)

    def test_the_log_is_also_an_artifact(self):
        self.assertIn('actions/upload-artifact@v4', self.text)
        self.assertIn('${{ runner.temp }}/job.log', self.text)

    def test_the_published_log_cannot_carry_the_push_token(self):
        # `set -x` in a step that pushes prints the token into a log this repo then publishes. Comments may name it;
        # a command may not.
        commands = [ln.strip() for ln in self.text.splitlines() if ln.strip().startswith('set -x')]
        self.assertEqual(commands, [])


if __name__ == '__main__':
    unittest.main()
