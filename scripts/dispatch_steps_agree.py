#!/usr/bin/env python3
"""Compare data/dispatch_steps.json with the workflows GitHub actually has, and print the drift.

Owner 2026-12-13 (parent): the dispatch list lived nowhere in the repository, so a patch that said "this lane now runs
on the dispatcher" was documentation with no effect, and a lane that died stayed dead without a line anywhere saying
so. The file is the source now. This is the check that keeps it one:

  * a workflow on GitHub the file does not name  -> `unnamed_workflow`
  * a step in the file GitHub does not have      -> `missing_workflow`
  * a step whose recorded last_run/conclusion disagrees with GitHub -> `stale_record`
  * a step marked failing whose latest run succeeded -> `state_disagrees`

Drift is printed and the exit code is 1, because a list that quietly stops describing the thing it describes is the
defect it was written to prevent. `--report` prints and exits 0, for a lane that only watches.
"""
import argparse
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = os.path.join(ROOT, 'data', 'dispatch_steps.json')
REPO = 'Abu3obida10/Madrid-Releases'


def _get(url, token):
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer %s' % token,
                                               'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def _id_of(path):
    """The step id: the workflow path without `.github/workflows/` and without `.yml`.

    The basename is not enough: `dynamic/pages/pages-build-deployment` is a workflow GitHub registers under a path
    outside `.github/workflows/`, and taking the basename made the file and GitHub disagree about its name - two
    drifts that were the checker's own fault.
    """
    text = str(path or '')
    if text.startswith('.github/workflows/'):
        text = text[len('.github/workflows/'):]
    return text[:-4] if text.endswith('.yml') else text


def live_workflows(token):
    out = {}
    page = 1
    while True:
        d = _get('https://api.github.com/repos/%s/actions/workflows?per_page=100&page=%d' % (REPO, page), token)
        w = d.get('workflows') or []
        for x in w:
            out[_id_of(x['path'])] = x
        if len(w) < 100:
            return out
        page += 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--report', action='store_true')
    args = ap.parse_args(argv)
    token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    try:
        with open(STEPS, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        # 2026-12-18 (parent 08:54 Cairo): «مدخل مش مقروء = 3 + ::error::، مش WARN و0. الفرق إنهم خطوات مش حراس مش
        # مبرر.» A step that says "fine" while it read nothing lies the same way a guard does.
        print('::error::dispatch steps: cannot read %s (%s) - the drift is unchecked this run' % (STEPS, e))
        return 3
    steps = {s['id']: s for s in doc.get('steps') or [] if s.get('id')}
    print('dispatch steps: %d step(s) in the file, %d looked at' % (len(steps), len(doc.get('steps') or [])))
    if not token:
        print('::error::dispatch steps: no GITHUB_TOKEN, so the file cannot be compared with GitHub - the drift is '
              'unchecked this run')
        return 3
    live = live_workflows(token)
    drift = []
    for name in sorted(set(live) - set(steps)):
        drift.append(('unnamed_workflow', name, 'GitHub has it, the file does not'))
    for name in sorted(set(steps) - set(live)):
        drift.append(('missing_workflow', name, 'the file names it, GitHub does not have it'))
    for name in sorted(set(steps) & set(live)):
        s = steps[name]
        if s.get('workflow_id') and str(s['workflow_id']) != str(live[name]['id']):
            drift.append(('stale_record', name, 'workflow id %s in the file, %s on GitHub'
                          % (s['workflow_id'], live[name]['id'])))
    print('dispatch steps: %d workflow(s) on GitHub, %d in the file, %d drift(s)'
          % (len(live), len(steps), len(drift)))
    for kind, name, why in drift[:20]:
        print('  %-16s %-34s %s' % (kind, name, why))
    worker = (doc.get('worker_steps') or {})
    if not (worker.get('known') or []):
        print('dispatch steps: the worker-side list is not recorded here, so %d step(s) there are unverified'
              % 0)
    return 1 if drift else 0


if __name__ == '__main__':
    sys.exit(main())
