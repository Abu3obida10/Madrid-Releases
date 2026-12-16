#!/usr/bin/env python3
"""A file is published only with proof that its mandatory step succeeded in THIS run.

Why
---
2026-12-16 (parent 22:00 EET). Measured on run 49878999098: `channel_merge` recorded `exit_code 1` at 19:27:23Z,
`lane_run_step.py` recorded it and printed "the lane continues", the push step committed the file anyway, and
`check_lane_steps.py` failed the run *after* the push. The run was red and the file it refused was already on main.

2026-12-16 (parent 22:15 EET): the first version of this step asked whether a recent failure existed. That is not
proof: a missing record, a record from another run, or a record that cannot be read all leave the same silence as
success, and a file built by a step nobody can vouch for would publish. So the rule is positive - the record must
exist, be readable, belong to this run (by run id when the record carries one, otherwise by a stamp inside this
run) and say `exit_code 0`. Anything else, with the file modified, withholds the file.

What it does
------------
* Restores the named file **from HEAD** (`git checkout HEAD -- <file>`), never from the index: the build may have
  staged its own version, and a restore from the index would publish the bytes this step exists to withhold. The
  restored bytes are checked against `git show HEAD:<file>` by sha256 and printed with the file's own stamps
  (`generated_utc`, `last_read_at`) - never this run's clock.
* Only files that differ from HEAD are touched. A file nobody modified needs no withholding.
* The failure record is left alone: the run stays red after the push and the record still says what failed.
* It does not call the restored file healthy. It is the last published file, not a verified-good one: this
  prevents new harm and says nothing about the data already in it.

Usage: withhold_a_file_a_failed_step_built.py --file match_channels.json --steps channel_merge
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS_DIR = os.path.join(ROOT, 'data', 'lane_steps')


def _stamp(doc):
    for key in ('last_run_at', 'ran_at'):
        if doc.get(key):
            return str(doc[key])
    return ''


def _run_id(doc):
    extra = doc.get('extra')
    if isinstance(extra, dict):
        return str(extra.get('run_id') or ''), str(extra.get('attempt') or '')
    return '', ''


def proof(step, run_started, run_id, attempt):
    """(state, detail) - state is 'passed' only with proof from this run. Never inferred from silence."""
    path = os.path.join(STEPS_DIR, '%s.json' % step)
    if not os.path.exists(path):
        return 'missing', 'no record at %s' % os.path.relpath(path, ROOT)
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        return 'unreadable', 'the record could not be read: %s: %s' % (type(e).__name__, e)
    if not isinstance(doc, dict):
        return 'unreadable', 'the record is not an object'
    stamp = _stamp(doc)
    doc_run, doc_attempt = _run_id(doc)
    if run_id and doc_run:
        if doc_run != run_id:
            return 'another run', 'recorded by run %s, this run is %s' % (doc_run, run_id)
        if attempt and doc_attempt and doc_attempt != attempt:
            return 'another attempt', 'recorded by attempt %s of run %s, this attempt is %s' % (doc_attempt, doc_run, attempt)
        basis = 'run id %s' % run_id
    elif run_started and stamp:
        if stamp[:19] < run_started[:19]:
            return 'stale', 'recorded at %s, before this run started at %s' % (stamp, run_started)
        basis = 'stamp %s at or after this run start' % stamp
    else:
        return 'unprovable', ('no run id on the record and no run start to compare: %r / %r'
                              % (doc_run or None, run_started or None))
    code = doc.get('exit_code')
    if code != 0:
        return 'failed', 'exit_code %r (%s)' % (code, basis)
    return 'passed', 'exit_code 0 (%s)' % basis


def _git(*args):
    return subprocess.run(('git',) + args, cwd=ROOT, capture_output=True, text=True)


def head_sha(rel):
    out = _git('show', 'HEAD:%s' % rel)
    if out.returncode != 0:
        return None
    return hashlib.sha256(out.stdout.encode('utf-8', 'replace')).hexdigest()


def worktree_sha(rel):
    full = os.path.join(ROOT, rel)
    if not os.path.exists(full):
        return None
    with open(full, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def differs_from_head(rel):
    out = _git('diff', '--quiet', 'HEAD', '--', rel)
    return out.returncode == 1


def restore_from_head(rel):
    out = _git('checkout', 'HEAD', '--', rel)
    return out.returncode == 0, (out.stderr or out.stdout or '').strip()[:200]


def stamps(rel):
    full = os.path.join(ROOT, rel)
    if not rel.endswith('.json') or not os.path.exists(full):
        return ''
    try:
        with open(full, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return 'not readable as json; bytes restored as committed'
    if not isinstance(doc, dict):
        return 'not a json object; bytes restored as committed'
    return 'generated_utc=%s last_read_at=%s' % (doc.get('generated_utc'), doc.get('last_read_at'))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--file', action='append', required=True, help='the generated file a mandatory step builds')
    ap.add_argument('--steps', default='channel_merge', help='comma-separated mandatory steps')
    ap.add_argument('--run-started', default=os.environ.get('RUN_STARTED_UTC', ''))
    ap.add_argument('--run-id', default=os.environ.get('GITHUB_RUN_ID', ''))
    ap.add_argument('--attempt', default=os.environ.get('GITHUB_RUN_ATTEMPT', ''))
    args = ap.parse_args(argv)

    steps = [s.strip() for s in args.steps.split(',') if s.strip()]
    states = []
    for step in steps:
        state, detail = proof(step, args.run_started, args.run_id, args.attempt)
        print('lane step %s: %s - %s' % (step, state.upper(), detail))
        states.append((step, state, detail))

    bad = [(s, d) for s, st, d in states if st != 'passed']
    withheld = 0
    for path in args.file:
        rel = os.path.relpath(path, ROOT) if os.path.isabs(path) else path
        if not differs_from_head(rel):
            print('nothing to withhold for %s: the file on disk is the committed one' % rel)
            continue
        if not bad:
            print('publishing %s: built in this run by a step with proof of success (%s)'
                  % (rel, '; '.join('%s %s' % (s, d) for s, st, d in states)))
            continue
        want = head_sha(rel)
        ok, err = restore_from_head(rel)
        got = worktree_sha(rel)
        if not ok or not want or got != want:
            # 2026-12-16 (parent 22:20 EET): a restore that failed leaves the built bytes in the tree, and a
            # reader sees them. Saying so is not protection, so this exits non-zero: the workflow's push step is
            # conditioned on success(), and a failed step here stops it. Independent outputs wait in this case -
            # that is the accepted cost of not publishing bytes nobody could withhold.
            print('::error::WITHHELD %s: restoring from HEAD failed (%s); the built bytes are still on disk and a '
                  'reader sees them. This step fails so the push does not run.'
                  % (rel, err or 'sha256 %s != HEAD %s' % ((got or '')[:16], (want or '')[:16])))
            print('withheld %d file(s); every other output of this run is untouched' % (withheld + 1))
            return 1
        print('WITHHELD %s: restored from HEAD (sha256 %s, %s). %s has no proof of success in this run (%s), so what '
              'it built is not published; the record stays and the run is still red after the push. This is the last '
              'published file, not a verified-good one.' % (rel, (got or '')[:16], stamps(rel), bad[0][0], bad[0][1]))
        withheld += 1
    if withheld:
        print('withheld %d file(s); every other output of this run is untouched' % withheld)
    return 0


if __name__ == '__main__':
    sys.exit(main())
