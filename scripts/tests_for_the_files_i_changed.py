#!/usr/bin/env python3
"""Run the tests that own the files this branch changes, before the push.

Parent 2026-12-16 14:40 (Cairo): "شغّل التست اللي بيملك الأرتيفاكت" was a habit, and a habit executed wrong once
cost four failing runs and a live lane that stopped publishing for four hours. A habit is not a guard.

b340df095 changed scripts/live_from_lane.py. The new test for the change passed, so the push went out - and
tests/test_live_from_lane.py, the module that owns that function, failed on its first assertion. The lane's unit-test
step stops the lane, so match_live.json sat at last_read_utc 08:21:09Z with a fixture at 14:30Z.

This script answers one question: which test modules name the files I changed? It runs them through
scripts/run_tests.py and exits with its code.

Usage:
  tests_for_the_files_i_changed.py [--rev origin/main] [--list] [--dry-run]

Exit: 0 when every owning module passed, 1 when one failed, 3 when the change touched no module with a test
(printed, because "no test found" is not the same answer as "tests passed").
"""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, 'tests')
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')


def changed_files(rev):
    out = subprocess.run(['git', 'diff', '--name-only', '%s...HEAD' % rev],
                         cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit('git diff failed: %s' % out.stderr.strip())
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


def stems_of(files):
    """The name a test would use for a changed file: the module or the file itself."""
    stems = {}
    for f in files:
        base = os.path.basename(f)
        if base.endswith('.py'):
            stems[base[:-3]] = f
        elif base.endswith(('.yml', '.yaml')):
            # a workflow is named by the test that reads it, so both the file name and its stem are searched
            stems[base] = f
            stems[base.rsplit('.', 1)[0]] = f
        else:
            stems[base] = f
    return stems


def owning_tests(files):
    stems = stems_of(files)
    if not stems:
        return [], {}
    found = []
    why = {}
    for name in sorted(os.listdir(TESTS)):
        if not (name.startswith('test_') and name.endswith('.py')):
            continue
        body = open(os.path.join(TESTS, name), encoding='utf-8', errors='replace').read()
        hits = sorted(s for s in stems if re.search(r'(?<![\w])%s(?![\w])' % re.escape(s), body))
        if hits:
            mod = 'tests.' + name[:-3]
            found.append(mod)
            why[mod] = [stems[s] for s in hits]
    return found, why


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--rev', default='origin/main')
    ap.add_argument('--list', action='store_true', help='print the modules and stop')
    ap.add_argument('--dry-run', action='store_true', help='print the command and stop')
    a = ap.parse_args(argv)

    files = changed_files(a.rev)
    mods, why = owning_tests(files)
    print('changed: %d file(s) against %s' % (len(files), a.rev))
    for f in files:
        print('  %s' % f)
    if not mods:
        print('no test module names any changed file - nothing measured, which is not the same as passing')
        return 3
    print('owning modules: %d' % len(mods))
    for m in mods:
        print('  %-58s <- %s' % (m, ', '.join(why[m])))
    if a.list or a.dry_run:
        return 0
    cmd = [sys.executable, os.path.join(ROOT, 'scripts', 'run_tests.py')] + mods
    print('running: %s' % ' '.join(['python3', 'scripts/run_tests.py'] + mods))
    rc = subprocess.run(cmd, cwd=ROOT).returncode
    if rc != 0:
        print('REFUSED: an owning module failed. A change is not ready because its own new test passes - the '
              'module that owns the function has to pass too.')
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
