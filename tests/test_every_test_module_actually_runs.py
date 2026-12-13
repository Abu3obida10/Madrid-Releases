"""Every test function written in this tree is a test the runner actually runs.

Owner 2026-12-13 (parent 04:34): six modules carried 26 `def test_...` functions at module level, the way pytest collects
them, and this repo's runner is unittest - so the runner reported `tests: 0` for those modules and called it green. Two
of the six covered behaviour the night's work had been relying on. A green that measured nothing is the same failure as
a guard that walks zero rows, one level up: the file exists, the tests do not.

So the count is compared, not the shape: how many `def test_...` functions the file has, against how many the runner's
own loader finds in it. A test that is written and never collected is exactly the difference.

The comparison is `collected >= written`, because a base class that subclasses TestCase and is inherited by others
legitimately produces more collected cases than it writes. Fewer is the defect: something written is invisible.
"""
import ast
import importlib
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, 'tests')

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
if os.path.join(ROOT, 'scripts') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import run_tests as gate  # noqa: E402

gate.prepare_environment()
LOADER = unittest.TestLoader()


def written_tests(path):
    with open(path, encoding='utf-8') as fh:
        tree = ast.parse(fh.read())
    return sum(1 for node in ast.walk(tree)
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test_'))


def collected_tests(stem):
    """How many tests the runner takes from that file, asked of the runner itself.

    This used to build its own `unittest.TestLoader` and count what that found, which is the collector the defect is
    in: the copy and the runner agreed on `0` for a file full of `def test_...` and this guard went red on a tree
    where the answer was already written down. The runner's collector is the thing being measured, so it is the
    thing asked.
    """
    suite, missed = gate.collect_module(LOADER, 'tests.' + stem)
    return suite.countTestCases() + len(missed), missed


class EveryTestFunctionIsCollected(unittest.TestCase):
    def test_no_test_function_is_invisible_to_the_runner(self):
        invisible, walked, written_total, collected_total = [], 0, 0, 0
        for name in sorted(os.listdir(TESTS)):
            if not name.startswith('test_') or not name.endswith('.py'):
                continue
            stem = name[:-3]
            written = written_tests(os.path.join(TESTS, name))
            if not written:
                continue
            walked += 1
            collected, missed = collected_tests(stem)
            written_total += written
            collected_total += collected
            if collected < written or missed:
                invisible.append('%s: %d def test_... written, %d collected by the runner%s'
                                 % (stem, written, collected,
                                    '; uncollected: %s' % '; '.join(missed) if missed else ''))
        # the coverage line: a count nobody prints cannot hide a shrinking scan
        print('test functions: %d module(s) walked, %d written, %d collected by the runner'
              % (walked, written_total, collected_total))
        self.assertGreaterEqual(walked, 50, 'the scan found almost no test modules, so it is not measuring the tree')
        self.assertFalse(invisible, 'test function(s) written and never run by the runner:\n  %s'
                         % '\n  '.join(invisible[:25]))


if __name__ == '__main__':
    unittest.main()
