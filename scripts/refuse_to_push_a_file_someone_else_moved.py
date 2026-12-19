#!/usr/bin/env python3
"""Refuse the push when a file this commit rewrote was rewritten on origin since the commit it built from.

Owner 2026-12-19 (parent 21:21 EET): "الإصلاح مش قفل، الإصلاح مقارنة قبل الدفع ... قبل أي دفع، قارن بصمة الملف اللي
بنيت منه ببصمته على origin دلوقتي." Measured that evening: run #601 was cancelled at 21:33:47Z and its push landed at
21:37:14Z while #603 was already running on the same file - `cancel-in-progress` stops a job that has not started, not
a step already working, so two builds wrote one file.

A lock would race the same way: both sides read the lock before either writes and both find it free. The blob is the
comparison that does not race - the commit this one was built from says which bytes it read, and origin says which
bytes are there now.

  git rev-parse <base>:<path>     the blob this build read
  git rev-parse origin/main:<path>  the blob origin carries now

Different means someone else wrote the file after this build read it, and the answer is a rebuild on the new tip, not
a push over their work. The push itself stays a compare-and-swap: git refuses a non-fast-forward, and nothing here
forces or rebases over another lane's commit.

Usage: refuse_to_push_a_file_someone_else_moved.py [--base REV] [--remote origin/main] [--head HEAD] [--root .]
"""
import argparse
import os
import subprocess
import sys


def git(root, *args):
    return subprocess.run(['git', '-C', root] + list(args), capture_output=True, text=True)


def rev(root, name):
    out = git(root, 'rev-parse', '--verify', '-q', name)
    return out.stdout.strip() if out.returncode == 0 else None


def blob(root, commit, path):
    out = git(root, 'rev-parse', '--verify', '-q', '%s:%s' % (commit, path))
    return out.stdout.strip() if out.returncode == 0 else None


def merge_base(root, a, b):
    out = git(root, 'merge-base', a, b)
    return out.stdout.strip() if out.returncode == 0 else None


def moved(root, base, remote, head='HEAD', ignore=()):
    """[(path, blob_at_base, blob_at_remote)] for the files this commit changes that origin rewrote since base.

    `ignore` is the lane's own bookkeeping - `state.json` above all. That file is not a built artifact: it is written
    by the build beside the file it pushes and by every other run of the same lane, so it is always "moved", and
    push.sh already resolves a state.json-only conflict by keeping the copy this build wrote. Refusing a push over it
    would turn every ordinary push into a rebuild.
    """
    changed = [p for p in git(root, 'diff', '--name-only', '%s..%s' % (base, head)).stdout.split()
               if p not in set(ignore)]
    out = []
    for path in changed:
        b = blob(root, base, path)
        r = blob(root, remote, path)
        if b != r:
            out.append((path, b, r))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default='.')
    ap.add_argument('--base', default=None, help='the commit this build read (default: merge-base HEAD origin/main)')
    ap.add_argument('--remote', default='origin/main')
    ap.add_argument('--head', default='HEAD')
    ap.add_argument('--ignore', action='append', default=None,
                    help="a path that is this lane's own bookkeeping, never the artifact (default: state.json)")
    a = ap.parse_args(argv)
    if rev(a.root, a.remote) is None:
        print('moved since the build: cannot read %s - not measured this run' % a.remote)
        return 0
    base = a.base or merge_base(a.root, a.head, a.remote)
    if not base:
        print('moved since the build: no merge base with %s - not measured this run' % a.remote)
        return 0
    ignore = a.ignore if a.ignore is not None else ['state.json']
    hits = moved(a.root, base, a.remote, a.head, ignore)
    if not hits:
        counted = [p for p in git(a.root, 'diff', '--name-only', '%s..%s' % (base, a.head)).stdout.split()
                   if p not in set(ignore)]
        print('moved since the build: none of the %s file(s) this commit rewrites moved on %s since %s'
              % (len(counted), a.remote, base[:9]))
        return 0
    print('rebuild needed: %d file(s) this commit rewrites were rewritten on %s since %s, so this build did not read '
          'what is there now:' % (len(hits), a.remote, base[:9]))
    for path, b, r in hits[:20]:
        print('  %s: built from %s, %s has %s' % (path, (b or 'absent')[:9], a.remote, (r or 'absent')[:9]))
    return 1


if __name__ == '__main__':
    sys.exit(main())
