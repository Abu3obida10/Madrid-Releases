#!/usr/bin/env python3
"""Re-commit a centre build that lost the push race, instead of building it again.

Owner 2026-12-14 (parent): "الـpush يرفض -> أعد الكوميت بس، مش البناء. الملف مبني في الشجرة، فإعادة بناءه بعد خناقة push
هي ١٠٠ ثانية مدفوعة مرتين."

Measured on run 3015: build 99 s, push refused, rebuild 100 s. The build wrote every file the commit needs; the only
thing that failed was `git push` against a tip another lane had moved. This restores exactly the paths that commit
changed onto the new tip and leaves the building to the builder.

Two refusals, both deliberate:
  * exit 3 when the new tip already publishes a centre at least as new as ours. Another centre run won the race, so the
    right answer is to publish nothing - restoring our older file over it would publish a centre that is older than
    the one already there.
  * exit 4 when the commit changed nothing or cannot be read, so the caller rebuilds rather than pushing an empty or
    half-restored commit.
"""
import argparse
import json
import os
import subprocess
import sys

# the checkout this is run inside, not the one the file lives in: the lane runs it from the worktree it is building,
# and a test runs it against a throwaway repository.
ROOT = os.getcwd() if os.path.exists(os.path.join(os.getcwd(), '.git')) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAMPED = ('match_center.json',)


def _git(*args, **kw):
    return subprocess.run(['git'] + list(args), cwd=ROOT, capture_output=True, text=True, **kw)


def _stamp(path, rev):
    """The `updated_at` a revision publishes for a file, or None when it does not publish one."""
    r = _git('show', '%s:%s' % (rev, path))
    if r.returncode != 0:
        return None
    try:
        return (json.loads(r.stdout) or {}).get('updated_at')
    except ValueError:
        return None


def changed_paths(commit):
    r = _git('diff', '--name-only', '%s^' % commit, commit)
    if r.returncode != 0:
        return []
    return [p for p in r.stdout.split('\n') if p.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--from', dest='commit', required=True, help='the commit whose push was refused')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)

    head = _git('rev-parse', '--short', 'HEAD').stdout.strip()
    paths = changed_paths(args.commit)
    if not paths:
        print('restore_built_centre: %s changed no paths, nothing to re-commit' % args.commit[:9])
        return 4
    for path in STAMPED:
        ours, theirs = _stamp(path, args.commit), _stamp(path, 'HEAD')
        if ours and theirs and theirs > ours:
            print('restore_built_centre: %s on the tip is %s and ours is %s - the tip publishes a NEWER centre, so '
                  'nothing is published over it' % (path, theirs, ours))
            return 3
    print('restore_built_centre: re-committing %d path(s) from %s onto %s' % (len(paths), args.commit[:9], head))
    if args.dry_run:
        for p in paths:
            print('  would restore %s' % p)
        return 0
    # 2026-12-15 (owner 11:51Z): a build that DELETED a path changed it too, and `git checkout <commit> -- <path>`
    # cannot restore a path the commit does not carry. Run 49530572132 died exactly here on
    # match_details/2027_01_08_17_00_ys_102049_ys_101745.json - a document the centre build removed - and the lane
    # published nothing while the build itself was fine (880 paths built, `pathspec ... did not match`). A path the
    # commit carries is checked out; a path it does not carry is removed on the tip, which is what the build said.
    present, gone = [], []
    for p in paths:
        (present if _git('cat-file', '-e', '%s:%s' % (args.commit, p)).returncode == 0 else gone).append(p)
    if present:
        r = _git('checkout', args.commit, '--', *present)
        if r.returncode != 0:
            sys.stderr.write(r.stderr)
            return 4
    if gone:
        r = _git('rm', '-q', '--ignore-unmatch', '--', *gone)
        if r.returncode != 0:
            sys.stderr.write(r.stderr)
            return 4
        print('restore_built_centre: %d path(s) the build removed are removed on the tip too' % len(gone))
    return 0


if __name__ == '__main__':
    sys.exit(main())
