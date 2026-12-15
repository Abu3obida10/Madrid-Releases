"""A step that only checks or reports runs even when the step before it fell over.

Owner 2026-12-15 (parent 19:54 Cairo): "a guard that is skipped in exactly the case it was built for is not a guard."
Measured on run 49600079613 (n466): step 9 `State, check, commit, push` failed, and the fingerprint guard that exists
to compare the file the suite measured with the file that was pushed sat right after it with no `if: always()` - so the
one run it exists for was the one run it did not run, and the job failed without saying which file was published.

The rule this pins: after the step that commits and pushes, every remaining step is a check or a report, and every
one of them carries `if: always()`. A step that must not run on failure has to say why in its own name; silence is not
a reason.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
PUSH_NAME = re.compile(r'commit.*push|push', re.I)
RUNS_ON_FAILURE = ('if: always()', 'if: failure()', 'if: cancelled()')
# `read-ys-match-pages` reports a blocked read in a step whose own condition is the read's exit code
# (`steps.read.outputs.exit != '0'`), so it already runs exactly when the read failed. Named here rather than
# loosening the rule for every step.
EXEMPT = {('read-ys-match-pages.yml', 'A blocked read is reported, not retried')}


def steps_of(text):
    """[(name, block)] for each `- name:` step in a workflow, block ending at the next step or the file end."""
    lines = text.splitlines()
    starts = [i for i, ln in enumerate(lines) if re.match(r'\s*- name:', ln)]
    out = []
    for n, i in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        name = lines[i].split('- name:', 1)[1].strip()
        out.append((name, '\n'.join(lines[i:end])))
    return out


class AGuardAfterAFailureStillRuns(unittest.TestCase):
    def test_every_step_after_the_push_carries_if_always(self):
        offenders = []
        for fn in sorted(os.listdir(WORKFLOWS)):
            if not fn.endswith(('.yml', '.yaml')):
                continue
            with open(os.path.join(WORKFLOWS, fn), encoding='utf-8') as fh:
                text = fh.read()
            steps = steps_of(text)
            push_at = None
            for i, (name, _block) in enumerate(steps):
                if PUSH_NAME.search(name):
                    push_at = i
            if push_at is None:
                continue
            for name, block in steps[push_at + 1:]:
                if not any(tag in block for tag in RUNS_ON_FAILURE) and (fn, name) not in EXEMPT:
                    offenders.append('%s :: %s' % (fn, name))
        self.assertEqual([], offenders, 'these steps are skipped when the push step fails: %s' % offenders)

    def test_the_fingerprint_guard_is_one_of_them(self):
        with open(os.path.join(WORKFLOWS, 'refresh-channels-30.yml'), encoding='utf-8') as fh:
            text = fh.read()
        steps = dict(steps_of(text))
        block = steps.get('The file the suite measured is the file that was pushed')
        self.assertIsNotNone(block, 'the fingerprint guard is gone from the channels lane')
        self.assertIn('if: always()', block)


if __name__ == '__main__':
    unittest.main()
