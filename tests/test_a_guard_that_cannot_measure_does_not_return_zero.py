"""A guard that could not measure does not exit 0.

Owner 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود، API 403). كل واحد
منهم يتصلح لـ3 مع ::error::.» A green that measured nothing is worse than a red: it stops anyone looking.

Before this test, nine guards returned 0 from inside an `except` in `main()` - eleven sites, each with a 2026-12-17
comment saying "unreadable is unmeasured, and unmeasured is not a block" - so a guard whose own input was missing
printed a warning and left the lane green. All eleven now exit 3 with `::error::`, and this asks the shape rather than
the file: the AST of every guard in scripts/, no `return 0` / `sys.exit(0)` inside an exception handler of `main`.

Helpers that return `None` from a `try` (a date that will not parse) are not this: they return no verdict.
"""
import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_callers  # noqa: E402

GUARD_NAMES = ('*guard*.py', 'check_*.py', 'assert_*.py', 'push_verify.py', 'publish_integrity.py')


def the_population():
    """Every guard the lane runs, plus every guard-named script in scripts/ - the sweep's own population.

    `guard_callers.guards()` answers the pattern list that lane uses; a guard named `guard_crosswalk_is_fresh.py` or
    `guard_expected_lineups.py` is not in it and is still a guard, so the population here is the union of the two.
    """
    import fnmatch
    import re
    found = set(guard_callers.guards(ROOT))
    with open(os.path.join(ROOT, '.github', 'workflows', 'guards.yml'), encoding='utf-8') as handle:
        text = handle.read()
    block = text.split('GUARDS: |', 1)[1].split('SKIP: |', 1)[0]
    for line in block.splitlines():
        line = line.strip()
        if line and not line.startswith('#') and line.startswith('scripts/'):
            found.add(line.split()[0])
    for name in os.listdir(os.path.join(ROOT, 'scripts')):
        if name.endswith('.py') and any(fnmatch.fnmatch(name, pat) for pat in GUARD_NAMES):
            found.add('scripts/' + name)
    return sorted(f for f in found if os.path.exists(os.path.join(ROOT, f)))


def zero_returns(node):
    """The line numbers of `return 0` and `sys.exit(0)` inside a node."""
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Return) and isinstance(n.value, ast.Constant) and n.value.value == 0:
            out.append(n.lineno)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'exit':
            if n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value == 0:
                out.append(n.lineno)
    return out


def main_handlers_that_pass(relative):
    """[(handler line, return line)] for every `except` in a guard's main() that exits 0."""
    with open(os.path.join(ROOT, relative), encoding='utf-8') as handle:
        tree = ast.parse(handle.read())
    found = []
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in ('main', '_main')]:
        for node in ast.walk(fn):
            if isinstance(node, ast.ExceptHandler):
                for line in zero_returns(node):
                    found.append((node.lineno, line))
    return found


class AGuardThatCannotMeasureDoesNotPass(unittest.TestCase):
    def test_no_guard_swallows_a_failed_read_as_success(self):
        guards = the_population()
        self.assertGreater(len(guards), 60, 'the guard list is read from the repo, not written here')
        offenders = []
        for relative in guards:
            for handler, line in main_handlers_that_pass(relative):
                offenders.append('%s: except at line %d exits 0 at line %d' % (relative, handler, line))
        self.assertEqual([], offenders,
                         'a guard that could not read its input exited 0 - it must exit 3 with ::error::, so "not '
                         'measured" is neither a pass nor a finding:\n  ' + '\n  '.join(offenders))

    def test_the_guard_it_was_found_on_says_not_measured(self):
        # the shape, on the guard the sweep started from: an unreadable input is an error line and exit 3
        import subprocess
        import tempfile
        empty = tempfile.mkdtemp()
        done = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'check_team_ids.py'),
                               '--enforce'], cwd=empty, capture_output=True, text=True,
                              env=dict(os.environ, MR_ROOT=empty))
        self.assertEqual(3, done.returncode, done.stdout + done.stderr)
        self.assertIn('::error::', done.stdout)


if __name__ == '__main__':
    unittest.main()
