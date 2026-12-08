"""Every step in every workflow is one this repo can see, and the ones that decide are ones that can run.

Owner 2026-12-08 (parent): a test in this repo found its step with a regex that assumed `run:` came directly under
`- name:`. A commit put an `if:` between them and the test stopped matching - it did not fail, it silently stopped
judging anything, and the push loop it guards ran unguarded for a night while the suite stayed green. A guard that
cannot see its target is worse than no guard, because it leaves a green behind.

So this walks every workflow file and asks four questions about the file itself, none of which needs a run:
  1. can the reader see every step the file contains (parsed count against a raw count of step starts);
  2. does every step have something to execute (a body or an action);
  3. is every condition on a step satisfiable - a step gated on `steps.<id>.outputs.<name>` needs that id defined
     earlier in the same job, and that step needs to actually produce <name>, in its own body or in a script it
     calls with --github-output;
  4. does every script and test module a step names exist in the repo.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import workflow_steps as W  # noqa: E402

STEP_START = re.compile(r'^\s*- (?:name|uses|run|id):')
OUTPUT_REF = re.compile(r'steps\.([A-Za-z0-9_-]+)\.outputs\.([A-Za-z0-9_-]+)')
SCRIPT = re.compile(r'scripts/([A-Za-z0-9_./-]+\.py)')
TEST_MODULE = re.compile(r'tests\.(test_[a-z0-9_]+)')


def workflows():
    return sorted(f for f in os.listdir(WORKFLOWS) if f.endswith('.yml'))


def parsed(name):
    return W.steps(os.path.join(WORKFLOWS, name))


class ReaderSeesEveryStep(unittest.TestCase):
    def test_the_reader_sees_every_step_the_file_contains(self):
        for name in workflows():
            raw = [ln for ln in open(os.path.join(WORKFLOWS, name), encoding='utf-8').read().splitlines()
                   if STEP_START.match(ln)]
            steps = parsed(name)
            self.assertEqual(len(steps), len(raw),
                             '%s: the reader found %d steps and the file starts %d. A step the reader cannot see '
                             'is a step no test in this repo is judging.' % (name, len(steps), len(raw)))
            self.assertTrue(steps, '%s: no steps parsed at all' % name)

    def test_every_step_has_something_to_execute(self):
        for name in workflows():
            for st in parsed(name):
                where = '%s:%d (%s)' % (name, st['line'], st['name'] or st['id'] or 'unnamed')
                if st['uses']:
                    self.assertTrue(st['uses'].strip(), '%s: uses is empty' % where)
                    continue
                self.assertIsNotNone(st['run'], '%s: neither a run body nor an action' % where)
                self.assertTrue(st['run'].strip(), '%s: the run body is empty' % where)


class ConditionsCanBeSatisfied(unittest.TestCase):
    """A step gated on an output nobody sets never runs, and nothing in the run says so."""

    def test_every_step_output_a_condition_reads_is_produced_by_an_earlier_step(self):
        for name in workflows():
            steps = parsed(name)
            by_job = {}
            for st in steps:
                by_job.setdefault(st['job'], []).append(st)
            for job, group in by_job.items():
                for pos, st in enumerate(group):
                    if not st['if_']:
                        continue
                    for sid, out in OUTPUT_REF.findall(st['if_']):
                        earlier = [s for s in group[:pos] if s['id'] == sid]
                        self.assertTrue(earlier,
                                        '%s:%d (%s): `if:` reads steps.%s.outputs.%s but no earlier step in job %r '
                                        'has id %r, so this step can never run'
                                        % (name, st['line'], st['name'] or 'unnamed', sid, out, job, sid))
                        producer = earlier[-1]
                        self.assertTrue(self._produces(producer, out),
                                        '%s:%d (%s): `if:` reads %s.outputs.%s and the step never writes %s= '
                                        'to GITHUB_OUTPUT, so the condition is never true'
                                        % (name, st['line'], st['name'] or 'unnamed', sid, out, out))

    @staticmethod
    def _produces(step, out):
        body = step['run'] or ''
        if step['uses']:
            return True  # an action's outputs are the action's business, not readable from here
        if re.search(r'(^|[^A-Za-z0-9_])%s=' % re.escape(out), body, re.M):
            return True
        # the step may hand its outputs to a script: follow the script it calls with --github-output
        if 'GITHUB_OUTPUT' in body or '--github-output' in body:
            for rel in SCRIPT.findall(body):
                path = os.path.join(ROOT, 'scripts', rel)
                if not os.path.exists(path):
                    continue
                with open(path, encoding='utf-8') as fh:
                    src = fh.read()
                if re.search(r'(^|[^A-Za-z0-9_])%s=' % re.escape(out), src, re.M):
                    return True
        return False


class WhatAStepNamesExists(unittest.TestCase):
    def test_every_script_a_step_runs_is_in_the_repo(self):
        missing = []
        for name in workflows():
            for st in parsed(name):
                for rel in SCRIPT.findall(st['run'] or ''):
                    if not os.path.exists(os.path.join(ROOT, 'scripts', rel)):
                        missing.append('%s:%d runs scripts/%s' % (name, st['line'], rel))
        self.assertEqual(missing, [], 'a step runs a script that is not in the repo:\n' + '\n'.join(missing))

    def test_every_test_module_a_step_runs_exists(self):
        missing = []
        for name in workflows():
            for st in parsed(name):
                for mod in TEST_MODULE.findall(st['run'] or ''):
                    if not os.path.exists(os.path.join(ROOT, 'tests', mod + '.py')):
                        missing.append('%s:%d runs %s' % (name, st['line'], mod))
        self.assertEqual(missing, [], 'a step runs a test module that is not in the repo:\n' + '\n'.join(missing))


if __name__ == '__main__':
    unittest.main()
