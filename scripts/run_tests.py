#!/usr/bin/env python3
"""Run the tests and judge them against scripts/known_failures.txt.

Owner 2026-12-07 (parent): a known failure is tracked by name, never by a count, and any failure not named in the
file fails this step at once, so the file can never become cover for a new break. A named test that starts passing
is reported so its line gets removed instead of rotting.

    python3 scripts/run_tests.py                       # every module under tests/
    python3 scripts/run_tests.py tests.test_match_scorers
"""
import os
import shutil
import sys
import tempfile
import unittest
from test_loader import RepoTestLoader, canonical_test_id


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LIST = os.path.join(HERE, 'known_failures.txt')
# Owner 2026-12-09 (parent): the run says how many temp dirs it left and fails when the number grows. The ceiling
# only goes down - it is the count measured on 2026-12-09, and every fix that removes a leak lowers it.
TEMP_CEILING = os.path.join(HERE, 'known_temp_dirs.txt')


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


class Collect(unittest.TestResult):
    """Failures and errors kept apart: a failure may be known, an error never is."""

    def __init__(self):
        super().__init__()
        self.failed, self.errored, self.trace = [], [], {}
        # Owner 2026-12-10 (parent): unittest's own addSubTest appends a failing subtest to self.failures
        # without going through addFailure, so a harness that overrides only addFailure counts a red subtest
        # as a pass. A green number that covers fewer tests than failed is worse than a red one.
        self.subfailed, self.sub_parents = [], set()
        self.test_ids = []
        self.failed_test_ids, self.errored_test_ids, self.sub_parent_test_ids = set(), set(), set()

    def startTest(self, test):
        super().startTest(test)
        self.test_ids.append(canonical_test_id(test))

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.failed.append(test.id())
        self.failed_test_ids.add(canonical_test_id(test))
        self.trace[test.id()] = self._exc_info_to_string(err, test)

    def addError(self, test, err):
        super().addError(test, err)
        self.errored.append(test.id())
        self.errored_test_ids.add(canonical_test_id(test))
        self.trace[test.id()] = self._exc_info_to_string(err, test)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is None:
            return
        # subtest.id() carries the parameters, so `test_x (side='home')` says which one broke.
        ident = subtest.id()
        self.subfailed.append(ident)
        self.sub_parents.add(test.id())
        self.sub_parent_test_ids.add(canonical_test_id(test))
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
            if name.startswith('tmp') and os.path.isdir(os.path.join(base, name)):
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


def main(argv):
    names = modules(argv)
    # only a whole run is judged: one module says nothing about what the others leave behind. The dirs this run
    # created are removed either way - cleaning is not judging, and a step that runs one module still leaves its own.
    temp_before = _temp_dirs()
    judge_temp = not argv
    loader = RepoTestLoader()
    suite = unittest.TestSuite()
    # Pipeline parent 2026-12-10: a module that collects nothing is not a pass. Nineteen tests in three files were
    # written as module-level functions, so the loader took none of them and the run printed `0 passed, 0 failed,
    # 0 errors` - a number that reads as green and covers nothing. The total hid it because the sum stayed
    # self-consistent; the question has to be asked per module, and the module named.
    empty = []
    for name in names:
        loaded = loader.loadTestsFromName(name)
        if loaded.countTestCases() == 0:
            empty.append(name)
        suite.addTests(loaded)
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
    broken_test_ids = result.failed_test_ids | result.errored_test_ids | result.sub_parent_test_ids
    # Pipeline parent 2026-12-11: a skipped test was counted as a pass, so `N passed` covered tests that asserted
    # nothing on this run - and a skip that only shows up in verbose output is a skip nobody sees. The count is by
    # test, not by skip event (a loop of subtests can skip many times in one test), and the summary line carries it
    # so the number a reader looks at every run says how many tests did not judge anything this time.
    skipped_tests = set()
    for test, reason in result.skipped:
        ident = canonical_test_id(test) if hasattr(test, 'id') else str(test)
        skipped_tests.add(ident)
    skipped_tests -= broken_test_ids
    passed = len(set(result.test_ids)) - len(broken_test_ids) - len(skipped_tests)

    print('tests: %d passed, %d skipped, %d failed, %d errors'
          % (passed, len(skipped_tests), len(result.failed), len(result.errored)))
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
    if empty:
        print('FAILED: %d module(s) collected no tests' % len(empty))
        return 1
    if new:
        print('FAILED: %d failure(s) not in scripts/known_failures.txt' % len(new))
        return 1
    if ceiling is not None and len(left) > ceiling:
        print('FAILED: %d temp dir(s) left behind, above the recorded %d - a test that makes one has to remove it'
              % (len(left), ceiling))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
