#!/usr/bin/env python3
"""A merge log that says it wrote a file may not be committed without that file.

Measured 2026-12-11 twice: `channel_merge_log.json` reached main recording `last_attempt {outcome: "wrote"}` and a
`describes_sha256`, while `match_channels.json` on main was the previous cycle's file - at 06:24:52Z (sha c175211d
logged, 22d57024 served) and again at 08:55:45Z (44ee42d3 logged, dbd5d5e4 served). The numbers agreed the first
time only because the cycle had changed nothing; a cycle with a real change would leave main serving the previous
file while its own log claimed otherwise.

Runs after `git add -A` and before the commit, so a run that would publish one without the other goes red instead.
"""
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, 'channel_merge_log.json')
FILE = os.path.join(ROOT, 'match_channels.json')


def described(log_doc):
    """(outcome, sha) the log claims for its last attempt, whichever shape the log carries."""
    attempt = log_doc.get('last_attempt') if isinstance(log_doc.get('last_attempt'), dict) else log_doc
    return attempt.get('outcome'), (attempt.get('describes_sha256') or log_doc.get('describes_sha256'))


def staged_paths(root=ROOT):
    out = subprocess.run(['git', 'diff', '--cached', '--name-only'], cwd=root,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return [ln.strip() for ln in (out.stdout or '').splitlines() if ln.strip()]


def check(log_doc, staged, file_sha, file_path='match_channels.json'):
    outcome, sha = described(log_doc)
    if outcome != 'wrote':
        return []
    problems = []
    if file_path not in staged:
        problems.append('%s is not in this commit' % file_path)
    if sha and file_sha and sha != file_sha:
        problems.append('%s is %s, the log describes %s' % (file_path, file_sha[:16], sha[:16]))
    return problems


def main():
    try:
        with open(LOG, encoding='utf-8') as fh:
            log_doc = json.load(fh)
    except (OSError, ValueError) as e:
        print('merge log unreadable: %s' % e)
        return 0
    file_sha = None
    if os.path.exists(FILE):
        with open(FILE, 'rb') as fh:
            file_sha = hashlib.sha256(fh.read()).hexdigest()
    problems = check(log_doc, staged_paths(), file_sha)
    if problems:
        print('::error::CHANNELS LANE: the merge log says this cycle wrote the channels file, and the commit does '
              'not carry it: %s' % '; '.join(problems))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
