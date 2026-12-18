#!/usr/bin/env python3
"""Put back the staged paths this lane does not build.

Owner 2026-12-15 (parent 15:42 Cairo). An inventory of every `git add` in `.github/workflows/` found 48 workflows
staging files, 110 distinct paths, and 11 paths staged by more than one workflow: `state.json` in 15, and
`match_satellite_verified.json` in 14 while exactly one lane builds it. Three lanes were refused by the content
guard today for carrying another lane's file into a commit built on an older base - `refresh-stats` on
`match_satellite_verified.json`, `refresh-centre` before it.

The rule this implements is the one that worked in `refresh-centre.yml`: a lane commits only what its own builders
write, and puts the rest back before the commit. The putting back is not silent - it prints a `::warning::` naming
every path it removed, because a lane that keeps staging someone else's file has to be visible, and `|| true` is
how that stayed invisible.

The restore failing is not a warning: a lane that could not put a foreign path back must not push it, so the step
fails and says which path is still staged.

2026-12-16 (parent 23:19 EET): staged paths were only half of it. The commentator lane learned to stage its own files
and run 168 still could not push - `refusing to push: the working tree has uncommitted changes`, naming
`channel_merge_log.json`, `data/scope_dropped_channels.json`, `match_satellite_verified.json`,
`health/write_attempts/match_satellite_verified.json` and `pipeline/channel_evidence.json`. Those are written by a
step in the same job (`merge_channel_fill.py --write`) and left unstaged, so nothing was staged to put back and the
tree stayed dirty. A file this lane does not build comes back from HEAD whether or not it was staged, so the dirty
tracked paths are read too (`git status --porcelain --untracked-files=no`, the same list `push.sh` refuses on).

Usage:
    python3 scripts/restore_what_this_lane_does_not_build.py --lane refresh-stats \\
        --own match_stats.json --own 'match_events/*' --own 'health/write_attempts/match_stats.json'
    python3 scripts/restore_what_this_lane_does_not_build.py --lane refresh-stats --own match_stats.json --dry-run
"""
from __future__ import annotations

import argparse
import fnmatch
import subprocess
import sys


def run_git(args):
    """Run one git command and return (exit code, stdout). Kept separate so a test can drive the script."""
    proc = subprocess.run(['git'] + list(args), capture_output=True, text=True)
    return proc.returncode, proc.stdout


def unquote(name):
    """git's C-quoted path back to the name on disk.

    2026-12-18 (parent 04:13 EET, after run 1351): `--name-only` quotes a path that is not plain ASCII -
    `"match_details/2026_11_29_13_30_ys_10235_n_\330\247\331\212....json"` - and that quoted string went straight
    back into `git restore`, which answered `error: pathspec '...' did not match any file(s) known to git` and
    exited 1. The put-back then failed on every cycle that had one Arabic-named file staged, the tree stayed dirty,
    and the lane stopped. The name is decoded here instead of changing git's invocation, so a runner that stands in
    for git sees exactly the command it always saw.
    """
    if len(name) < 2 or not (name.startswith('"') and name.endswith('"')):
        return name
    body = name[1:-1]
    out = bytearray()
    i = 0
    simple = {'a': 7, 'b': 8, 't': 9, 'n': 10, 'v': 11, 'f': 12, 'r': 13, '"': 34, '\\': 92}
    while i < len(body):
        ch = body[i]
        if ch != '\\':
            out.extend(ch.encode('utf-8'))
            i += 1
            continue
        nxt = body[i + 1] if i + 1 < len(body) else ''
        if nxt in simple:
            out.append(simple[nxt])
            i += 2
            continue
        digits = body[i + 1:i + 4]
        if len(digits) == 3 and all(d in '01234567' for d in digits):
            out.append(int(digits, 8))
            i += 4
            continue
        out.extend(nxt.encode('utf-8'))
        i += 2
    return out.decode('utf-8', 'surrogateescape')


