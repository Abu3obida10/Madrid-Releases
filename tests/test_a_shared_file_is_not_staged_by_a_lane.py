"""A lane does not stage a file another lane writes - and the list of lanes that still do may only shrink.

Owner 2026-12-18 (parent 07:13 EET). `state.json` is written by every lane that runs make_state.py and
`health/write_attempts/*` by whichever lane ran last. A lane that stages them commits another lane's work, and every
rebase onto the moving main conflicts in them instead of publishing: the centre lane lost five attempts to
`CONFLICT (content): Merge conflict in state.json`, each finding main five commits ahead, and stayed unpublished for
78 minutes from 03:49:13Z. match-channels-file fell in the same step.

The fix is the same one line in every lane, and sixteen lanes still carry the debt. This test is a ratchet rather
than a wall: scripts/shared_file_staging_baseline.txt names the sixteen, and the suite fails in exactly two cases -
a workflow that is not listed and stages one of the two files (the number may not grow), and a listed workflow that
no longer stages it (the line must come off, so the number may not quietly stay either).
"""
import io
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
BASELINE = os.path.join(ROOT, 'scripts', 'shared_file_staging_baseline.txt')

SHARED = ('state.json', 'health/write_attempts')


def _baseline():
    """The workflows still carrying the debt, by name. A line names the workflow, then why."""
    out = set()
    for line in io.open(BASELINE, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        out.add(line.split()[0])
    return out


def _staged_shared(text):
    """Which of the two shared paths this workflow stages, from its real `git add` lines.

    A comment that talks about a past `git add -A` is not a `git add`, and a `git restore` line is the opposite of
    one, so both are skipped.
    """
    found = set()
    for line in text.splitlines():
        if line.lstrip().startswith('#'):
            continue
        if 'git restore' in line or 'git checkout' in line:
            continue
        if not re.search(r'\bgit add\b', line):
            continue
        for shared in SHARED:
            if shared in line:
                found.add(shared)
    return found


def _workflows():
    out = {}
    for name in sorted(os.listdir(WORKFLOWS)):
        if name.endswith('.yml') or name.endswith('.yaml'):
            out[name] = io.open(os.path.join(WORKFLOWS, name), encoding='utf-8').read()
    return out


def test_no_workflow_outside_the_baseline_stages_the_shared_files():
    known = _baseline()
    offenders = []
    for name, text in _workflows().items():
        staged = _staged_shared(text)
        if staged and name not in known:
            offenders.append('%s stages %s and is not in scripts/shared_file_staging_baseline.txt'
                             % (name, ' and '.join(sorted(staged))))
    assert offenders == [], (
        'a lane started staging a file another lane writes - the number may only shrink:\n' + '\n'.join(offenders))


def test_a_fixed_lane_comes_off_the_baseline():
    known = _baseline()
    texts = _workflows()
    stale = []
    for name in sorted(known):
        text = texts.get(name)
        if text is None:
            stale.append('%s is in the baseline and the workflow is gone' % name)
        elif not _staged_shared(text):
            stale.append('%s no longer stages the shared files - remove its line from the baseline' % name)
    assert stale == [], (
        'the ratchet only closes; these lines have to come off:\n' + '\n'.join(stale))


def test_the_baseline_says_why_each_lane_is_on_it():
    reasons = []
    for line in io.open(BASELINE, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split()
        if len(parts) < 2:
            reasons.append(line)
    assert reasons == [], 'these baseline lines name a workflow and nothing it stages: %s' % reasons
