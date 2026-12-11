#!/usr/bin/env python3
"""A file this run wrote is in the commit, or the run is red.

Pipeline parent 2026-12-11: `data/team_results_365.json` was written by scripts/build_team_results_365.py, read by
the builder in the same job, and never staged, so no cycle ever committed it. Two things followed. Every cycle
re-fetched from scratch - 51 competition requests plus up to 256 club requests, 307 every cycle - from a source we
lean on hard. And because there was no previous copy, a partial run could not be detected by comparing it with the
last full one: the file comes out `partial`, the form thins, and nothing records that it used to be full.

What kept a produced file alive was a hand-written list of paths, so what survived a run was what its author
remembered. This step does not check a list. It asks git what the run changed and refuses when anything it wrote is
left out of the commit, naming each path. The next file a lane starts writing fails the run until it is either
staged or declared here as a working file that is not meant to survive.

`--print-keep` answers the other half of the same question. A rejected push resets the worktree to the new base,
and only what was copied out beforehand comes back - that copy used to be a second hand-written list, so the same
file could be staged and still be lost on the first retry. The set of paths to carry is the set this run wrote,
which git already knows. `lineups_index.json` is the one deliberate exception, and it says why in code: restoring a
copy built from the older base would replace the publisher's entries, its aggregate fields and its checked_at
values. An exception with a reason is a decision; an omission from a list is a bug waiting.

Usage: assert_nothing_written_is_left_unstaged.py [--root DIR] [--allow GLOB]... [--print-keep]
       exit 0 when every path the run wrote is staged; exit 1 naming the ones that are not.
       --print-keep prints the paths to carry across a rejected push, one per line, and nothing else.
"""
import argparse
import fnmatch
import os
import subprocess
import sys


def status_entries(root):
    """(code, path) for every path git reports as changed, untracked or staged-but-changed-again."""
    out = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=all'],
                         cwd=root, capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit('assert_nothing_written_is_left_unstaged: git status failed: %s'
                         % (out.stderr or '').strip())
    entries = []
    for line in out.stdout.splitlines():
        if len(line) < 4:
            continue
        code, path = line[:2], line[3:]
        if ' -> ' in path:                       # a rename prints both sides
            path = path.split(' -> ', 1)[1]
        entries.append((code, path.strip().strip('"')))
    return entries


def left_out(entries, allow=()):
    """The paths the run wrote that the commit does not carry.

    `??` is a file git has never seen. A space in the second column means the index already holds the worktree
    bytes; anything else there is a change the commit would drop.
    """
    out = []
    for code, path in entries:
        if code == '??' or code[1] != ' ':
            if any(fnmatch.fnmatch(path, a) for a in allow):
                continue
            out.append((code, path))
    return out


# Pipeline parent 2026-12-11: the paths a rejected push does NOT carry, each with the reason it is left behind.
# Nothing else is excluded, and nothing is excluded by being forgotten.
NOT_KEPT = {
    'lineups_index.json': 'rebuilt on the new base inside the retry loop; restoring the copy built from the older '
                          'base would replace the publisher\'s entries, its aggregate fields and its checked_at '
                          'values (the clobber refresh-lineups was cured of)',
}


def written_paths(entries):
    """Every path the run wrote, in the order git reports it, minus the named exceptions."""
    out = []
    for _code, path in entries:
        if path in NOT_KEPT or path in out:
            continue
        out.append(path)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--allow', action='append', default=[],
                    help='a glob of paths that are written on purpose and not committed, with a reason above it')
    ap.add_argument('--print-keep', action='store_true',
                    help='print the paths to carry across a rejected push, one per line')
    a = ap.parse_args(argv)
    if a.print_keep:
        for path in written_paths(status_entries(a.root)):
            print(path)
        return 0
    left = left_out(status_entries(a.root), a.allow)
    if not left:
        print('every path this run wrote is staged')
        return 0
    for code, path in left:
        print('::error::%s was written by this run and is not in the commit (%s)'
              % (path, 'untracked' if code == '??' else 'changed after staging'))
    print('%d path(s) written by this run would not survive it: %s'
          % (len(left), ', '.join(p for _, p in left)))
    return 1


if __name__ == '__main__':
    sys.exit(main())
