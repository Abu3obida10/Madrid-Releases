#!/usr/bin/env python3
"""Refuse to publish a file this run did not build.

Why this exists (parent 2026-12-07): a lane checks out main, builds, and stages its tree. If its checkout predates
someone else's change and its push happens to win, it publishes its own stale copy of a file it does not own, and
the other lane's change quietly stops existing. Nothing catches that: the push succeeds, the file is valid, the row
count is right, and push_verify compares the commit to the builder's bytes and finds them equal, because they are -
the builder's base was the stale thing.

The rule needs no ownership list, because a list would rot the moment a new file appears: a lane may only commit
files whose content it changed during its own run. Anything else that differs from origin/main was already different
when the run started, which means the run is about to publish somebody else's older bytes.

  stage_guard.py --snapshot              after checkout, before the build: record every tracked file's sha
  stage_guard.py --check                 after git add, before git commit: compare the index with that record
  stage_guard.py --check-commit [REV]    after the commit, before the push: the commit must sit on current
                                         origin/main, and every file in it that differs from origin/main must be
                                         one this run changed

Exit codes, and the two kinds of failure are never confused:

  finding   a file this run did not change would be published over someone else's change -> exit 1, lane stops
  error     the guard itself could not do its job (no snapshot, unreadable file, git failure) -> exit 0, lane runs

A bug in this file must not be able to take out the pipeline. Every run prints which of the two happened.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

SNAPSHOT = '/tmp/stage_guard_snapshot.json'
BASE = 'origin/main'


def sh(*args):
    return subprocess.run(args, capture_output=True, text=True)


def tracked_files():
    return [line for line in sh('git', 'ls-files').stdout.splitlines() if line]


def file_sha(path):
    try:
        with open(path, 'rb') as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None                  # deleted, or never written


def git_sha(path, ref):
    r = subprocess.run(['git', 'show', '%s:%s' % (ref, path)], capture_output=True)
    if r.returncode != 0:
        return None
    return hashlib.sha256(r.stdout).hexdigest()


def load_snapshot():
    with open(SNAPSHOT) as fh:
        return json.load(fh)


def install_hook():
    """Fast feedback: guard every commit in this job, not only the one a workflow remembers to wrap."""
    hook = os.path.join('.git', 'hooks', 'pre-commit')
    os.makedirs(os.path.dirname(hook), exist_ok=True)
    # 2026-12-12 22:12 (parent): the hook ran `python3 scripts/stage_guard.py --check`, a path relative to whatever
    # tree the commit happens in. In a temporary fixture repo that has no scripts/ the commit dies with
    # "can't open file '/tmp/tmpXXXX/scripts/stage_guard.py'", which is how refresh-match-table failed runs 1247 and
    # 1249 six push attempts in a row. The hook carries the absolute path of the guard that installed it.
    guard = os.path.abspath(__file__)
    with open(hook, 'w') as fh:
        fh.write('#!/bin/sh\nexec python3 %s --check\n' % guard)
    os.chmod(hook, 0o755)
    print('stage_guard: pre-commit hook installed')


def snapshot(with_hook=True):
    record = {p: file_sha(p) for p in tracked_files()}
    with open(SNAPSHOT, 'w') as fh:
        json.dump(record, fh)
    print('stage_guard: snapshot of %d tracked file(s) at %s' % (len(record), SNAPSHOT))
    if with_hook:
        install_hook()
    return 0


def verdict(candidates, changed_by_run, describe):
    """candidates: {path: sha the run would publish}. A path the run changed is always allowed."""
    foreign = []
    for path, sha in candidates.items():
        if path in changed_by_run:
            continue
        base = git_sha(path, BASE)
        if base is not None and base == sha:
            continue                 # identical to main: nothing is being overwritten
        foreign.append(path)
    if foreign:
        print('stage_guard: REFUSING to publish %d file(s) this run did not change:' % len(foreign))
        for p in foreign:
            print('  %-46s %s' % (p, describe))
        print('That is a stale checkout publishing over someone else\'s change. Nothing was committed.')
        return 1
    print('stage_guard: %d file(s) checked, every one changed by this run' % len(candidates))
    return 0


def check_index():
    before = load_snapshot()
    staged = [p for p in sh('git', 'diff', '--cached', '--name-only').stdout.splitlines() if p]
    candidates = {}
    changed = set()
    for p in staged:
        now = file_sha(p)
        if before.get(p) != now:
            changed.add(p)           # this run wrote it: the lane's own output
        else:
            candidates[p] = now
    return verdict(candidates, changed, 'differs from origin/main, unchanged since checkout')


def check_commit(ref):
    before = load_snapshot()
    if sh('git', 'merge-base', '--is-ancestor', BASE, ref).returncode != 0:
        print('stage_guard: REFUSING: %s is not built on current %s.' % (ref, BASE))
        print('A stale base publishes this run\'s whole-file rebuilds over everything that landed since the '
              'checkout. The lane must reset to %s and rebuild; nothing was pushed.' % BASE)
        return 1
    names = [p for p in sh('git', 'diff', '--name-only', '%s..%s' % (BASE, ref)).stdout.splitlines() if p]
    candidates = {}
    changed = set()
    for p in names:
        sha = git_sha(p, ref)
        if sha is None:
            continue                 # deleted by this run
        if before.get(p) != sha:
            changed.add(p)
        else:
            candidates[p] = sha
    return verdict(candidates, changed, 'in the commit, unchanged since checkout')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--snapshot', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--check-commit', nargs='?', const='HEAD', default=None, metavar='REV')
    ap.add_argument('--no-hook', action='store_true', help='take the snapshot without installing the hook')
    a = ap.parse_args()
    try:
        if a.snapshot:
            return snapshot(with_hook=not a.no_hook)
        if a.check:
            return check_index()
        if a.check_commit:
            return check_commit(a.check_commit)
        ap.print_help()
        return 2
    except Exception as exc:                                  # noqa: BLE001 - a crash is reported, not raised
        # 2026-12-18 (parent 08:38 Cairo): this said "fail open, loudly" and returned 0 - an internal error read as a
        # pass, which is the shape he named («حارس بيرجع 0 لما ميقدرش يقيس»). It is not a finding either, so it exits 3:
        # NOT MEASURED, with the error on the line.
        print('::error::stage_guard: INTERNAL ERROR, this is not a finding and not a pass: %s: %s'
              % (type(exc).__name__, exc))
        if not os.path.exists(SNAPSHOT) and (a.check or a.check_commit):
            print('stage_guard: no snapshot at %s. The lane must take one after checkout.' % SNAPSHOT)
        return 3


if __name__ == '__main__':
    sys.exit(main())
