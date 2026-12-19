#!/usr/bin/env python3
"""Every guard must have a line in the guards lane, and the exceptions must be written down.

Owner 2026-12-08 (parent): "a guard nobody calls is not a guard, it is a file." A scan of this repo found nine of
them - centre_guard, served_refs_guard, identity_guard, guard_regressions, league_scorers_guard,
check_match_satellite, check_update_manifest, canon_writer_guard and push_guard - plus two that ran only inside a
lane that never completed. Every one of them was written to stop a defect that had already happened, and every one
of them could not.

The lane that fixes that is .github/workflows/guards.yml, which runs the guards and fails with the list of the ones
that failed. This file is the guard of that lane, and it fails when

  - a guard in scripts/ has no line in the lane: neither run by GUARDS nor explained in SKIP,
  - a SKIP line carries no reason (a silent exception is the defect this file is about),
  - a line names a script that does not exist, so the list can rot without anyone noticing,
  - a guard is both run and skipped.

An exception is allowed. An unwritten exception is not.

usage: guard_callers.py [--lane PATH] [--root DIR]
"""
import argparse
import os
import re
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 2026-12-19: `^guard_[a-z_]+\.py$` was missing. Sixteen guards named with the prefix - guard_latin_digits,
# guard_commentator_attempts, guard_the_served_file_is_the_one_in_the_repo and thirteen more - were not guards as
# far as this file was concerned, so nothing required them to have a line and they could go quiet for ever.
# What counts as a guard: the file names this repo has used for them. A new convention is a new pattern here,
# deliberately - a guard that appears without anyone deciding it is a guard is the defect this file is about.
GUARD_PATTERNS = (r'_guard\.py$', r'^guard_[a-z_]+\.py$', r'^check_[a-z_]+\.py$', r'^assert_[a-z_]+\.py$', r'^push_verify\.py$',
                  r'^publish_integrity\.py$', r'^guard_regressions\.py$', r'^guard_callers\.py$')

RUN_KEY = 'GUARDS'
SKIP_KEY = 'SKIP'


def _read(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return fh.read()
    except OSError:
        return ''


def guards(root):
    """Every guard script in scripts/, by path relative to the root."""
    out = []
    try:
        names = sorted(os.listdir(os.path.join(root, 'scripts')))
    except OSError:
        return out
    for name in names:
        if name.endswith('.py') and any(re.search(p, name) for p in GUARD_PATTERNS):
            out.append('scripts/' + name)
    return out


def block(text, key):
    """The lines of a YAML block scalar `KEY: |`, with the indentation stripped."""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        m = re.match(r'^(\s*)%s:\s*\|\s*$' % key, line)
        if not m:
            continue
        indent = len(m.group(1))
        for nxt in lines[i + 1:]:
            if not nxt.strip():
                out.append('')
                continue
            if len(nxt) - len(nxt.lstrip()) <= indent:
                break
            out.append(nxt.strip())
        break
    return [ln for ln in out if ln.strip()]


def entries(raw):
    """(what to run, the comment after it). The shell loop strips the comment the same way."""
    out = []
    for line in raw:
        body, _, comment = line.partition('#')
        body = body.strip()
        if body:
            out.append((body, comment.strip()))
    return out


def scan(root, lane=None):
    """(rows, findings). rows: (guard, state, note) with state in RUNS / SKIPPED / NOTHING.

    Owner 2026-12-09 (parent): the guards lane was split in two - the guards that read the worker run hourly, the ones
    that only read the repo run on every push - so a guard counts as RUNS when ANY lane runs it. `lane` takes one path
    or a list of them.
    """
    if lane is None:
        base = os.path.join(root, '.github', 'workflows')
        lanes = [os.path.join(base, 'guards.yml')]
        extra = os.path.join(base, 'guards-worker.yml')
        if os.path.exists(extra):
            lanes.append(extra)
    else:
        lanes = list(lane) if isinstance(lane, (list, tuple)) else [lane]
    findings = []
    run, skip = [], []
    for one in lanes:
        text = _read(one)
        if not text:
            findings.append('%s is missing: nothing in this repo runs a guard' % one)
            continue
        run += entries(block(text, RUN_KEY))
        skip += entries(block(text, SKIP_KEY))
    lane = ' + '.join(lanes)
    run_scripts = [e[0].split()[0] for e in run]
    skip_map = dict(skip)
    skip_scripts = list(skip_map)

    for s in run_scripts:
        if not os.path.exists(os.path.join(root, s)):
            findings.append('%s is in %s but does not exist - prune the line' % (s, RUN_KEY))
    for s in skip_scripts:
        if not os.path.exists(os.path.join(root, s)):
            findings.append('%s is in %s but does not exist - prune the line' % (s, SKIP_KEY))
        if not skip_map[s]:
            findings.append('%s is skipped with no reason: write one after a # on the same line' % s)
    for s in sorted(set(run_scripts) & set(skip_scripts)):
        findings.append('%s is both run and skipped' % s)

    rows = []
    for s in guards(root):
        if s in run_scripts:
            rows.append((s, 'RUNS', ''))
        elif s in skip_scripts:
            rows.append((s, 'SKIPPED', skip_map[s]))
        else:
            rows.append((s, 'NOTHING', ''))
            findings.append('%s is a guard and %s neither runs it nor explains it' % (s, lane))
    return rows, findings


def stray_tests(root):
    """Findings for test files in a directory nothing runs.

    2026-12-17 (parent 11:08 Cairo): twelve test modules had been moved out of `scripts/tests/` into `tests/`, and the
    directory was gone - which is the fix, and not a rule. A directory that is absent does not stop the next person
    from recreating it, and the first one who does gets a test that passes and runs nowhere, which is worse than no
    test: `scripts/tests_for_paths.py` reads `tests/` and nothing else, so a module left under `scripts/tests/` is
    never collected by the runner or the gate.
    """
    findings = []
    stray = os.path.join(root, 'scripts', 'tests')
    if os.path.isdir(stray):
        found = sorted(f for f in os.listdir(stray) if f.endswith('.py'))
        if found:
            findings.append('scripts/tests/ holds %d .py file(s) (%s): the tests live in tests/ and '
                            'scripts/tests_for_paths.py reads nothing else, so a test here runs nowhere'
                            % (len(found), ', '.join(found[:3]) + (' ...' if len(found) > 3 else '')))
    return findings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lane', action='append',
                    help='a guards lane (repeatable); the default is the push lane and the hourly worker lane')
    ap.add_argument('--root', default=ROOT)
    a = ap.parse_args()
    rows, findings = scan(a.root, a.lane)
    findings += stray_tests(a.root)
    run = sum(1 for r in rows if r[1] == 'RUNS')
    skip = sum(1 for r in rows if r[1] == 'SKIPPED')
    print('guard_callers: %d guard(s) in scripts/, %d run by the lane, %d skipped with a reason, %d finding(s)'
          % (len(rows), run, skip, len(findings)))
    for s, state, note in rows:
        if state == 'RUNS':
            print('  RUNS     %-44s' % s)
        elif state == 'SKIPPED':
            print('  SKIPPED  %-44s %s' % (s, note))
        else:
            print('  NOTHING  %-44s neither run nor explained' % s)
    for f in findings:
        print('  FAIL %s' % f)
    return 1 if findings else 0


if __name__ == '__main__':
    sys.exit(main())
