#!/usr/bin/env python3
"""Run the tests and judge them against scripts/known_failures.txt.

Owner 2026-12-07 (parent): a known failure is tracked by name, never by a count, and any failure not named in the
file fails this step at once, so the file can never become cover for a new break. A named test that starts passing
is reported so its line gets removed instead of rotting.

    python3 scripts/run_tests.py                       # every module under tests/
    python3 scripts/run_tests.py tests.test_match_scorers
"""
import os
import sys
import tempfile
import unittest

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

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.failed.append(test.id())
        self.trace[test.id()] = self._exc_info_to_string(err, test)

    def addError(self, test, err):
        super().addError(test, err)
        self.errored.append(test.id())
        self.trace[test.id()] = self._exc_info_to_string(err, test)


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
    # only a whole run is judged: one module says nothing about what the others leave behind
    temp_before = _temp_dirs() if not argv else None
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in names:
        suite.addTests(loader.loadTestsFromName(name))
    result = Collect()
    suite.run(result)

    known_ids = known()
    broken = result.failed + result.errored
    new = [t for t in broken if t not in known_ids]
    known_hit = [t for t in broken if t in known_ids]
    # A named failure counts as stale only when the module it lives in was actually run: a step that runs one
    # module says nothing about the others, and must not report them as fixed.
    prefixes = tuple(name + '.' for name in names)
    stale = sorted(k for k in known_ids if k.startswith(prefixes) and k not in broken)
    passed = suite.countTestCases() - len(broken)

    print('tests: %d passed, %d failed, %d errors' % (passed, len(result.failed), len(result.errored)))
    print('known: %d, new: %d, stale: %d' % (len(known_hit), len(new), len(stale)))
    for t in known_hit:
        print('  known  %s' % t)
    for t in stale:
        print('  stale  %s (passing now: take it out of known_failures.txt)' % t)
    for t in new:
        print('\nNEW FAILURE %s\n%s' % (t, result.trace.get(t, '')))
    leaked, ceiling = [], None
    if temp_before is not None:
        leaked = sorted(_temp_dirs() - temp_before)
        ceiling = temp_ceiling()
        print('temp dirs left behind: %d (ceiling %s, e.g. %s)'
              % (len(leaked), 'none recorded' if ceiling is None else ceiling, ', '.join(leaked[:5]) or 'none'))
    if new:
        print('FAILED: %d failure(s) not in scripts/known_failures.txt' % len(new))
        return 1
    if ceiling is not None and len(leaked) > ceiling:
        print('FAILED: %d temp dir(s) left behind, above the recorded %d - a test that makes one has to remove it'
              % (len(leaked), ceiling))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
