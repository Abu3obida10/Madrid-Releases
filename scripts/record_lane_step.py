#!/usr/bin/env python3
"""Write down how one reader step of the channels lane ended: data/lane_steps/<step>.json.

Owner 2026-12-09 (parent 11:54): four readers inside a lane that publishes ended in `echo "::warning::"`, and 3.2 hours
passed without anyone knowing the day layer had not been read. Each step keeps its own exit code and log tail here; a
last step (scripts/check_lane_steps.py) fails the run when any recorded code is not 0. Always exits 0: it records a
failure, it is not one.
"""
import argparse
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, 'data', 'lane_steps')


def _tail(path, lines=8):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            got = [ln.rstrip() for ln in fh if ln.strip()]
    except OSError:
        return []
    return [ln[:400] for ln in got[-lines:]]


def record(step, code, log, now=None, out_dir=None):
    if not re.match(r'^[a-z0-9_]+$', step):
        raise ValueError('step name must be [a-z0-9_]+: %r' % step)
    now = now or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    out_dir = out_dir or OUT_DIR
    os.makedirs(out_dir, exist_ok=True)
    doc = {'schema': 'lane-step-last-run/1', 'step': step, 'ran_at': now, 'last_run_at': now,
           'exit_code': code, 'ok': code == 0, 'log_tail': _tail(log)}
    path = os.path.join(out_dir, step + '.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    return doc


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--step', required=True)
    ap.add_argument('--exit-code', type=int, required=True)
    ap.add_argument('--log', required=True)
    ap.add_argument('--now', default=None)
    a = ap.parse_args(argv)
    doc = record(a.step, a.exit_code, a.log, a.now)
    print('lane_step %s: exit_code %d' % (doc['step'], doc['exit_code']))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
