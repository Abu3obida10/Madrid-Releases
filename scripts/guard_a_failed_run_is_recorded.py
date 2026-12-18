#!/usr/bin/env python3
"""A run that failed leaves a record here, written from GitHub's own answer - not from its log.

Owner 2026-12-18 (parent 03:16 Cairo): "a run that fails without saying why is a defect worse than the one we are
fixing". Measured that night: refresh-centre run 3728 on 22a2835f failed at "Rebuild, state, commit, push", and
health/last_build_failure.txt still named run 50148876040 from 20:42 - the failing run's own record step wrote the
file and then could not push it, because the push is what was broken. A record that depends on the push working
cannot describe a broken push.

So the record is written from the outside: the run list, the failed job, the failed step and the `::error::` lines
GitHub already stores as check-run annotations. No log permission, no artifact download, nothing to read by hand.

Exit 1 when it found a failed run it had to record, so the report lane carries the number.

Usage: guard_a_failed_run_is_recorded.py [--root DIR] [--workflow FILE ...] [--limit N] [--json]
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

REPO = 'Abu3obida10/Madrid-Releases'
WORKFLOWS = ('refresh-centre.yml', 'refresh-match-details.yml')
RECORD = os.path.join('health', 'last_build_failure.txt')
HISTORY = os.path.join('health', 'failures')
API = 'https://api.github.com'


def _api(path):
    """GitHub's answer, through `gh` when the runner has it and by plain https when it does not."""
    url = '%s/repos/%s%s' % (API, REPO, path)
    try:
        done = subprocess.run(['gh', 'api', url], capture_output=True, text=True, timeout=60)
        if done.returncode == 0 and done.stdout.strip():
            return json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    req = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json',
                                               'User-Agent': 'madrid-guard'})
    token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    if token:
        req.add_header('Authorization', 'Bearer %s' % token)
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read().decode('utf-8'))


def failed_runs(workflow, limit=8):
    doc = _api('/actions/workflows/%s/runs?per_page=%d' % (workflow, limit))
    return [r for r in (doc.get('workflow_runs') or []) if r.get('conclusion') == 'failure']


def failed_steps(run_id):
    doc = _api('/actions/runs/%s/jobs' % run_id)
    out = []
    for job in doc.get('jobs') or []:
        for st in job.get('steps') or []:
            if st.get('conclusion') == 'failure':
                out.append('%s / %s' % (job.get('name'), st.get('name')))
    return out


def error_lines(run_id):
    doc = _api('/actions/runs/%s/jobs' % run_id)
    lines = []
    for job in doc.get('jobs') or []:
        try:
            ann = _api('/check-runs/%s/annotations' % job.get('id'))
        except Exception:  # noqa: BLE001 - an annotation list we cannot read is not a reason to fail the guard
            continue
        for a in ann or []:
            if a.get('annotation_level') in ('failure', 'warning'):
                lines.append('[%s] %s' % (a.get('annotation_level'), str(a.get('message') or '')[:300]))
    return lines


def recorded_run(root):
    try:
        with open(os.path.join(root, RECORD), encoding='utf-8') as f:
            for line in f:
                if line.startswith('run: '):
                    return line.split()[1]
    except OSError:
        return None
    return None


def write_record(root, workflow, run, steps, lines):
    os.makedirs(os.path.join(root, HISTORY), exist_ok=True)
    body = ['run: %s attempt %s' % (run.get('id'), run.get('run_attempt') or 1),
            'sha: %s' % (run.get('head_sha') or ''),
            'workflow: %s' % workflow,
            'failed step: %s' % (', '.join(steps) or '(GitHub named no failed step)'),
            'written: %s' % time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'created_at: %s' % (run.get('created_at') or ''),
            'source: the GitHub run list and this run check-run annotations, written by '
            'scripts/guard_a_failed_run_is_recorded.py - no log was read',
            '--- error lines GitHub recorded for this run ---']
    body.extend(lines or ['(GitHub recorded no error annotation for this run)'])
    text = '\n'.join(body) + '\n'
    path = os.path.join(root, HISTORY, '%s.txt' % run.get('id'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return text


def write_latest(root, history_id):
    """`last_build_failure.txt` names the newest failure, so a reader never has to open the folder to find it."""
    with open(os.path.join(root, HISTORY, '%s.txt' % history_id), encoding='utf-8') as f:
        text = f.read()
    with open(os.path.join(root, RECORD), 'w', encoding='utf-8') as f:
        f.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--workflow', action='append', default=None)
    ap.add_argument('--limit', type=int, default=8)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    workflows = a.workflow or list(WORKFLOWS)
    known = recorded_run(a.root)
    written = []
    newest = None
    for wf in workflows:
        try:
            runs = failed_runs(wf, a.limit)
        except Exception as e:  # noqa: BLE001 - an unreadable run list is reported, not raised
            print('::warning::could not read the run list for %s (%r)' % (wf, e))
            continue
        for run in runs:
            rid = str(run.get('id'))
            if known and rid == known:
                break  # this one and everything older is already recorded
            if os.path.exists(os.path.join(a.root, HISTORY, '%s.txt' % rid)):
                continue
            steps = failed_steps(rid)
            write_record(a.root, wf, run, steps, error_lines(rid))
            written.append({'workflow': wf, 'run': rid, 'sha': (run.get('head_sha') or '')[:8],
                            'created_at': run.get('created_at'), 'steps': steps})
            if newest is None or str(run.get('created_at') or '') > str(newest.get('created_at') or ''):
                newest = {'id': rid, 'created_at': run.get('created_at')}
            print('recorded the failure of %s run %s (%s): %s' % (wf, rid, (run.get('head_sha') or '')[:8],
                                                                 ', '.join(steps) or 'no step named'))
    if newest:
        write_latest(a.root, newest['id'])
    if a.json:
        print(json.dumps({'written': written, 'record': os.path.join(a.root, RECORD)}, ensure_ascii=False))
    if written:
        print('::error::%d failed run(s) had no record; written now into %s' % (len(written), RECORD))
        return 1
    print('every failed run of %s has a record (%s)' % (', '.join(workflows), known or 'none recorded yet'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
