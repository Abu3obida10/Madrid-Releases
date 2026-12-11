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

Usage: assert_nothing_written_is_left_unstaged.py [--root DIR] [--allow GLOB]...
       exit 0 when every path the run wrote is staged; exit 1 naming the ones that are not.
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


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--allow', action='append', default=[],
                    help='a glob of paths that are written on purpose and not committed, with a reason above it')
    a = ap.parse_args(argv)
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
