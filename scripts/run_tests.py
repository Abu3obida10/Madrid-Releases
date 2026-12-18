#!/usr/bin/env python3
"""Run the tests and judge them against scripts/known_failures.txt.

Owner 2026-12-07 (parent): a known failure is tracked by name, never by a count, and any failure not named in the
file fails this step at once, so the file can never become cover for a new break. A named test that starts passing
is reported so its line gets removed instead of rotting.

    python3 scripts/run_tests.py                       # every module under tests/
    python3 scripts/run_tests.py tests.test_match_scorers
"""
import ast
import contextlib
import importlib
import inspect
import os
import pathlib
import re
import shutil
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LIST = os.path.join(HERE, 'known_failures.txt')
# Owner 2026-12-09 (parent): the run says how many temp dirs it left and fails when the number grows. The ceiling
# only goes down - it is the count measured on 2026-12-09, and every fix that removes a leak lowers it.
TEMP_CEILING = os.path.join(HERE, 'known_temp_dirs.txt')


def _walk(suite):
    """Every test case in a suite, at any depth."""
    for item in suite:
        if item is None:
            continue  # a suite drops each test after it runs
        if isinstance(item, unittest.TestSuite):
            yield from _walk(item)
        else:
            yield item


def pytest_stand_in():
    """A stand-in for pytest when the environment has none, or None when the real one imports.

    Two files under tests/ are written pytest-style (`import pytest`, module-level `test_*` functions). pytest is
    not installed in the environment this gate runs in, so the loader reported one ImportError for the file and
    the gate counted nothing inside it: the file read as one red, and every test in it ran nowhere. The stand-in
    implements the one feature those files use and refuses every other name by name, so a file that needs more of
    pytest fails loudly instead of running a quieter version of itself. When pytest is installed it is used as it
    is - this never shadows it.
    """
    try:
        import pytest  # noqa: F401
        return None
    except ImportError:
        pass

    @contextlib.contextmanager
    def raises(expected, match=None):
        try:
            yield
        except expected as exc:
            if match is not None and re.search(match, str(exc)) is None:
                raise AssertionError('%r did not match %r' % (str(exc), match))
        else:
            raise AssertionError('DID NOT RAISE %r' % (expected,))

    mod = types.ModuleType('pytest')
    mod.raises = raises
    mod.__doc__ = 'stand-in installed by scripts/run_tests.py: pytest is not installed here'

    def _refuse(name):
        raise AttributeError('pytest.%s is not available: pytest is not installed in this environment and the '
                             'gate\'s stand-in covers only pytest.raises' % name)

    mod.__getattr__ = _refuse
    return mod


# The pytest fixtures the gate hands a module-level test. A name outside this set is refused at collection, so a
# test that needs something the gate cannot give it is named and red instead of dying inside the run.
MODULE_FIXTURES = ('tmp_path',)


def prepare_environment():
    """What the gate has to arrange before a test module can be imported: pytest, when it is not installed."""
    stub = pytest_stand_in()
    if stub is not None:
        sys.modules.setdefault('pytest', stub)


class ModuleTest(unittest.TestCase):
    """A module-level `test_*` function, run as one test case.

    pytest collects these and unittest does not, so a file written that way ran nothing while the file sat in the
    suite. The id is the dotted path a report or a known-failure line would name, in the same shape as a method's.
    A test that asks for `tmp_path` gets a real directory of its own, made and removed around it.
    """

    def __init__(self, fn, module_name):
        super().__init__('runTest')
        self._fn = fn
        self._module_name = module_name
        self._wants = list(inspect.signature(fn).parameters)
        self._dir = None

    def id(self):
        return '%s.%s' % (self._module_name, self._fn.__name__)

    def shortDescription(self):
        return self._fn.__doc__

    def setUp(self):
        if 'tmp_path' in self._wants:
            self._dir = tempfile.mkdtemp(prefix='gate_tmp_path_')

    def tearDown(self):
        if self._dir:
            shutil.rmtree(self._dir, ignore_errors=True)

    def runTest(self):
        kwargs = {}
        if 'tmp_path' in self._wants:
            kwargs['tmp_path'] = pathlib.Path(self._dir)
        self._fn(**kwargs)

    def gate_key(self):
        """What makes this test itself: the function that runs, not the wrapper that runs it."""
        return (self._fn.__module__, self._fn.__qualname__)


