#!/usr/bin/env python3
"""Fail when any reader step recorded in data/lane_steps/ ended with a code that is not 0.

Runs as the last step of the channels lane, after the push, so what the lane built still publishes and the failure
is still loud. Exit 0 with nothing recorded is deliberate: this reports a recorded failure, it does not judge a
step that has no record (the day listing has its own record and check).
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def failures(directory=None):
    directory = directory or os.path.join(ROOT, 'data', 'lane_steps')
    bad, seen = [], []
    for path in sorted(glob.glob(os.path.join(directory, '*.json'))):
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as e:
            bad.append((os.path.basename(path), 'unreadable (%s)' % e, []))
            continue
        seen.append(doc.get('step'))
        if doc.get('exit_code') != 0:
            bad.append((doc.get('step') or os.path.basename(path), doc.get('exit_code'), doc.get('log_tail') or []))
    return bad, seen


def main(argv):
    bad, seen = failures(argv[0] if argv else None)
    print('lane steps recorded: %s' % ', '.join(str(s) for s in seen))
    for step, code, tail in bad:
        print('::error::CHANNELS LANE: step %s failed (exit %s): %s' % (step, code, ' | '.join(tail)[:500]))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
