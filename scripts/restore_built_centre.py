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
# a directory this lane does not own: the details lane writes every document under it, and a centre build whose base
# predates the owner's last write can only lose keys the owner added.
FOREIGN_PREFIX = 'match_details/'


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
    # 2026-12-15 (owner 12:16Z): a path the commit does NOT carry is a deletion the build made, and the lane must
    # not carry it. Run 49535384664 staged exactly that: the two deletions were
    # match_details/2027_01_08_na_ys_102049_ys_101745.json and match_details/2027_01_15_na_ys_101667_ys_101745.json -
    # documents another lane published after this build's base - and the content guard refused the push with
    # `a commit built on an older base must not delete work origin/main already published`. The guard is right: a
    # stale base cannot know that a document it never saw should go. So a path the commit does not carry is reported
    # and left on the tip, never deleted here; only the paths the build actually wrote are restored.
    present, gone, foreign = [], [], []
    for p in paths:
        if p.startswith(FOREIGN_PREFIX):
            # 2026-12-15 (owner 12:37Z): run 49540307570 (built after the deletion fix) was refused with
            # `content guard: this commit removes 3 key(s) that origin/main carries, in 3 file(s)` - all three under
            # match_details/, and the keys (`stopped`, `absent_dropped`) belong to the details lane, which wrote them
            # after this build's base. The centre lane does not own that directory: the details lane writes it, and a
            # stale copy of it can only lose what the owner added. It is left on the tip and named in the log.
            foreign.append(p)
            continue
        (present if _git('cat-file', '-e', '%s:%s' % (args.commit, p)).returncode == 0 else gone).append(p)
    if foreign:
        print('restore_built_centre: %d path(s) under %s belong to another lane and are left on the tip: %s'
              % (len(foreign), FOREIGN_PREFIX, ', '.join(foreign[:5])))
    if gone:
        print('restore_built_centre: %d path(s) this build removed are left on the tip (a stale base cannot say a '
              'published document should go): %s' % (len(gone), ', '.join(gone[:5])))
    if present:
        r = _git('checkout', args.commit, '--', *present)
        if r.returncode != 0:
            sys.stderr.write(r.stderr)
            return 4
    return 0


if __name__ == '__main__':
    sys.exit(main())
