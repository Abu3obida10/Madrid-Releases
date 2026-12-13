"""Count the lanes whose guard has been failing in the same place three times in a row.

Owner 2026-12-13 (parent): "any guard that fails in the same place 3 times in a row has to show a counter on /debug -
`guard_blocking:<name>` - so it is visible that it is not preventing a mistake, it is preventing work. A guard that
fails successfully is worse than no guard."

The case that produced this: refresh-channels-frequencies ran hourly and failed at its pre-write test on every run from
2026-12-12 18:17, because the test refused a shape the file legitimately had. The lane was red for six hours, the
served file sat still, and nothing on /debug said a guard was the reason. A red run is a fact; six identical red runs
at the same step is a defect in the guard, and this file is what makes the difference visible.

It reads the Actions API: for every active workflow, the last `WINDOW` runs, the failing step of each failed run, and
the run of identical failures at the top. A lane whose last run passed is not blocking, whatever it did before.

Usage: record_guard_blocks.py [--write] [--repo OWNER/NAME]
Needs a token with `actions: read` in GITHUB_TOKEN (the workflow's own token has it).
"""
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'guard_blocks.json')
API = 'https://api.github.com'
REPO = os.environ.get('GUARD_BLOCKS_REPO') or 'Abu3obida10/Madrid-Releases'
WINDOW = 8
THRESHOLD = 3


def token():
    return (os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN') or '').strip()


def get(url):
    req = urllib.request.Request(url, headers={
        'Authorization': 'Bearer ' + token(),
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'madrid-guard-blocks',
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))


def failed_step(run_id):
    """The name of the step that failed in this run, or None when the API will not say.

    None is not "no step failed": a run can fail before a step starts (a bad workflow file, a cancelled job). The
    caller records the run either way and the step stays null, so the count of failures is never reduced by a gap in
    the API.
    """
    try:
        jobs = get('%s/repos/%s/actions/runs/%s/jobs' % (API, REPO, run_id)).get('jobs') or []
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, OSError):
        return None
    for job in jobs:
        for step in job.get('steps') or []:
            if step.get('conclusion') == 'failure':
                return step.get('name')
    return None


def lane_report(workflow):
    """One workflow's consecutive same-step failures at the top of its recent runs."""
    try:
        runs = get('%s/repos/%s/actions/workflows/%s/runs?per_page=%d'
                   % (API, REPO, workflow['id'], WINDOW)).get('workflow_runs') or []
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, OSError) as e:
        return {'error': 'runs_%s' % type(e).__name__}
    completed = [r for r in runs if r.get('conclusion')]
    if not completed:
        return {'runs_read': 0, 'consecutive_failures': 0, 'blocking': False}
    streak, step, first_at, last_at = 0, None, None, None
    for run in completed:
        if run.get('conclusion') != 'failure':
            break
        this_step = failed_step(run['id'])
        if streak and this_step != step:
            break
        step = this_step
        streak += 1
        last_at = last_at or run.get('created_at')
        first_at = run.get('created_at')
    return {
        'runs_read': len(completed),
        'consecutive_failures': streak,
        'step': step,
        'first_failed_at': first_at,
        'last_failed_at': last_at,
        'blocking': streak >= THRESHOLD,
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not token():
        print('no token in GITHUB_TOKEN/GH_TOKEN: nothing read, nothing written')
        return 1
    try:
        workflows = get('%s/repos/%s/actions/workflows?per_page=100' % (API, REPO)).get('workflows') or []
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, OSError) as e:
        print('workflows could not be read (%r): nothing written' % (e,))
        return 1
    lanes = {}
    for wf in workflows:
        if wf.get('state') != 'active':
            continue
        name = os.path.basename(str(wf.get('path') or '')).replace('.yml', '').replace('.yaml', '')
        lanes[name] = lane_report(wf)
    blocking = sorted('guard_blocking:' + n for n, r in lanes.items() if r.get('blocking'))
    doc = {
        'schema': 'guard-blocks/1',
        'rule': ('a guard that fails in the same step %d runs in a row is blocking work, not protecting it; a lane '
                 'whose last run passed is never blocking' % THRESHOLD),
        'threshold': THRESHOLD,
        'window': WINDOW,
        'repo': REPO,
        'lanes': lanes,
        'blocking': blocking,
        'blocking_n': len(blocking),
        'blocking_note': ('the counter the owner asked for on /debug. `guard_blocking:<lane>` is the key, so a screen '
                          'can test for the name it cares about instead of reading a list'),
    }
    lanes_read = sum(1 for r in lanes.values() if r.get('runs_read'))
    print('workflows read: %d of %d active; lanes with runs: %d' % (len(workflows), len(lanes), lanes_read))
    for name in blocking:
        r = lanes[name.split(':', 1)[1]]
        print('  BLOCKING %s x%d at %r' % (name, r['consecutive_failures'], r.get('step')))
    if not blocking:
        print('  no lane is blocking')
    if '--write' not in argv:
        print('report only (pass --write to publish)')
        return 0
    if not lanes_read:
        # a file that says "no lane is blocking" because no lane was read is the exact failure this guards against
        print('refusing to write: no lane answered, so a zero here would be an absence, not a measurement')
        return 1
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))
    import feed_stamp  # noqa: PLC0415 - one writer for every feed's marker
    changed, stamp = feed_stamp.save_feed(OUT, doc, read_at=doc.get('generated_utc'))
    print('written %s (%s, %s)' % (os.path.relpath(OUT, ROOT), 'changed' if changed else 'unchanged', stamp))
    return 0


if __name__ == '__main__':
    sys.exit(main())
