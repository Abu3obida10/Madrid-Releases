"""Every test in tests/ has to be one the gate's runner can actually collect.

Owner 2026-12-08 (parent): 19 tests in three files were written as module-level functions. pytest collects those,
`unittest` does not, and `scripts/run_tests.py` loads modules through `unittest`, so the gate ran 1845 tests while
pytest ran 1864. The 19 passed when someone ran them by hand and were absent from every gate, which is worse than
having no test at all: the count says the coverage is there.

So the question this asks is not "does this file contain tests" but "can the collector the gate uses see them". The
answer is computed with that same loader, and compared against what each file declares, so a new shape the loader
cannot see fails here and names the file, the line and the shape.
"""
import ast
import importlib
import inspect
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import run_tests as gate  # noqa: E402

gate.prepare_environment()
LOADER = unittest.TestLoader()


def declared(path):
    """Every function a test file declares as a test, in any shape, as {name: (line, shape)}."""
    with open(path, encoding='utf-8') as fh:
        tree = ast.parse(fh.read(), filename=path)
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test'):
            out[node.name] = (node.lineno, 'module level function')
        elif isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith('test'):
                    out['%s.%s' % (node.name, sub.name)] = (sub.lineno, 'method of %s' % node.name)
    return out


def collected(module):
    """What the gate collects from that module: its names, and what it declares but cannot run.

    The gate's own collector is called, not a copy of it. A check that re-implements the collection it is checking
    answers about itself: the copy and the gate agree while both are wrong.
    """
    suite, missed = gate.collect_module(LOADER, module)
    names = set()
    for test in gate._walk(suite):
        ident = test.id()
        head = module + '.'
        names.add(ident[len(head):] if ident.startswith(head) else ident)
    return names, missed


def expected_keys(module):
    """Every test function the module's classes and its top level declare, an inherited copy counted once.

    `dir()` reaches the inherited methods too, and the function object is the same one the parent's copy runs, so
    the two copies land on one key - which is what the gate's count is made of.
    """
    mod = importlib.import_module(module)
    out = set()
    for obj in list(vars(mod).values()):
        if isinstance(obj, type) and issubclass(obj, unittest.TestCase) and obj is not unittest.TestCase:
            for name in dir(obj):
                if not name.startswith('test'):
                    continue
                fn = getattr(obj, name, None)
                fn = getattr(fn, '__func__', fn)
                qual = getattr(fn, '__qualname__', None)
                if qual:
                    out.add((getattr(fn, '__module__', None), qual))
        elif inspect.isfunction(obj) and obj.__name__.startswith('test') and obj.__module__ == module:
            out.add((obj.__module__, obj.__qualname__))
    return out


def _test_files():
    """Every test_*.py under tests/, at any depth: the runner only lists the top level, so depth matters here."""
    found = []
    for base, _dirs, files in os.walk(HERE):
        for f in sorted(files):
            if f.startswith('test_') and f.endswith('.py'):
                rel = os.path.relpath(os.path.join(base, f), HERE)
                found.append(rel.replace(os.sep, '/'))
    return found


class TheGateRunsEveryTestTheRepoDeclares(unittest.TestCase):

    def test_no_test_file_sits_below_the_directory_the_runner_lists(self):
        # scripts/run_tests.py builds its module list with os.listdir(tests/), so a file one level down is invisible
        nested = [p for p in _test_files() if '/' in p]
        self.assertEqual(nested, [],
                         'the runner only lists tests/ itself, so these are in no gate: %r' % (nested,))

    def test_every_declared_test_is_one_the_loader_collects(self):
        missing = []
        for rel in _test_files():
            if '/' in rel:
                continue
            module = 'tests.' + rel[:-3]
            seen, missed = collected(module)
            missing.extend('%s: %s' % (rel, m) for m in missed)
            for name, (line, shape) in declared(os.path.join(HERE, rel)).items():
                if name not in seen:
                    missing.append('%s:%d %s (%s)' % (rel, line, name, shape))
        self.assertEqual(missing, [],
                         'these tests are declared but the gate cannot collect them, so they run nowhere: %s'
                         % '; '.join(missing))

    def test_the_collected_tests_are_exactly_the_declared_ones(self):
        """Not a count on each side: the same set of test functions, so a mixin that collects one twice or a
        wrapper that collects none of them cannot pass by adding up."""
        wrong = []
        for rel in _test_files():
            if '/' in rel:
                continue
            module = 'tests.' + rel[:-3]
            suite, _missed = gate.collect_module(LOADER, module)
            got = {gate.test_key(t) for t in gate._walk(suite)}
            want = expected_keys(module)
            if got != want:
                wrong.append('%s: not collected %r, collected but not declared %r'
                             % (rel, sorted(want - got)[:5], sorted(got - want)[:5]))
        self.assertEqual(wrong, [])


if __name__ == '__main__':
    unittest.main()


class TheCollectorReadsThisRepo(unittest.TestCase):
    """A name match is not enough: the collector can collect the right names out of the wrong file.

    `scripts/apply_alias_ids.py` inserted '/downloads' at sys.path[0] when imported, and
    one test that imported it did that for the whole process. `import tests.<module>` then resolved to whatever copy
    of tests/ sat in /downloads - a Dec 7 tree. The gate collected 16 tests from `test_forward_walk.py` while this
    repo's file declared 24: ten tests of this repo ran nowhere, and two tests that no longer exist ran in their
    place. The name comparison above passed, because the names it compared came from the file on disk, not from the
    file the loader read. A check that answers "which file" is the missing half of "which names".
    """

    def test_every_module_is_the_one_in_this_repo(self):
        outside = []
        for rel in _test_files():
            if '/' in rel:
                continue
            module = importlib.import_module('tests.' + rel[:-3])
            path = os.path.abspath(module.__file__)
            if os.path.dirname(path) != HERE:
                outside.append('%s -> %s' % (rel, path))
        self.assertEqual(outside, [],
                         'the collector is reading test files from outside tests/: %r' % (outside,))

    def test_no_module_puts_a_path_outside_the_repo_on_sys_path(self):
        """The cause, guarded at its source: a library module does not choose where the process imports from."""
        offenders = []
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'node_modules')]
            for f in sorted(files):
                if not f.endswith('.py'):
                    continue
                path = os.path.join(base, f)
                try:
                    tree = ast.parse(open(path, encoding='utf-8').read(), filename=path)
                except SyntaxError:
                    continue
                for node in ast.walk(tree):
                    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and node.func.attr in ('insert', 'append')
                            and isinstance(node.func.value, ast.Attribute)
                            and node.func.value.attr == 'path'
                            and isinstance(node.func.value.value, ast.Name)
                            and node.func.value.value.id == 'sys'):
                        continue
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) \
                                and os.path.isabs(arg.value) \
                                and os.path.commonpath([os.path.abspath(arg.value), ROOT]) != ROOT:
                            offenders.append('%s:%d %s' % (os.path.relpath(path, ROOT), node.lineno,
                                                            arg.value))
        self.assertEqual(offenders, [],
                         'these lines put a directory outside the repo on sys.path, and every later import in the '
                         'process can resolve through it: %r' % (offenders,))
