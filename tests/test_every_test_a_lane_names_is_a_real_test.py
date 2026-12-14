"""A lane that names a test has to name one that exists.

Parent 2026-12-11: `scripts/push.sh` told every lane, in a comment, that the suite was red on main and named three
tests as the reason. By the time it was read again two of the three passed and the third failed for a different
reason, so the paragraph was describing a day that had passed - and a lane that reads it either avoids a push it
could have made or goes looking for a break that is not there. A comment that names a test is a claim about the tree,
and a claim about the tree can be checked.

What is checked: every `test_...` name mentioned in a workflow or in a shell script a lane runs must be something the
tree holds - a module under tests/, a .py file anywhere in the tree (`pipeline/test_null_guards.py` is run with
`working-directory: pipeline`), or a test function defined inside tests/.

A name that survives only as a compiled `.pyc` under `tests/__pycache__` is not a test. It is what is left after the
source was deleted, and that is the shape that makes a stale claim look true to whoever greps for it.
"""
import glob
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NAME = re.compile(r'\btest_[A-Za-z0-9_]+')
# where a lane reads a test name: the workflows that call a runner, and the shell scripts they run
SURFACES = ('.github/workflows/*.yml', 'scripts/*.sh')


def py_files(root):
    """Every python file in the tree, minus git and the compiled copies."""
    out = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'node_modules')]
        for f in files:
            if f.endswith('.py'):
                out.append(os.path.join(base, f))
    return out


def tree_index(root):
    """(module names a .py holds, test functions defined under tests/)."""
    modules, functions = set(), set()
    for path in py_files(root):
        modules.add(os.path.basename(path)[:-3])
        if not path.startswith(os.path.join(root, 'tests') + os.sep):
            continue
        with open(path, encoding='utf-8') as fh:
            functions.update(re.findall(r'\bdef (test_[A-Za-z0-9_]+)', fh.read()))
    return modules, functions


def resolves(root, name, index=None):
    modules, functions = index or tree_index(root)
    return name in modules or name in functions


def names_a_lane_mentions(root):
    """{name: [file, ...]} for every test name a workflow or a shell script mentions."""
    found = {}
    for pattern in SURFACES:
        for path in sorted(glob.glob(os.path.join(root, pattern))):
            with open(path, encoding='utf-8') as fh:
                for name in NAME.findall(fh.read()):
                    found.setdefault(name, []).append(os.path.relpath(path, root))
    return found


class EveryNameALaneMentionsIsARealTest(unittest.TestCase):
    def test_every_test_name_a_lane_mentions_exists_in_the_tree(self):
        index = tree_index(ROOT)
        mentioned = names_a_lane_mentions(ROOT)
        self.assertGreater(len(mentioned), 50, 'the scan found almost nothing, so it is not reading the surfaces')
        missing = {n: f for n, f in mentioned.items() if not resolves(ROOT, n, index)}
        self.assertEqual(missing, {}, 'a lane names a test the tree does not hold: %s' % missing)

    def test_a_name_that_survives_only_as_a_compiled_copy_is_not_a_test(self):
        # the shape that makes a stale claim look true: the source is gone, the .pyc is still in tests/__pycache__
        import shutil
        import tempfile
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        try:
            os.makedirs(os.path.join(tmp, 'tests', '__pycache__'))
            os.makedirs(os.path.join(tmp, 'scripts'))
            with open(os.path.join(tmp, 'tests', '__pycache__', 'test_gone.cpython-310.pyc'), 'wb') as fh:
                fh.write(b'\x00\x00')
            with open(os.path.join(tmp, 'scripts', 'push.sh'), 'w', encoding='utf-8') as fh:
                fh.write('# the suite is red on main (test_gone, test_still_here)\n')
            with open(os.path.join(tmp, 'tests', 'test_still_here.py'), 'w', encoding='utf-8') as fh:
                fh.write('import unittest\n\n\nclass A(unittest.TestCase):\n    def test_one(self):\n        pass\n')
            mentioned = names_a_lane_mentions(tmp)
            self.assertEqual(sorted(mentioned), ['test_gone', 'test_still_here'])
            index = tree_index(tmp)
            self.assertFalse(resolves(tmp, 'test_gone', index))
            self.assertTrue(resolves(tmp, 'test_still_here', index))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
