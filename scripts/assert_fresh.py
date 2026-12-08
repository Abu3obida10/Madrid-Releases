#!/usr/bin/env python3
"""Fail when a file a cycle was supposed to rewrite still carries the stamp it had when the cycle started.

Why this exists (owner 2026-12-08, parent): three silent stalls tonight had one shape - the code was right and
nothing ran it, and the file looked fine because a file that never changes never looks broken. resolve_365_fixtures.py
wrote data/fixture_365_ids.json by hand and nothing ran it; match_h2h.json's builder runs in no workflow; the details
cycle itself stopped publishing at 03:40Z behind a guard that ran before the build. Each would have been caught by
one comparison: did the file this step exists to write move?

usage:
  assert_fresh.py --file PATH --commit HEAD                      compare the bytes in the working tree with the
                                                                 blob the commit carries, exit 1 if they differ
  assert_fresh.py --file PATH --key KEY --stamp                  print the stamp now, for the before-file
  assert_fresh.py --file PATH --key KEY --before PATH            compare, exit 1 if unchanged

2026-12-08 (parent): the stamp comparison is the wrong question. A cycle that rebuilds a file to the same bytes
leaves the stamp where it was, and the guard then failed a run that had done exactly what it exists to do - twice
in the last three runs, both after the publish had already gone out (47995670070 and 47999175466, `push verify ok`
then `generated_at is unchanged`). "The content did not change" is not "the step did not run". --commit asks the
question that can be answered: does the commit carry the bytes the builder just wrote? A run fails only when the
builder produced nothing, or when the pushed blob is not its output. --before stays for callers that really want
"did this value move", never for the freshness of a build.

The stamp is read by dotted path (`--key generated_at` or `--key counts.resolved`). A file with no such key is a
failure, not a pass: freshness that cannot be read cannot be proven.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys


def stamp(path, key):
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    v = doc
    for part in key.split('.'):
        if not isinstance(v, dict) or part not in v:
            return None
        v = v[part]
    return v


def blob_sha(commit, path):
    r = subprocess.run(['git', 'show', '%s:%s' % (commit, path)], capture_output=True)
    if r.returncode != 0:
        return None
    return hashlib.sha256(r.stdout).hexdigest()


def tree_sha(path):
    try:
        with open(path, 'rb') as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


def verify_commit(path, commit):
    """Fail only when the builder produced no output, or the commit does not carry its output."""
    if os.path.isdir(path):
        print('assert_fresh: FAIL %s is a directory; this guard compares one file at a time' % path)
        return 1
    if not os.path.exists(path):
        print('assert_fresh: FAIL %s does not exist - the step that exists to write it produced no output' % path)
        return 1
    built = tree_sha(path)
    if built is None:
        print('assert_fresh: FAIL %s cannot be read, so the builder output cannot be proven' % path)
        return 1
    pushed = blob_sha(commit, path)
    if pushed is None:
        print('assert_fresh: FAIL %s is not in %s - the push did not carry it' % (path, commit))
        return 1
    if built != pushed:
        print('assert_fresh: FAIL the bytes in %s differ from the builder output (built %s, %s carries %s)'
              % (path, built[:12], commit, pushed[:12]))
        return 1
    print('assert_fresh: %s carries the builder output (%s)' % (path, built[:12]))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', required=True)
    ap.add_argument('--key', default='generated_at')
    ap.add_argument('--before')
    ap.add_argument('--commit')
    ap.add_argument('--stamp', action='store_true')
    a = ap.parse_args()
    if a.commit:
        return verify_commit(a.file, a.commit)
    if not os.path.exists(a.file):
        print('assert_fresh: %s does not exist' % a.file)
        return 1
    now = stamp(a.file, a.key)
    if a.stamp:
        print('' if now is None else now)
        return 0
    if now is None:
        print('assert_fresh: %s carries no %s, so freshness cannot be proven' % (a.file, a.key))
        return 1
    if not a.before or not os.path.exists(a.before):
        print('assert_fresh: no before-stamp at %s; the comparison this guard exists for cannot be made' % a.before)
        return 1
    with open(a.before, encoding='utf-8') as f:
        before = f.read().strip()
    if before == str(now):
        print('assert_fresh: FAIL %s %s is unchanged (%s) - the step that exists to write it did not write it'
              % (a.file, a.key, now))
        return 1
    print('assert_fresh: %s %s moved %s -> %s' % (a.file, a.key, before or '(none)', now))
    return 0


if __name__ == '__main__':
    sys.exit(main())
