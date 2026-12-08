#!/usr/bin/env python3
"""Fail when a file a cycle was supposed to rewrite still carries the stamp it had when the cycle started.

Why this exists (owner 2026-12-08, parent): three silent stalls tonight had one shape - the code was right and
nothing ran it, and the file looked fine because a file that never changes never looks broken. resolve_365_fixtures.py
wrote data/fixture_365_ids.json by hand and nothing ran it; match_h2h.json's builder runs in no workflow; the details
cycle itself stopped publishing at 03:40Z behind a guard that ran before the build. Each would have been caught by
one comparison: did the file this step exists to write move?

usage:
  assert_fresh.py --file PATH --key KEY --stamp                  print the stamp now, for the before-file
  assert_fresh.py --file PATH --key KEY --before PATH            compare, exit 1 if unchanged

The stamp is read by dotted path (`--key generated_at` or `--key counts.resolved`). A file with no such key is a
failure, not a pass: freshness that cannot be read cannot be proven.
"""
import argparse
import json
import os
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', required=True)
    ap.add_argument('--key', default='generated_at')
    ap.add_argument('--before')
    ap.add_argument('--stamp', action='store_true')
    a = ap.parse_args()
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
