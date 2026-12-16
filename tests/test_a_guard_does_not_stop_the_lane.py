"""A guard that goes red must not stop the lane that carries the data.

Parent 2026-12-16 13:14 (Cairo): "الحارس يفشل بصوت، وخطوات البيانات اللي بعده تكمل" - the guard stays red, the data
still goes out. file_manifest_guard is not this lane's defect: it says the worker does not serve a repo file, and the
lane that noticed has a dataset to publish.

Two shapes count as doing it right, and both are checked here:
  * guards-worker.yml runs every guard in a loop that collects failures and exits once at the end, so one red guard
    cannot stop the next one;
  * a data lane marks the guard step `continue-on-error: true` and reports the outcome in a later `if: always()`
    step, so the run is still red after the publish.

A guard that is red and also silences the rest of the lane is the worst of both: nothing published and nothing else
measured.
"""
import io
import os
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, '.github', 'workflows')
LANES = ('refresh-team-numbers.yml', 'refresh-stats.yml')


def load(name):
    return yaml.safe_load(io.open(os.path.join(WF, name), encoding='utf-8'))


def guard_steps(doc):
    for jn, job in (doc.get('jobs') or {}).items():
        steps = job.get('steps') or []
        for i, s in enumerate(steps):
            if 'file_manifest_guard.py' in str(s.get('run') or ''):
                yield jn, i, steps, s


def test_a_data_lane_does_not_stop_at_the_guard():
    for name in LANES:
        found = False
        for jn, i, steps, s in guard_steps(load(name)):
            found = True
            assert s.get('continue-on-error') is True, (
                '%s job %s: the manifest guard is a plain step, so a red guard stops the publish below it' % (name, jn))
            later = steps[i + 1:]
            verdict = [x for x in later if x.get('if') == 'always()']
            assert verdict, (
                '%s job %s: the guard cannot block any more, but nothing reports its outcome, so the run would go '
                'green with a red guard' % (name, jn))
            assert 'steps.manifest_guard.outcome' in str(verdict[-1].get('run') or ''), (
                '%s job %s: the always() step does not read the guard outcome' % (name, jn))
        assert found, '%s no longer runs file_manifest_guard - if that is intended, drop it from LANES' % name


def test_the_guard_lane_collects_failures_instead_of_stopping():
    s = io.open(os.path.join(WF, 'guards-worker.yml'), encoding='utf-8').read()
    assert 'while IFS= read -r line' in s, 'guards-worker.yml no longer loops over its guard list'
    assert 'exit $rc' in s, 'guards-worker.yml does not exit on the collected rc'


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