def declared_tests(path):
    """Every test a file declares, in any shape, as {name: (line, shape)} - read without importing it."""
    try:
        with open(path, encoding='utf-8') as fh:
            tree = ast.parse(fh.read(), filename=path)
    except (OSError, SyntaxError):
        return {}
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test'):
            out[node.name] = (node.lineno, 'module level function')
        elif isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith('test'):
                    out['%s.%s' % (node.name, sub.name)] = (sub.lineno, 'method of %s' % node.name)
    return out


def collect_module(loader, name):
    """One module's suite, and the tests it declares that this gate still cannot run.

    The loader takes classes only. A module-level `test_*` function is wrapped here and run, and anything a file
    declares that is still not in the suite afterwards is returned by name and line so the run fails on it: a test
    the gate cannot see is worse than no test, because the count says the coverage is there.
    """
    suite = loader.loadTestsFromName(name)
    rel = name.split('.', 1)[1] + '.py' if name.startswith('tests.') else name
    path = os.path.join(ROOT, 'tests', rel)
    declared = declared_tests(path)
    missed = []
    if not declared:
        return suite, missed
    try:
        module = importlib.import_module(name)
    except Exception:
        # the loader already carries this as an error against the module; there is nothing to add by hand
        return suite, missed
    for fname, (line, shape) in sorted(declared.items(), key=lambda kv: kv[1][0]):
        if shape != 'module level function':
            continue
        fn = getattr(module, fname, None)
        if not (callable(fn) and not isinstance(fn, type)):
            continue
        wants = [p for p in inspect.signature(fn).parameters if p not in MODULE_FIXTURES]
        if wants:
            missed.append('%s:%d %s (needs fixture(s) %s, which this gate does not provide)'
                          % (rel, line, fname, ', '.join(wants)))
            continue
        suite.addTest(ModuleTest(fn, name))
    seen = set()
    for test in _walk(suite):
        ident = test.id()
        if ident.startswith(name + '.'):
            seen.add(ident[len(name) + 1:])
    missed.extend('%s:%d %s (%s)' % (rel, line, fname, shape)
                  for fname, (line, shape) in sorted(declared.items(), key=lambda kv: kv[1][0])
                  if fname not in seen)
    return suite, missed


def test_key(test):
    """What makes two collected cases the same test: the function that runs, not the class that collected it.

    A subclass that inherits its tests collects each one again, and counting cases said the suite was bigger than
    the tests it holds. The inherited copy runs the parent's function object, so both copies share this key and the
    count does not move; the copies still run, because a subclass can set up a different world for them.
    """
    own = getattr(test, 'gate_key', None)
    if own is not None:
        return own()
    method = getattr(test, getattr(test, '_testMethodName', ''), None)
    func = getattr(method, '__func__', method)
    qual = getattr(func, '__qualname__', None)
    if qual:
        return (getattr(func, '__module__', None), qual)
    return (getattr(test, '__class__').__module__, getattr(test, '__class__').__name__,
            getattr(test, '_testMethodName', ''))


def known():
    out = set()
    if not os.path.exists(LIST):
        return out
    with open(LIST, encoding='utf-8') as fh:
        for line in fh:
            line = line.split('#', 1)[0].strip()
            if line:
                out.add(line)
    return out


def _safe_cwd():
    """The working directory, or None when the process is standing in a directory that no longer exists."""
    try:
        return os.getcwd()
    except OSError:
        return None


class CwdKeepingSuite(unittest.TestSuite):
    """Runs every test from the same working directory, and names the module that moved it.

    2026-12-18 (parent 09:42 EET): 38 of the 114 new failures were not failures at all - they passed alone and only
    broke inside the full run. `tests/test_aged_out_lineups.py` did `os.chdir(tempdir)` inside a
    `TemporaryDirectory` and never came back, so the block deleted the directory the process was standing in and
    every later `os.getcwd()` raised FileNotFoundError. One line poisoned thirty-eight tests, and the number that
    came out read as thirty-eight defects.

    A module that moves the process is a fact worth printing - it is the same shape as a leaked temp dir - but it
    must not be allowed to decide what the next module reports. So each test runs from the directory the run
    started in, and the module that moved it is counted by name.
    """

    def run(self, result, debug=False):
        start = _safe_cwd()
        for test in self._tests:
            before = _safe_cwd()
            if start is not None and before != start:
                try:
                    os.chdir(start)
                except OSError:
                    pass
            test(result)
            after = _safe_cwd()
            if after != start:
                ident = test.id() if hasattr(test, 'id') else ''
                parts = ident.split('.')
                module = (parts[1] if len(parts) > 1 and parts[0] == 'tests'
                          else getattr(test, '__class__', type(test)).__module__.split('.')[-1])
                leaks = getattr(result, 'cwd_moved', None)
                if leaks is None:
                    leaks = result.cwd_moved = {}
                leaks[module] = leaks.get(module, 0) + 1
                if start is not None:
                    try:
                        os.chdir(start)
                    except OSError:
                        pass
        return result


