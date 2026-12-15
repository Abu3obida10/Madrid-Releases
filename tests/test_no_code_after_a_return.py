#!/usr/bin/env python3
"""A statement after a return is code that never runs, and it reads exactly like code that does.

Owner 2026-12-15 (parent 23:27 Cairo): build_match_center.py carried 171 statements after a `return out` inside a
function that had been inserted into the middle of main(). main() therefore ended early, returned None, and
`sys.exit(None)` is exit 0 - so the centre lane ran green every ten minutes for three hours and wrote no file,
while the app served a 2.9-hour-old centre. Nothing in this repo looked at the shape of the code, only at the
files it produced, and a file nobody writes looks the same as a file nobody needed to write.

This is the shape check. It walks every module under scripts/ and every .py at the repo root and fails on a
statement that sits in the same block after a statement that always leaves it: return, raise, continue, break.
That is the whole rule - it is a syntax fact, not a judgement, so a green run means none of them is there.

It also proves itself on a synthetic module, because a scanner that finds nothing because it looks at nothing is
the defect it was written for.
"""
import ast
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TERMINAL = (ast.Return, ast.Raise, ast.Continue, ast.Break)


def unreachable(source, name='<source>'):
    """[(line, kind), ...] - statements in a block after one that always leaves it."""
    found = []
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, 'body', None)
        if not isinstance(body, list):
            continue
        for i, statement in enumerate(body):
            if isinstance(statement, TERMINAL) and i + 1 < len(body):
                found.append((body[i + 1].lineno, type(statement).__name__))
    return sorted(found)


def modules():
    for base in (os.path.join(ROOT, 'scripts'), ROOT):
        for name in sorted(os.listdir(base)):
            path = os.path.join(base, name)
            if not name.endswith('.py') or not os.path.isfile(path):
                continue
            yield path


class TheScannerSeesIt(unittest.TestCase):
    def test_a_statement_after_a_return_is_found(self):
        self.assertEqual(unreachable('def f():\n    return 1\n    return 2\n'), [(3, 'Return')])

    def test_a_statement_after_a_raise_is_found(self):
        self.assertEqual(unreachable('def f():\n    raise ValueError(1)\n    x = 1\n'), [(3, 'Raise')])

    def test_code_after_a_continue_inside_a_loop_is_found(self):
        self.assertEqual(unreachable('for i in range(3):\n    continue\n    print(i)\n'), [(3, 'Continue')])

    def test_a_branch_that_returns_is_not_a_dead_block(self):
        self.assertEqual(unreachable('def f(x):\n    if x:\n        return 1\n    return 2\n'), [])

    def test_a_nested_function_after_a_return_is_still_dead_code(self):
        self.assertEqual(unreachable('def f():\n    return 1\n\ndef g():\n    return 2\n'), [])


class NoModuleInThisRepoCarriesIt(unittest.TestCase):
    def test_every_module_is_free_of_code_after_a_return(self):
        offenders = []
        for path in modules():
            try:
                with open(path, encoding='utf-8') as fh:
                    source = fh.read()
                hits = unreachable(source, path)
            except SyntaxError as e:
                offenders.append('%s: does not parse (%s)' % (os.path.relpath(path, ROOT), e))
                continue
            for line, kind in hits:
                offenders.append('%s:%d: statement after a %s' % (os.path.relpath(path, ROOT), line, kind))
        self.assertFalse(offenders, 'code that can never run:\n  ' + '\n  '.join(offenders))


if __name__ == '__main__':
    unittest.main()