def staged_paths(runner=None):
    """Every path staged for the next commit, in git's own order."""
    runner = runner or run_git
    rc, out = runner(['diff', '--cached', '--name-only'])
    if rc != 0:
        return None
    return [unquote(line.strip()) for line in out.splitlines() if line.strip()]


def dirty_paths(runner=None):
    """Every tracked path the working tree has changed, staged or not.

    The same list `push.sh` refuses on (`git status --porcelain --untracked-files=no`), because a foreign file this
    lane wrote and never staged blocks the push exactly like a staged one - run 168 died on five of them.
    """
    runner = runner or run_git
    rc, out = runner(['status', '--porcelain', '--untracked-files=no'])
    if rc != 0:
        return None
    paths = []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        rest = line[3:]
        if ' -> ' in rest:  # a rename states both sides; the new path is the one on disk
            rest = rest.split(' -> ', 1)[1]
        rest = unquote(rest.strip())
        if rest:
            paths.append(rest)
    return paths


def is_owned(path, patterns):
    """Does this lane build this path?

    A pattern matches the whole path (`fnmatch`), or everything under it when the pattern names a directory without
    a wildcard - `--own match_events` keeps `match_events/x.json`, which is the shape a lane writes a directory in.
    """
    for pat in patterns or []:
        if fnmatch.fnmatch(path, pat):
            return True
        if not any(ch in pat for ch in '*?[') and path.startswith(pat.rstrip('/') + '/'):
            return True
    return False


def partition(staged, patterns):
    keep, put_back = [], []
    for p in staged:
        (keep if is_owned(p, patterns) else put_back).append(p)
    return keep, put_back


def main(argv=None, runner=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--lane', required=True, help='the workflow this runs in, named in every line it prints')
    ap.add_argument('--own', action='append', default=[],
                    help='a path this lane builds; repeatable, and a directory name keeps everything under it')
    ap.add_argument('--dry-run', action='store_true', help='report what would be put back, change nothing')
    args = ap.parse_args(argv)
    runner = runner or run_git

    if not args.own:
        print('::warning::%s: no --own path given, so every staged path is treated as this lane\'s own and nothing is '
              'put back. That is the old behaviour under a new name; pass the paths this lane builds.'
              % args.lane)
        return 0

    staged = staged_paths(runner)
    if staged is None:
        print('::error::%s: git diff --cached failed, so the staged list is unknown and nothing was put back'
              % args.lane)
        return 1
    dirty = dirty_paths(runner)
    if dirty is None:
        print('::error::%s: git status failed, so the dirty list is unknown and nothing was put back' % args.lane)
        return 1
    seen = set(staged)
    candidates = list(staged) + [p for p in dirty if p not in seen]
    if not candidates:
        print('restore %s: nothing staged and nothing dirty' % args.lane)
        return 0

    keep, put_back = partition(candidates, args.own)
    print('restore %s: %d path(s) staged or dirty, %d this lane builds, %d it does not'
          % (args.lane, len(candidates), len(keep), len(put_back)))
    if not put_back:
        return 0

    print('::warning::%s staged %d path(s) it does not build and they are being put back: %s'
          % (args.lane, len(put_back), ', '.join(put_back[:25])))
    if args.dry_run:
        return 0

    rc, _ = runner(['restore', '--source=HEAD', '--staged', '--worktree', '--'] + put_back)
    if rc != 0:
        print('::error::%s: git restore failed (exit %d). These paths are still staged and must not be pushed: %s'
              % (args.lane, rc, ', '.join(put_back[:25])))
        return 1

    still = set(staged_paths(runner) or []) | set(dirty_paths(runner) or [])
    left = [p for p in put_back if p in still]
    if left:
        print('::error::%s: git restore returned 0 but these paths are still staged: %s'
              % (args.lane, ', '.join(left[:25])))
        return 1
    print('restore %s: put back %d path(s)' % (args.lane, len(put_back)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
