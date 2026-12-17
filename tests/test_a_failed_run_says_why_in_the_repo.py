#!/usr/bin/env python3
"""A failed centre run must say why in a file in the repo, not only in a log that needs a token to read.

Owner 2026-12-17 (parent 22:05 Cairo): the run log needs actions:read and this lane's token has neither that nor
actions:write (measured: 403 on /actions/jobs/<id>/logs and 403 on cancelling a stuck run), so a failed run could only
be guessed at from step durations. The closing number is "first failing run, read the reason from a file in the repo".
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# both lanes that publish a served file: the centre, and the deep dataset whose index carries a second score
WORKFLOWS = [os.path.join(ROOT, '.github', 'workflows', name)
             for name in ('refresh-centre.yml', 'refresh-match-details.yml')]


class EveryStepIsCaptured(unittest.TestCase):
    def setUp(self):
        with open(WORKFLOWS[0], encoding='utf-8') as fh:
            self.text = fh.read()

    def _each(self):
        for path in WORKFLOWS:
            with open(path, encoding='utf-8') as fh:
                yield path, fh.read()

    def test_every_step_tees_its_output_into_one_file(self):
        self.assertIn('exec > >(tee -a "$RUNNER_TEMP/job.log") 2>&1', self.text)
        # BASH_ENV is not set by the runner, and `>> "$BASH_ENV"` under `set -u` is an unbound variable: that step
        # failed, skipped the checkout, and took the lane red on runs 3707 and 3708. It is exported through GITHUB_ENV.
        self.assertIn('>> "$GITHUB_ENV"', self.text)
        commands = [ln.strip() for ln in self.text.splitlines()
                    if not ln.strip().startswith('#') and '>> "$BASH_ENV"' in ln]
        self.assertEqual(commands, [], 'a step must not append to $BASH_ENV: the runner does not set it')

    def test_a_failed_run_writes_the_tail_into_the_repo(self):
        self.assertIn('health/last_build_failure.txt', self.text)
        self.assertIn('tail -n 200 "$RUNNER_TEMP/job.log"', self.text)
        # and pushes it, or the file never reaches a reader
        self.assertIn('git push --quiet origin HEAD:main', self.text)

    def test_both_publishing_lanes_capture_and_publish_their_own_failure(self):
        for path, text in self._each():
            with self.subTest(workflow=os.path.basename(path)):
                self.assertIn('exec > >(tee -a "$RUNNER_TEMP/job.log") 2>&1', text)
                self.assertIn('>> "$GITHUB_ENV"', text)
                self.assertIn('health/last_build_failure', text)
                self.assertIn('actions/upload-artifact@v4', text)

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
