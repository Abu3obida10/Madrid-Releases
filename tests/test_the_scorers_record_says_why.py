"""The scorers lane's own record has to say why it failed, not that it failed.

Measured 2026-12-15 on run #84: the refresh step failed, the status step ran and committed
health/match_scorers_status.json with reason "no reason recorded by the step". The lane had been failing for twenty
hours and its own record never said why. The cause is bash: the retry loop ends in a bare `exit 1`, and `exit` does
not fire an ERR trap, so the trap that writes $RUNNER_TEMP/ms_reason.txt never ran.

These tests read the workflow that ships and run its own trap lines, so they fail if the trap is removed, if it
stops covering `exit`, or if the status step stops reading the file it writes.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-match-scorers.yml')
WRITER = os.path.join(ROOT, 'scripts', 'write_match_scorers_status.py')


def refresh_step():
    doc = yaml.safe_load(open(WORKFLOW, encoding='utf-8'))
    for job in doc['jobs'].values():
        for step in job.get('steps') or []:
            if str(step.get('name', '')).startswith('Refresh, state, commit, push'):
                return step
    raise AssertionError('the refresh step is gone from refresh-match-scorers.yml')


def status_step():
    doc = yaml.safe_load(open(WORKFLOW, encoding='utf-8'))
    for job in doc['jobs'].values():
        for step in job.get('steps') or []:
            if 'says when it looked' in str(step.get('name', '')):
                return step
    raise AssertionError('the status step is gone from refresh-match-scorers.yml')


def trap_lines():
    return [l for l in refresh_step()['run'].splitlines() if l.strip().startswith('trap ')]


class TheTrapCoversExit(unittest.TestCase):
    def test_an_exit_trap_is_declared(self):
        exits = [l for l in trap_lines() if ' EXIT' in l]
        self.assertEqual(len(exits), 1, 'the step needs exactly one EXIT trap, got %r' % trap_lines())

    def test_the_exit_trap_writes_the_reason_file(self):
        exits = [l for l in trap_lines() if ' EXIT' in l][0]
        self.assertIn('ms_reason.txt', exits)

    def test_a_bare_exit_1_writes_the_reason_file(self):
        """The trap the workflow ships, run against the exact failure that produced the empty reason."""
        exits = [l for l in trap_lines() if ' EXIT' in l][0]
        body = exits.strip()[len('trap '):].rsplit(' EXIT', 1)[0]
        script = 'set -euo pipefail\n' + 'trap ' + body + ' EXIT\nexit 1\n'
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, RUNNER_TEMP=d)
            proc = subprocess.run(['bash', '-c', script], env=env, capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            path = os.path.join(d, 'ms_reason.txt')
            self.assertTrue(os.path.exists(path), 'a bare exit 1 left no reason file; stderr=%r' % proc.stderr)
            self.assertIn('exit 1', open(path, encoding='utf-8').read())

    def test_the_retry_loop_writes_a_reason_before_its_own_exit(self):
        run = refresh_step()['run']
        tail = run[run.rindex('done'):]
        self.assertIn('ms_reason.txt', tail,
                      'the loop ends in `exit 1` with no reason written; the EXIT trap is the backstop, not the message')
        self.assertLess(tail.index('ms_reason.txt'), tail.index('exit 1'))


class TheStatusStepReadsIt(unittest.TestCase):
    def test_the_failed_branch_passes_the_reason_file(self):
        run = status_step()['run']
        self.assertIn('--reason-file "$RUNNER_TEMP/ms_reason.txt"', run)

    def test_the_writer_puts_the_file_contents_in_reason(self):
        with tempfile.TemporaryDirectory() as d:
            reason = os.path.join(d, 'ms_reason.txt')
            open(reason, 'w', encoding='utf-8').write('exit 1 at line 100\n')
            out = os.path.join(d, 'status.json')
            proc = subprocess.run([sys.executable, WRITER, '--write', '--step', 'refresh',
                                   '--reason-file', reason, '--path', out],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            doc = json.load(open(out, encoding='utf-8'))
            self.assertEqual(doc['reason'], 'exit 1 at line 100')
            self.assertFalse(doc['ok'])
            self.assertIsNone(doc['last_success_utc'])

    def test_a_missing_reason_file_still_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'status.json')
            proc = subprocess.run([sys.executable, WRITER, '--write', '--step', 'refresh',
                                   '--reason-file', os.path.join(d, 'absent.txt'), '--path', out],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            doc = json.load(open(out, encoding='utf-8'))
            self.assertEqual(doc['reason'], 'no reason recorded by the step')


if __name__ == '__main__':
    unittest.main()
