"""One lane cycle, one step at a time, each with its own verdict.

Owner 2026-12-09 (parent): the cycle was `a && b && c`, so the step that failed took the next two with it and the log
read like a quiet cycle. That is the failure that looks like success. Here every step runs on its own, its exit code
and the tail of its error are recorded, and the cycle ends with `failed: [...]`. An empty list is the only thing that
means the cycle was clean. A step that cannot run because something it needs failed is named `blocked` with the step
that blocked it - never skipped silently.

The step the repo owns (`scripts/export_lineups.py`) is run from the repo, never from a lane copy in `/tmp`: on
2026-12-09 the lane's stale copy still called a builder the publisher had deleted, and the repo's copy had already
been fixed. A lane that runs its own fork of a repo file is a lane that finds out about the repo's changes at the
worst possible moment.

`build_dataset` is run from the repo for the same reason, and it took longer to see. Owner 2026-12-09 14:38 Cairo
(parent): the lane ran `cd /tmp && python3 build_dataset.py`, and that copy was five patches behind main - 25,566 B
against 27,475 B - so the numbers it printed for a whole day came from code that is not the code that ships. The step
now names the repo's file and runs in the repo's directory, which is also the directory its modules sit in: a name
both trees share (`lineup_names`) can only resolve to the lane's copy from there. There is one driver, and it is this
one.

`build_shards` is not a step here, and its file is gone. Owner 2026-12-09 13:45 Cairo (parent): it wrote
`lineups_index.json` and the `lineups/` files inside the work tree, which this lane resets every cycle and never
publishes. A step whose output nobody serves is not a step, and running it only made a failure there look like part of
a clean cycle. Owner 2026-12-09 14:57: with nothing calling it, it was deleted - it was also the only lane file that
would write a published file if LINEUPS_REPO pointed at a real checkout. What the cycle
is: the dataset and the three things that read it.
"""
import json
import os
import subprocess
import sys
import time

WORK = os.environ.get('LINEUPS_WORK', '/tmp')
REPO = os.environ.get('LINEUPS_REPO', '/tmp/repo')
LANE = os.path.join(REPO, 'scripts', 'lineups_lane')


def lane_dir(repo=None):
    """The lane's own directory inside the repo, read from REPO at call time."""
    return os.path.join(repo or REPO, 'scripts', 'lineups_lane')


class LaneMissing(Exception):
    """The lane directory is not where LINEUPS_REPO says it is.

    Owner 2026-12-09 (parent): a wrong LINEUPS_REPO used to turn every step into `failed` with `exit: None`, because
    a subprocess refuses a cwd that does not exist and the handler read that as the step's own failure - the same
    shape the owner rejected in `&&`: a failure that reads as something else. One error, before the first step, that
    names the path it looked for and the path it was given.
    """


def steps(repo=None):
    """The cycle, in order: (name, command, what it needs first)."""
    repo = repo or REPO
    lane = os.path.join(repo, 'scripts', 'lineups_lane')
    # every step is a file in the repo, named by its path there: the copy that runs is the copy that ships
    return [
        ('build_dataset', [sys.executable, os.path.join(lane, 'build_dataset.py')], ()),
        ('diffrun', [sys.executable, os.path.join(lane, 'diffrun.py')], ('build_dataset',)),
        ('source_first_seen', [sys.executable, os.path.join(lane, 'source_first_seen.py')], ('build_dataset',)),
        ('export', [sys.executable, os.path.join(repo, 'scripts', 'export_lineups.py')], ('build_dataset',)),
    ]


def run(cycle=None, cwd=None, timeout=900):
    cycle = cycle if cycle is not None else steps()
    # the driver's directory, not the data directory: running a script puts its own directory first on sys.path, and
    # from anywhere else a shared module name resolves to whichever copy is nearer. Checked before the first step: a
    # missing directory is one error that names both paths, not N steps that failed with no exit code.
    if cwd is None:
        cwd = lane_dir()
        if not os.path.isdir(cwd):
            raise LaneMissing('the lane directory is not there: looked for %s and LINEUPS_REPO is %r'
                              % (cwd, REPO))
    out = []
    failed = set()
    for step in cycle:
        name, cmd, needs = step[0], step[1], (step[2] if len(step) > 2 else ())
        blocked = [dep for dep in needs if dep in failed]
        if blocked:
            out.append({'step': name, 'status': 'blocked', 'blocked_by': blocked[0], 'tail': []})
            failed.add(name)
            continue
        t0 = time.time()
        # Owner 2026-12-09 14:52 Cairo (parent): a step that could not start was recorded with `exit: None`, and None
        # reads like "no answer yet", not like "this never ran". A wrong LINEUPS_REPO made every step fail that way
        # while the record looked soft. Every failure now carries the number the shell would have given it: 127 for a
        # command that is not there, 124 for a timeout, 126 for anything else that stopped the launch.
        path = cmd[-1]
        if os.path.isabs(path) and not os.path.exists(path):
            out.append({'step': name, 'status': 'failed', 'exit': 127, 'seconds': 0.0,
                        'tail': ['the step is not there: %s' % path]})
            failed.add(name)
            continue
        try:
            p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
            status = 'ok' if p.returncode == 0 else 'failed'
            lines = ((p.stderr or '') + '\n' + (p.stdout or '')).strip().splitlines()
            tail, code = lines[-3:], p.returncode
        except subprocess.TimeoutExpired:
            status, tail, code = 'failed', ['no result after %ss' % timeout], 124
        except FileNotFoundError as exc:  # the interpreter or the directory is not there
            status, tail, code = 'failed', ['could not start: %s' % exc], 127
        except Exception as exc:  # anything else that stopped the step before it could report for itself
            status, tail, code = 'failed', [repr(exc)], 126
        out.append({'step': name, 'status': status, 'exit': code,
                    'seconds': round(time.time() - t0, 1), 'tail': tail})
        if status == 'failed':
            failed.add(name)
    return out


def summary(results):
    # `exit_none` is the list this cycle must never fill: a step that ran has a number, and a step that could not run
    # has the shell's own number for that. It is here so a reader can tell "checked and empty" from "never checked".
    return {'failed': [r['step'] for r in results if r['status'] == 'failed'],
            'blocked': [r['step'] for r in results if r['status'] == 'blocked'],
            'ok': [r['step'] for r in results if r['status'] == 'ok'],
            # a blocked step never ran, so it has no exit code and never will; it is already named above. What must
            # stay empty is a step that ran, or tried to, and came back without a number.
            'exit_none': [r['step'] for r in results if r['status'] != 'blocked' and r.get('exit') is None]}


def main():
    try:
        results = run()
    except LaneMissing as exc:
        doc = {'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
               'error': str(exc), 'ran': 0, 'steps': [],
               'summary': {'failed': [], 'blocked': [], 'ok': []}}
        print(json.dumps(doc, ensure_ascii=False))
        print('error: %s' % exc)
        return 2
    doc = {'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'steps': results, 'summary': summary(results)}
    print(json.dumps(doc, ensure_ascii=False))
    s = doc['summary']
    print('failed: %s' % (s['failed'] or 'none'))
    if s['blocked']:
        print('blocked: %s' % s['blocked'])
    if s['exit_none']:
        print('no exit code: %s' % s['exit_none'])
    return 1 if (s['failed'] or s['exit_none']) else 0


if __name__ == '__main__':
    sys.exit(main())