class Collect(unittest.TestResult):
    """Failures and errors kept apart: a failure may be known, an error never is.

    It also answers the question the run could not answer before: WHICH module left a temp directory behind.
    The run counted the dirs that appeared during the whole run and then deleted them, so the line it printed
    ("left behind: 0") described its own cleanup, not what the modules did - 51 modules leaked a directory on
    every run and the number that was supposed to say so read zero. Every test is bracketed here, and the
    directories that appear inside the bracket are charged to the module the test belongs to.
    """

    def __init__(self):
        super().__init__()
        self.failed, self.errored, self.trace = [], [], {}
        self.temp_by_module = {}
        self._temp_at_start = None
        # Owner 2026-12-10 (parent): unittest's own addSubTest appends a failing subtest to self.failures
        # without going through addFailure, so a harness that overrides only addFailure counts a red subtest
        # as a pass. A green number that covers fewer tests than failed is worse than a red one.
        self.subfailed, self.sub_parents = [], set()

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.failed.append(test.id())
        self.trace[test.id()] = self._exc_info_to_string(err, test)

    def addError(self, test, err):
        super().addError(test, err)
        self.errored.append(test.id())
        self.trace[test.id()] = self._exc_info_to_string(err, test)

    def startTest(self, test):
        super().startTest(test)
        self._temp_at_start = _temp_dirs()

    def stopTest(self, test):
        try:
            after = _temp_dirs()
            if self._temp_at_start is not None:
                new = after - self._temp_at_start
                if new:
                    ident = test.id() if hasattr(test, 'id') else str(test)
                    module = ident.split('.')[1] if ident.startswith('tests.') else ident
                    self.temp_by_module.setdefault(module, set()).update(new)
        finally:
            self._temp_at_start = None
            super().stopTest(test)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is None:
            return
        # subtest.id() carries the parameters, so `test_x (side='home')` says which one broke.
        ident = subtest.id()
        self.subfailed.append(ident)
        self.sub_parents.add(test.id())
        self.trace[ident] = self._exc_info_to_string(err, test)


def _temp_dirs():
    """The temp directories sitting in the temp directory right now, by name.

    Owner 2026-12-09 (parent): the suite left about 300 of them per run, and at 70,650 the machine answered
    `OSError: Too many links` and a whole run went red for a reason that had nothing to do with the code. A green
    that comes from someone cleaning the machine by hand is not a green. This counts them so the run says the
    number instead of the next person finding it as a mystery failure.
    """
    out = set()
    base = tempfile.gettempdir()
    try:
        for name in os.listdir(base):
            # 2026-12-14 (parent): the filter was `name.startswith('tmp')`, so a module that made its directory
            # under another name (mkdtemp(prefix=...), a named cache dir) leaked it where no counter looked. A
            # directory in the temp root is a directory in the temp root; the run compares this set before and
            # after, so the system's own entries never enter the count.
            if os.path.isdir(os.path.join(base, name)):
                out.add(name)
    except OSError:
        return out
    return out


def temp_ceiling():
    """The number of temp dirs a run is allowed to leave behind, or None when no ceiling is recorded."""
    try:
        with open(TEMP_CEILING, encoding='utf-8') as fh:
            for line in fh:
                line = line.split('#', 1)[0].strip()
                if line.isdigit():
                    return int(line)
    except OSError:
        return None
    return None


def modules(argv):
    sys.path.insert(0, ROOT)
    if argv:
        return argv
    names = []
    for f in sorted(os.listdir(os.path.join(ROOT, 'tests'))):
        if f.startswith('test_') and f.endswith('.py'):
            names.append('tests.' + f[:-3])
    return names


