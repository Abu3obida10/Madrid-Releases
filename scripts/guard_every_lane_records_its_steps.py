"""Ask the question nobody asked: does every lane write down what its steps did?

Owner 2026-12-13 (parent 21:10Z): `data/lane_steps/` existed, most lanes wrote into it, and refresh-lineups did not -
so a lane that skipped its build and reported success left no record anywhere, and the file it owns stood still for
21 hours. Nothing noticed, because no guard asked whether a lane records its steps at all. The convention was real
and unenforced.

This guard reads the workflows, not the runs: a workflow that runs a script and can publish a file is a lane, and a
lane that never records a step is a lane whose failures are invisible. It fails for the lanes listed in REQUIRED (the
ones this repo has decided must record) and prints the rest as a count, so the list can grow without the guard going
red for every lane that has not been converted yet.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF_DIR = os.path.join(ROOT, '.github', 'workflows')

# Lanes this repo has decided must leave a record of their steps. A lane joins this list when a quiet run of it has
# already cost something; refresh-lineups is the one that cost 21 hours of a frozen lineup feed.
REQUIRED = ('refresh-lineups',)

# A workflow that never runs a script is not a lane in this sense (a labeler, a notifier), and a workflow that only
# reads has nothing to record about a published file.
RUNS_A_SCRIPT = re.compile(r'python3\s+scripts/', re.M)
RECORDS_A_STEP = re.compile(r'record_lane_step|lane_steps|check_lane_steps')


def lanes():
    out = {}
    for name in sorted(os.listdir(WF_DIR)):
        if not name.endswith(('.yml', '.yaml')):
            continue
        src = open(os.path.join(WF_DIR, name), encoding='utf8').read()
        out[name[:-4]] = {'runs_a_script': bool(RUNS_A_SCRIPT.search(src)),
                          'records': bool(RECORDS_A_STEP.search(src))}
    return out


def main():
    found = lanes()
    silent = [n for n, v in found.items() if v['runs_a_script'] and not v['records']]
    missing = [n for n in REQUIRED if n not in found or not found[n]['records']]
    print('lane steps: %d workflow(s) run a script, %d of them record a step, %d do not'
          % (sum(1 for v in found.values() if v['runs_a_script']),
             sum(1 for v in found.values() if v['runs_a_script'] and v['records']),
             len(silent)))
    if silent:
        print('  not recording: %s' % ', '.join(silent))
    if missing:
        for n in missing:
            print('MISSING: %s is required to record its steps and does not' % n)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
