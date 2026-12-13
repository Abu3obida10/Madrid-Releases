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
import os
import unittest
from scripts.test_loader import RepoTestLoader, canonical_test_id

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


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


def _walk_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _walk_cases(item)
        else:
            yield item


def collected(module):
    """What the gate's loader sees in that module, as bare names relative to the module."""
    loader = RepoTestLoader()
    suite = loader.loadTestsFromName(module)

    names = set()
    for test in _walk_cases(suite):
        names.add(canonical_test_id(test))
    return names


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
            seen = collected(module)
            for name, (line, shape) in declared(os.path.join(HERE, rel)).items():
                test_id = module + '.' + name
                if test_id not in seen:
                    missing.append('%s:%d %s (%s)' % (rel, line, name, shape))
        self.assertEqual(missing, [],
                         'these tests are declared but the gate cannot collect them, so they run nowhere: %s'
                         % '; '.join(missing))

    def test_the_counts_use_unique_declared_and_collected_ids(self):
        # The reused loader collects inherited methods under the subclass too, but those are
        # repetitions of the base declarations and must not inflate a unique-test count.
        module = 'tests.test_a_lane_that_discards_the_served_file_does_not_move_the_log'
        path = os.path.join(HERE, 'test_a_lane_that_discards_the_served_file_does_not_move_the_log.py')
        declarations = declared(path)
        collected_ids = collected(module)
        self.assertEqual(len(declarations), 6)
        loaded = RepoTestLoader().loadTestsFromName(module)
        cases = list(_walk_cases(loaded))
        self.assertEqual(len(cases), 9)
        self.assertEqual({canonical_test_id(test) for test in cases},
                         {module + '.' + name for name in declarations})

    def test_the_existing_module_level_tests_are_wrapped_and_collected(self):
        for rel in ('test_apply_coach_photos.py', 'test_coach_names_from_blocks.py'):
            with self.subTest(file=rel):
                module = 'tests.' + rel[:-3]
                declarations = declared(os.path.join(HERE, rel))
                seen = collected(module)
                self.assertEqual({module + '.' + name for name in declarations}, seen)

    def test_tmp_path_parameter_is_supported_for_module_functions(self):
        from scripts.test_loader import _module_function_method

        called = []
        def test_uses_pytest_style_tmp_path(tmp_path):
            called.append(tmp_path)
            self.assertTrue(tmp_path.is_dir())
        wrapper = _module_function_method(test_uses_pytest_style_tmp_path, __name__)
        case_type = type('TmpPathCase', (unittest.TestCase,), {wrapper.__name__: wrapper})
        result = unittest.TestResult()
        case_type(wrapper.__name__).run(result)
        self.assertTrue(result.wasSuccessful())
        self.assertEqual(len(called), 1)

    def test_every_declaration_id_is_collected_exactly_once(self):
        total_declared, declared_ids, collected_ids = 0, set(), set()
        duplicate_declarations = []
        duplicate_collections = []
        for rel in _test_files():
            if '/' in rel:
                continue
            path = os.path.join(HERE, rel)
            module = 'tests.' + rel[:-3]
            declarations = declared(path)
            total_declared += len(declarations)
            for name in declarations:
                test_id = module + '.' + name
                if test_id in declared_ids:
                    duplicate_declarations.append(test_id)
                declared_ids.add(test_id)
            for test_id in collected(module):
                if test_id in collected_ids:
                    duplicate_collections.append(test_id)
                collected_ids.add(test_id)
        self.assertEqual(duplicate_declarations, [], 'duplicate declared IDs: %r' % duplicate_declarations)
        self.assertEqual(duplicate_collections, [], 'duplicate collected IDs: %r' % duplicate_collections)
        self.assertEqual(declared_ids, collected_ids,
                         'declared IDs missing from collection: %r; collected IDs not declared: %r'
                         % (sorted(declared_ids - collected_ids), sorted(collected_ids - declared_ids)))
        self.assertEqual(len(declared_ids), total_declared,
                         'declared %d test functions but only %d unique IDs' % (total_declared, len(declared_ids)))

    def test_raw_count_exposes_inherited_duplicates_but_unique_ids_agree(self):
        raw_case_count = 0
        declared_ids, collected_ids = set(), set()
        for rel in _test_files():
            if '/' in rel:
                continue
            path = os.path.join(HERE, rel)
            module = 'tests.' + rel[:-3]
            declarations = declared(path)
            declared_ids.update(module + '.' + name for name in declarations)
            collected_ids.update(collected(module))
            loaded = RepoTestLoader().loadTestsFromName(module)
            raw_case_count += sum(1 for _ in _walk_cases(loaded))
        self.assertGreater(raw_case_count, len(declared_ids),
                           'inherited TestCase methods should show the raw overcount')
        self.assertEqual(declared_ids, collected_ids)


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