def collect_without_moving_the_path(loader, name):
    """Collect one module and put `sys.path` back the way it was.

    parent instructed, 2026-12-17: a module that appends a directory to `sys.path` at import time kept it for every
    module collected after it, so a later module imported a different copy of the same name and measured different
    behaviour - and the failure it produced was an ordinary `AssertionError`, or a `ModuleNotFoundError` that read
    like a missing module rather than a dirty path. Measured in this suite: `channel_display`, `feed_stamp` and
    `name_script` were reported as not found, and every one of those modules passes when it is collected alone.

    The path is the one thing that has to be restored, because it decides what every later import resolves to.
    `sys.modules` is left alone: the tests already collected hold references to their own classes, and dropping a
    name would change what the next module imports rather than put it back.
    """
    before = list(sys.path)
    try:
        return collect_module(loader, name)
    finally:
        sys.path[:] = before


def main(argv):
    names = modules(argv)
    # only a whole run is judged: one module says nothing about what the others leave behind. The dirs this run
    # created are removed either way - cleaning is not judging, and a step that runs one module still leaves its own.
    temp_before = _temp_dirs()
    judge_temp = not argv
    loader = unittest.TestLoader()
    suite = CwdKeepingSuite()
    # Pipeline parent 2026-12-10: a module that collects nothing is not a pass. Nineteen tests in three files were
    # written as module-level functions, so the loader took none of them and the run printed `0 passed, 0 failed,
    # 0 errors` - a number that reads as green and covers nothing. The total hid it because the sum stayed
    # self-consistent; the question has to be asked per module, and the module named.
    empty, uncollected = [], []
    # Pipeline parent 2026-12-13: a file written pytest-style imports pytest, which this environment does not
    # have, so the loader reported one ImportError for the file and the gate counted none of the tests inside it.
    # The stand-in is only installed when the real pytest is missing.
    prepare_environment()
    for name in names:
        loaded, missed = collect_without_moving_the_path(loader, name)
        if loaded.countTestCases() == 0:
            empty.append(name)
        uncollected.extend(missed)
        suite.addTests(loaded)
    # the suite drops every test once it has run, so what it holds is read before the run
    cases = list(_walk(suite))
    key_of = {}
    for test in cases:
        key_of.setdefault(test.id(), test_key(test))
    result = Collect()
    suite.run(result)

    known_ids = known()
    broken = result.failed + result.errored + result.subfailed
    # A known failure is tracked by test name; a subtest id carries its parameters after a space, and one
    # name in the file covers every parameter of that test.
    def is_known(ident):
        return ident in known_ids or ident.split(' (', 1)[0] in known_ids

    new = [t for t in broken if not is_known(t)]
    known_hit = [t for t in broken if is_known(t)]
    # A named failure counts as stale only when the module it lives in was actually run: a step that runs one
    # module says nothing about the others, and must not report them as fixed.
    prefixes = tuple(name + '.' for name in names)
    broke_bases = set(t.split(' (', 1)[0] for t in broken)
    stale = sorted(k for k in known_ids if k.startswith(prefixes) and k not in broke_bases)
    # A test whose subtest failed is not a pass: count the tests that broke, top-level and subtest owners alike.
    broke_tests = set(result.failed) | set(result.errored) | result.sub_parents
    # Pipeline parent 2026-12-11: a skipped test was counted as a pass, so `N passed` covered tests that asserted
    # nothing on this run - and a skip that only shows up in verbose output is a skip nobody sees. The count is by
    # test, not by skip event (a loop of subtests can skip many times in one test), and the summary line carries it
    # so the number a reader looks at every run says how many tests did not judge anything this time.
    skipped_tests = set()
    for test, reason in result.skipped:
        ident = test.id() if hasattr(test, 'id') else str(test)
        skipped_tests.add(ident.split(' (', 1)[0])
    skipped_tests -= broke_tests
    # Pipeline parent 2026-12-13: `TheLaneSaysSoOnce(DiscardedWrite)` collects the three inherited tests again, so
    # counting cases said the suite held three tests it does not hold. The count is by the function that runs: an
    # inherited copy shares its parent's key, so the number does not move while both copies still run.
    unique = len(set(key_of.values()))
    broke_keys = {key_of.get(i, i) for i in broke_tests}
    skipped_keys = {key_of.get(i, i) for i in skipped_tests} - broke_keys
    passed = unique - len(broke_keys) - len(skipped_keys)

    print('tests: %d passed, %d skipped, %d failed, %d errors'
          % (passed, len(skipped_keys), len(result.failed), len(result.errored)))
    print('cases: %d collected, %d unique (an inherited copy counts once, and still runs)'
          % (len(cases), unique))
    for test, reason in result.skipped:
        lines = (reason or '').strip().splitlines()
        print('  skip  %s: %s' % (test.id() if hasattr(test, 'id') else test,
                                  lines[0] if lines else 'no reason given'))
    print('subtests: %d failed' % len(result.subfailed))
    print('known: %d, new: %d, stale: %d' % (len(known_hit), len(new), len(stale)))
    for t in known_hit:
        print('  known  %s' % t)
    for t in stale:
        print('  stale  %s (passing now: take it out of known_failures.txt)' % t)
    for t in new:
        print('\nNEW FAILURE %s\n%s' % (t, result.trace.get(t, '')))
    leaked, ceiling, removed = [], None, []
    if temp_before is not None:
        leaked = sorted(_temp_dirs() - temp_before)
        ceiling = temp_ceiling() if judge_temp else None
        print('temp dirs created by this run: %d' % len(leaked))
        # The number above is the whole run's; this is the same number by module, which is what a fix needs.
        # A module whose directory the run itself cleaned up still appears here: the cleanup is not a fix.
        if result.temp_by_module:
            print('temp dirs a module left behind: %d module(s), %d dir(s)'
                  % (len(result.temp_by_module), sum(len(v) for v in result.temp_by_module.values())))
            for module in sorted(result.temp_by_module, key=lambda m: (-len(result.temp_by_module[m]), m)):
                print('  leak  %-58s %d' % (module, len(result.temp_by_module[module])))
        else:
            print('temp dirs a module left behind: 0 modules, 0 dirs')
    moved = getattr(result, 'cwd_moved', None)
    if moved:
        print('working directory moved by: %d module(s) - each was put back before the next test ran'
              % len(moved))
        for module in sorted(moved, key=lambda m: (-moved[m], m)):
            print('  moved %-58s %d test(s)' % (module, moved[module]))
    else:
        print('working directory moved by: 0 modules')
        # Pipeline parent 2026-12-10: the count was measured and then left on the machine, so every run added to a
        # pile that reached 31,129 and once killed a run at 70,650 with OSError: Too many links. Counting a leak is
        # not cleaning it. The dirs this run created are removed here; the ceiling below still judges what the run
        # produced, so a test that leaks stays visible instead of being tidied out of the number.
        for name in leaked:
            try:
                shutil.rmtree(os.path.join(tempfile.gettempdir(), name), ignore_errors=True)
                removed.append(name)
            except OSError:
                pass
        print('temp dirs removed after the run: %d of %d' % (len(removed), len(leaked)))
        # Pipeline parent 2026-12-10: this line used to print the count the run CREATED while calling it "left
        # behind", so after the removal above it still read 400 against a ceiling of 284 on a run that left none.
        # A counter named for what remains counts what remains: zero is the healthy figure, and any figure above
        # zero is a directory the cleanup could not remove.
        left = sorted(_temp_dirs() - temp_before)
        print('temp dirs left behind: %d (ceiling %s, e.g. %s)'
              % (len(left), 'none recorded' if ceiling is None else ceiling, ', '.join(left[:5]) or 'none'))
    for name in empty:
        print('  empty  %s (0 tests collected: a module that runs nothing is not a pass)' % name)
    for entry in uncollected:
        print('  unseen  %s (declared, and the gate cannot run it)' % entry)
    if empty:
        print('FAILED: %d module(s) collected no tests' % len(empty))
        return 1
    if uncollected:
        print('FAILED: %d test(s) declared and not collected - a test the gate cannot see is worse than none, '
              'because the count says the coverage is there' % len(uncollected))
        return 1
    if new:
        print('FAILED: %d failure(s) not in scripts/known_failures.txt' % len(new))
        return 1
    if ceiling is not None and len(leaked) > ceiling:
        # 2026-12-14 (parent): the ceiling was compared against `left`, which is measured AFTER this run deleted
        # every directory it found - so it could only ever pass. The number the ceiling is about is the one the
        # modules produced (`leaked`), and that is what is judged now.
        print('FAILED: %d temp dir(s) made by modules in this run, above the recorded %d - a test that makes one '
              'has to remove it' % (len(leaked), ceiling))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
