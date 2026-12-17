#!/usr/bin/env python3
"""Print the `removed:` line a commit needs for the rows it drops from one file, and nothing when it drops none.

2026-12-17: `refresh-commentators` failed on every run at its "Commit and push" step, and the log said why:

    content guard: REFUSED - 92 removal(s) that no `removed:` line declares, in 1 file(s).
      pipeline/commentator_fill.json (rows:rows): base_rows 222, local_rows 130, missing_rows 92

The lane was working: it read its pages, named a commentator, and its 17 tests passed. What it could not do was
commit, because the file it rebuilds is a working set - rows for fixtures near now - and 92 rows for fixtures that
had already been played left it. The content guard is right to refuse an undeclared removal; the missing half was the
declaration, which the lineups lane already writes for the same reason (`refresh-lineups.yml`).

The keys are the guard's own identities (`guard_content_not_lost.row_identity`), not a second spelling of them: a
declaration the guard cannot match is the same as no declaration at all. The whole list goes on one line, comma
separated, because that is the shape `removal_allowance` reads.

usage: declare_the_rows_this_commit_removes.py <path> [--base origin/main]
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard_content_not_lost as guard  # noqa: E402


def identities(document):
    """{identity: row} for a JSON document, or {} when it holds no row list."""
    name, rows = guard.rows_of(document)
    return rows or {}


def _repo_root(path):
    """The repository the file lives in: the nearest directory above it that holds `.git`."""
    here = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(here, '.git')):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            return os.getcwd()
        here = parent


def removed(path, base='origin/main'):
    """[identity] for every row `base` carries under `path` that the working copy does not."""
    root = _repo_root(path)
    rel = os.path.relpath(os.path.abspath(path), root)
    shown = subprocess.run(['git', 'show', '%s:%s' % (base, rel)], capture_output=True, text=True, cwd=root)
    if shown.returncode != 0:
        return []
    try:
        base_rows = identities(json.loads(shown.stdout))
    except ValueError:
        return []
    if not os.path.exists(path):
        return sorted(base_rows)
    with open(path, encoding='utf-8') as fh:
        try:
            local_rows = identities(json.load(fh))
        except ValueError:
            return []
    return sorted(k for k in base_rows if k not in local_rows)


def line(path, base='origin/main'):
    gone = removed(path, base)
    if not gone:
        return ''
    return 'removed: %s %s' % (path, ','.join(gone))


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    base = 'origin/main'
    for a in sys.argv[1:]:
        if a.startswith('--base='):
            base = a.split('=', 1)[1]
    if not args:
        sys.exit('usage: declare_the_rows_this_commit_removes.py <path> [--base=origin/main]')
    out = line(args[0], base)
    if out:
        print(out)
