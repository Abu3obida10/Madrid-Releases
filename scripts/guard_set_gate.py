#!/usr/bin/env python3
"""guards.yml is a gate, not a report that is always red.

2026-12-13 (parent): 39 guards run in this lane and 14 were red, several of them red for weeks. A lane that is
always red is not a gate: it teaches everyone that red is the weather, and the next real failure reads as more of
the same. The guards are not wrong - the lane was never asked to tell the difference between "red since before you
arrived" and "red because of you".

So every red that exists today is written down in scripts/guards_baseline.json with its exit code and the first
line of its message, and this gate fails on anything that is not in that file. A guard that is red and recorded is
a known debt with an owner; a guard that is red and NOT recorded stops the lane. When a recorded guard goes green,
the gate says so and asks for the line to come out - `--update` rewrites the file, and it is run by a person or a
lane, never by the check itself: a guard that writes is a build step with a verdict attached.

A guard this machine cannot measure (no GITHUB_TOKEN, so no run history) is recorded as measured=false and is
reported as UNMEASURED. It never counts as a new red and never counts as green.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = 'guard_set_gate.py'


def guards_from_lane(path):
    """The guard command lines a lane runs, with the same rule the workflow uses: everything before a #."""
    try:
        text = open(path, encoding='utf-8').read()
    except OSError:
        return []
    m = re.search(r'GUARDS: \|\n(.*?)(?:\n\s*SKIP:|\Z)', text, re.S)
    if not m:
        return []
    out = []
    for line in m.group(1).splitlines():
        g = line.split('#')[0].strip()
        if g and SELF not in g:
            out.append(g)
    return out


VERDICT_PREFIXES = ('GREW', 'GONE', 'SHRANK', 'FAIL', 'FAILED', 'BLOCKING', 'REFUSED', 'UNMEASURED',
                    'NOT A PASS', 'ERROR')


def run(line, timeout=900):
    """(rc, verdict message) for one guard line - the line that justifies the exit code, or ''.

    2026-12-17 (parent 11:32 Cairo): this used to fall back to the LAST line the guard printed, so
    `orphan_details_guard.py` - which prints `GREW duplicate_of_served 1, recorded 0` and then two `ok` counters -
    was recorded as `ok ... placeable 0`. The baseline then read as a guard saying OK while exiting 1, and a decision
    was taken to remove two working guards on the strength of it. A recorded red names the line the guard itself
    pointed at: `::error::` first, then a line that opens with a verdict word. When the guard prints neither, nothing
    is recorded as the reason - the caller writes `measured: false`, because a reason nobody printed is not a reason.
    """
    try:
        p = subprocess.run(['python3'] + shlex.split(line), capture_output=True, text=True,
                           timeout=timeout, stdin=subprocess.DEVNULL, cwd=os.path.dirname(HERE))
    except subprocess.TimeoutExpired:
        return 124, 'timed out after %ds' % timeout
    out = (p.stdout or '') + (p.stderr or '')
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    for l in lines:
        if '::error::' in l:
            return p.returncode, l[:200]
    for l in lines:
        head = l.split()[0].rstrip(':') if l.split() else ''
        if head in VERDICT_PREFIXES:
            return p.returncode, l[:200]
    return p.returncode, ''


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--lane', default=os.path.join(os.path.dirname(HERE), '.github/workflows/guards.yml'))
    ap.add_argument('--baseline', default=os.path.join(HERE, 'guards_baseline.json'))
    ap.add_argument('--update', action='store_true',
                    help='rewrite the baseline from this run - a person or a lane runs this, not the check')
    a = ap.parse_args(argv)

    lines = guards_from_lane(a.lane)
    if not lines:
        # Owner 2026-12-19 (via parent): a gate that reads nothing has not judged anything, so it is 3 and not a
        # verdict about the guards. 124 is left alone on purpose: that is `timeout`'s code for the guard under
        # test, and the gate cannot tell it from a guard that returns 124 itself.
        print('NOT MEASURED: guard_set_gate: no guard lines found in %s - a gate that reads nothing passes '
              'everything' % a.lane)
        return 3
    known = {k: v for k, v in load(a.baseline).items() if not k.startswith('_')}
    if not known and not a.update:
        print('NOT MEASURED: guard_set_gate: no baseline at %s - a gate with no baseline cannot tell new red '
              'from old' % a.baseline)
        return 3

    new_red, lowered, measured, unmeasured, unrecorded_unmeasured = [], [], {}, [], []
    results = {}
    for line in lines:
        rc, first = run(line)
        results[line] = (rc, first)
        if rc == 0:
            measured[line] = (0, first)
            if line in known and known[line].get('rc', 0) != 0:
                lowered.append(line)
            continue
        entry = known.get(line)
        if entry is None:
            if 'no token' in first.lower():
                unrecorded_unmeasured.append((line, rc, first))
            else:
                new_red.append((line, rc, first))
            continue
        if entry.get('measured') is False:
            unmeasured.append((line, rc, first))
            continue
        if rc != entry.get('rc'):
            new_red.append((line, rc, first))
        else:
            measured[line] = (rc, first)

    print('guard_set_gate: %d guard line(s) | %d recorded red | %d new red | %d lowered | %d unmeasured'
          % (len(lines), sum(1 for l in lines if l in known and known[l].get('measured') is not False
                             and known[l].get('rc', 0) != 0),
             len(new_red) + len(unrecorded_unmeasured), len(lowered), len(unmeasured)))
    for line, rc, first in new_red:
        print('::error:: guard_set_gate: %s is red (rc=%d) and is not in the baseline - %s' % (line, rc, first))
    for line, rc, first in unrecorded_unmeasured:
        print('::error:: guard_set_gate: %s could not be measured here (rc=%d) and is not in the baseline - %s'
              % (line, rc, first))
    for line in lowered:
        # Owner 2026-12-19 (parent): this used to be a plain LOWER line, and `lowered` was one of the three
        # conditions that failed the run - so a tree that got BETTER stayed red, and the lane that was supposed to
        # reward a fixed guard punished it. A recorded red that goes green is good news with a chore attached: the
        # line comes out of the baseline. It is a warning now, and the run's verdict is `new_red` alone.
        print('::warning::LOWER guard_set_gate: %s is green now and the baseline records rc=%s - take the line out'
              % (line, known[line].get('rc')))
    for line, rc, first in unmeasured:
        print('UNMEASURED guard_set_gate: %s (rc=%d here) - %s' % (line, rc, first))

    if a.update:
        out = {}
        for line, (rc, first) in results.items():
            if rc == 0:
                continue
            blocked = 'no token' in first.lower()
            out[line] = {'rc': rc, 'verdict_message': first, 'measured': bool(first) and not blocked}
        with open(a.baseline, 'w', encoding='utf-8') as f:
            json.dump(out, f, indent=1, ensure_ascii=False, sort_keys=True)
            f.write('\n')
        print('guard_set_gate: baseline rewritten at %s with %d recorded red' % (a.baseline, len(out)))
        return 0

    if new_red or unrecorded_unmeasured:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
