"""A workflow that starts another workflow needs `actions: write`, and nothing was checking it.

Owner 2026-12-16 (parent 14:07 Cairo): `refresh-centre.yml` declares its permissions and then runs
`scripts/dispatch_lineups_near_kickoff.py`, which POSTs to
`/repos/<owner>/<repo>/actions/workflows/refresh-lineups.yml/dispatches`. The workflow said `actions: read`, so every
one of 48 attempts was refused with HTTP 403 and recorded as `dispatch_failed_http_403` in
`health/lineups_dispatch.json` - the dispatcher asked the right question, took the right decision, and could not act.
Nobody noticed for 48 attempts because the failure was a `skip` with a reason, not a red run.

The rule pinned here: a workflow whose own steps - or whose scripts - start another workflow must carry
`actions: write`. It is read from the tree, so a lane added tomorrow is covered without anyone remembering this file.

Owner 2026-12-16 (parent 14:09 Cairo): the same test also refuses a dispatch to a workflow that is not there. A
dispatch to a name with no file answers 404, and the result is the same as the 403: nothing starts, nothing is red,
and the only trace is a counter that does not move.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
SCRIPTS = os.path.join(ROOT, 'scripts')

# what starting another workflow looks like, in a shell step or in a python script it calls
DISPATCH_MARKS = ('/dispatches', 'gh workflow run')
SCRIPT_REF = re.compile(r'scripts/([A-Za-z0-9_./-]+\.py)')
# a workflow name written as a literal: 'refresh-lineups.yml', "x.yml", or the stem of a `for pair in name:15` list
LITERAL_WORKFLOW = re.compile(r'["\']([A-Za-z0-9_.-]+)\.yml["\']')
BARE_WORKFLOW = re.compile(r'(?<![\w.-])([A-Za-z0-9_-]+)\.yml(?![\w.-])')
STEM_IN_LIST = re.compile(r'(?<![\w.-])([A-Za-z0-9_-]+):\d+')


def permissions_of(text):
    """The `permissions:` block of a workflow, as {scope: value}. Comments and blank lines are dropped."""
    out = {}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() != 'permissions:':
            continue
        for follow in lines[i + 1:]:
            if not follow.startswith('  ') or not follow.strip():
                break
            entry = follow.split('#', 1)[0].strip()
            if ':' in entry:
                key, value = entry.split(':', 1)
                out[key.strip()] = value.strip()
        break
    return out


def scripts_called(text):
    """Every scripts/*.py this workflow names, resolved to a path that exists."""
    found = []
    for name in SCRIPT_REF.findall(text):
        path = os.path.join(ROOT, 'scripts', name)
        if os.path.exists(path):
            found.append(path)
    return found


def dispatches(text):
    """The marks of a dispatch this workflow makes itself, or through a script it calls."""
    if any(mark in text for mark in DISPATCH_MARKS):
        return True
    for path in scripts_called(text):
        with open(path, encoding='utf-8', errors='replace') as fh:
            body = fh.read()
        if any(mark in body for mark in DISPATCH_MARKS):
            return True
    return False


def dispatched_names(text, scripts):
    """Every workflow name a dispatch in this file can start, as stems.

    Three shapes are read, and each one is a shape this tree actually uses: a literal `x.yml` on a `gh workflow run`
    line, a literal `'x.yml'` inside a script that POSTs to `/dispatches`, and the `name:minutes` list a shell loop
    turns into `${wf}.yml`. A name built at runtime out of something none of these see is not guessed at.
    """
    names = set()
    for line in text.splitlines():
        if 'gh workflow run' in line:
            names.update(BARE_WORKFLOW.findall(line))
            names.update(LITERAL_WORKFLOW.findall(line))
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith('for ') and ' in ' in stripped:
            names.update(STEM_IN_LIST.findall(stripped.split(' in ', 1)[1]))
    for path in scripts:
        with open(path, encoding='utf-8', errors='replace') as fh:
            body = fh.read()
        if any(mark in body for mark in DISPATCH_MARKS):
            names.update(LITERAL_WORKFLOW.findall(body))
    return {n for n in names if n and '$' not in n}


class EveryLaneThatDispatchesCan(unittest.TestCase):

    def test_a_workflow_that_starts_another_one_declares_actions_write(self):
        offenders = []
        for name in sorted(os.listdir(WORKFLOWS)):
            if not name.endswith('.yml'):
                continue
            path = os.path.join(WORKFLOWS, name)
            with open(path, encoding='utf-8', errors='replace') as fh:
                text = fh.read()
            if not dispatches(text):
                continue
            if permissions_of(text).get('actions') != 'write':
                offenders.append('%s declares actions: %r but starts a workflow' % (
                    name, permissions_of(text).get('actions')))
        self.assertEqual(offenders, [], 'these lanes cannot dispatch and would be refused with HTTP 403: %s'
                         % '; '.join(offenders))

    def test_a_dispatch_names_a_workflow_that_exists(self):
        known = {n[:-4] for n in os.listdir(WORKFLOWS) if n.endswith('.yml')}
        missing = []
        for name in sorted(os.listdir(WORKFLOWS)):
            if not name.endswith('.yml'):
                continue
            path = os.path.join(WORKFLOWS, name)
            with open(path, encoding='utf-8', errors='replace') as fh:
                text = fh.read()
            if not dispatches(text):
                continue
            for target in sorted(dispatched_names(text, scripts_called(text))):
                if target not in known:
                    missing.append('%s dispatches %s.yml, which is not in .github/workflows' % (name, target))
        self.assertEqual(missing, [], 'a dispatch to a name with no file answers 404 and starts nothing: %s'
                         % '; '.join(missing))

    def test_the_name_reader_sees_the_shapes_this_tree_uses(self):
        """Both shapes are live here: cycle-stamp loops a `name:minutes` list, the dispatcher holds one literal."""
        with open(os.path.join(WORKFLOWS, 'cycle-stamp.yml'), encoding='utf-8') as fh:
            stamp = fh.read()
        got = dispatched_names(stamp, scripts_called(stamp))
        self.assertIn('refresh-stats', got, 'the loop list is a dispatch and must be read as one')
        dispatcher = os.path.join(SCRIPTS, 'dispatch_lineups_near_kickoff.py')
        self.assertIn('refresh-lineups', dispatched_names('', [dispatcher]),
                      'the literal in the dispatcher script must be read as a name')

    def test_the_reader_finds_the_case_that_was_broken(self):
        """The check is only worth its rule if it would have caught the 403 that cost a night."""
        path = os.path.join(WORKFLOWS, 'refresh-centre.yml')
        with open(path, encoding='utf-8', errors='replace') as fh:
            text = fh.read()
        self.assertTrue(dispatches(text), 'refresh-centre.yml runs the dispatcher and must be seen as one')
        self.assertEqual(permissions_of(text).get('actions'), 'write')


if __name__ == '__main__':
    unittest.main()
