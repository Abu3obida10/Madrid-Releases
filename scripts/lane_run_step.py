#!/usr/bin/env python3
"""Run one lane command, record how it ended, and let the lane carry on to its publish.

Pipeline parent 2026-12-10: the channels step ended in `exit $rc` over six `python3 ... || rc=1` lines, so one
command returning non-zero took the whole publish with it. The 12:00:55Z run spent 27 minutes reading, one command
failed, and `State, check, commit, push` was skipped - match_channels.json stood at 11:41:55Z while 66 of its
broadcast records had no platform, and nothing was written down about which command fell.

The split that was missing: the readers are what fail (a site refuses, a page changes shape), and the writers are
what has to publish whatever the readers did manage. So each command runs through here. Its exit code, its output
and the moment go to data/lane_steps/<step>.json through the recorder the lane already has, the output is still
printed so the job log carries it, and this script exits 0 whatever the command did - a recorded failure is not a
stopped lane. scripts/check_lane_steps.py runs after the push and turns any non-zero record into a red run, so the
failure is loud and the file is published first.

`--required` is for a command whose failure really does mean nothing can be published; none of the six is one today.
"""
import argparse
import os
import subprocess
import sys

import record_lane_step as rec


def run(step, command, log_dir='/tmp', cwd=None, now=None):
    """Run `command`, record it, return the record. The command's output goes to stdout and to its own log."""
    log = os.path.join(log_dir, 'lane_step_%s.log' % step)
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=cwd)
    out = proc.stdout or ''
    with open(log, 'w', encoding='utf-8') as fh:
        fh.write(out)
    sys.stdout.write(out)
    doc = rec.record(step, proc.returncode, log, now=now)
    print('lane step %s: exit %d%s'
          % (step, proc.returncode,
             '' if doc['ok'] else ' - recorded in data/lane_steps/%s.json, the lane continues' % step))
    return doc


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--step', required=True)
    ap.add_argument('--log-dir', default='/tmp')
    ap.add_argument('--required', action='store_true',
                    help='exit non-zero when the command failed (only for a command nothing can be published without)')
    ap.add_argument('--now', default=None)
    ap.add_argument('command', nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    command = [c for c in a.command if c != '--']
    if not command:
        print('lane_run_step: no command after --', file=sys.stderr)
        return 2
    doc = run(a.step, command, log_dir=a.log_dir, now=a.now)
    if a.required and not doc['ok']:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
